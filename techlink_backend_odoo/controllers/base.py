"""Router, JWT, CORS and helpers for the /api/* endpoints used by the React app."""
import base64
import hashlib
import hmac
import json
import logging
import re
import time
from datetime import timedelta

from psycopg2 import IntegrityError

from odoo import fields, http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import request

_logger = logging.getLogger(__name__)

ROUTES = []
MAX_UPLOAD = 10 * 1024 * 1024
ORIGINS = 'https://techlinktanzania.co.tz,https://www.techlinktanzania.co.tz'
MAGIC = [(b'%PDF', 'application/pdf', 'pdf'), (b'\x89PNG', 'image/png', 'png'),
         (b'\xff\xd8\xff', 'image/jpeg', 'jpg'), (b'RIFF', 'image/webp', 'webp')]


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def route(method, pattern, role='user'):
    """role: None (public), 'user' (any login), 'client', 'provider', 'admin'."""
    def wrap(func):
        ROUTES.append((method, re.compile('^%s$' % pattern), role, func))
        return func
    return wrap


# ---------------------------------------------------------------- tokens
def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode()


def _secret():
    return request.env['ir.config_parameter'].sudo().get_param('database.secret').encode()


def sign(text):
    return _b64(hmac.new(_secret(), text.encode(), hashlib.sha256).digest())


def digest(text):
    return hmac.new(_secret(), text.encode(), hashlib.sha256).hexdigest()


def make_jwt(payload):
    body = '%s.%s' % (_b64(b'{"alg":"HS256","typ":"JWT"}'), _b64(json.dumps(payload).encode()))
    return '%s.%s' % (body, sign(body))


def read_jwt(token, kind):
    try:
        head, payload, signature = token.split('.')
        if not hmac.compare_digest(signature, sign('%s.%s' % (head, payload))):
            raise ValueError
        data = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
        if data['type'] != kind or data['exp'] < time.time():
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ApiError('Session expired. Please login again.', 401)
    session = request.env['techlink.token'].sudo().browse(data['sid']).exists()
    if not session or not session.user_id.active:
        raise ApiError('Session expired. Please login again.', 401)
    return session


def access_token(session):
    minutes = request.env['techlink.settings'].get().session_timeout or 1440
    return make_jwt({'type': 'access', 'sid': session.id, 'user_id': session.user_id.id,
                     'role': session.user_id.techlink_role, 'exp': int(time.time()) + minutes * 60})


def issue_tokens(user):
    session = request.env['techlink.token'].sudo().create(
        {'user_id': user.id, 'expires': fields.Datetime.now() + timedelta(days=30)})
    refresh = make_jwt({'type': 'refresh', 'sid': session.id, 'exp': int(time.time()) + 30 * 86400})
    return {'access': access_token(session), 'refresh': refresh}


def revoke(user):
    request.env['techlink.token'].sudo().search([('user_id', '=', user.id)]).unlink()


# ---------------------------------------------------------------- files
def base_url():
    return request.env['ir.config_parameter'].sudo().get_param('web.base.url').rstrip('/')


def file_url(record, field):
    """Signed, expiring link (the React app opens files without an auth header)."""
    att = request.env['ir.attachment'].sudo().search(
        [('res_model', '=', record._name), ('res_id', '=', record.id), ('res_field', '=', field)], limit=1)
    if not att:
        return None
    exp = (int(time.time()) // 86400 + 2) * 86400
    return '%s/techlink/file/%s?exp=%s&sig=%s' % (base_url(), att.id, exp, sign('file:%s:%s' % (att.id, exp)))


def read_upload(upload, kinds=('pdf', 'png', 'jpg', 'webp')):
    raw = upload.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise ApiError('File is too large (maximum 10MB).')
    for magic, _mime, ext in MAGIC:
        if raw.startswith(magic) and ext in kinds and (ext != 'webp' or raw[8:12] == b'WEBP'):
            return base64.b64encode(raw), upload.filename
    raise ApiError('File type not allowed. Use: %s' % ', '.join(kinds))


# ---------------------------------------------------------------- request context
class Ctx:
    def __init__(self):
        http_request = request.httprequest
        self.env = request.env(su=True)
        self.args = http_request.args
        self.files = http_request.files
        self.user = None
        self.session = None
        if (http_request.content_type or '').startswith('application/json'):
            try:
                self.data = json.loads(http_request.get_data() or b'{}')
                assert isinstance(self.data, dict)
            except (ValueError, AssertionError):
                raise ApiError('Invalid JSON body.')
        else:
            self.data = http_request.form.to_dict()

    def authenticate(self, role):
        header = request.httprequest.headers.get('Authorization', '')
        if not header.startswith('Bearer '):
            raise ApiError('Authentication required.', 401)
        self.session = read_jwt(header[7:], 'access')
        self.user = self.session.user_id
        # act as this user (su kept: every handler filters by owner itself)
        self.env = request.env(user=self.user.id, su=True)
        self.user = self.user.with_env(self.env)
        if role != 'user' and self.user.techlink_role != role:
            raise ApiError('You do not have permission to do this.', 403)

    def get(self, model, rec_id, domain=()):
        rec = self.env[model].with_context(active_test=False).search(
            [('id', '=', int(rec_id))] + list(domain), limit=1)
        if not rec:
            raise ApiError('Record not found.', 404)
        return rec

    def required(self, *names):
        missing = [n for n in names if not str(self.data.get(n) or '').strip()]
        if missing:
            raise ApiError('Required: %s' % ', '.join(missing))
        return [self.data[n] for n in names]

    def limit(self, default=200):
        try:
            return max(1, min(int(self.args.get('limit', default)), 1000))
        except ValueError:
            return default

    def log(self, action, description, target_type=False, target_name=False):
        self.env['techlink.activity'].log(
            self.user, action, description, target_type, target_name, request.httprequest.remote_addr)


def iso(value):
    if not value:
        return None
    text = value.isoformat()
    return text + 'Z' if len(text) > 10 else text


def results(items, **extra):
    return dict(success=True, count=len(items), results=items, **extra)


# ---------------------------------------------------------------- controller
class TechLinkApi(http.Controller):

    def _cors(self, response):
        origin = request.httprequest.headers.get('Origin')
        allowed = request.env['ir.config_parameter'].sudo().get_param('techlink.cors_origins', ORIGINS)
        if origin and origin in [o.strip().rstrip('/') for o in allowed.split(',')]:
            response.headers.update({
                'Access-Control-Allow-Origin': origin, 'Vary': 'Origin',
                'Access-Control-Allow-Methods': 'GET, POST, PUT, PATCH, DELETE, OPTIONS',
                'Access-Control-Allow-Headers': 'Authorization, Content-Type',
                'Access-Control-Expose-Headers': 'Content-Disposition',
                'Access-Control-Max-Age': '86400'})
        return response

    def _json(self, payload, status=200):
        response = request.make_json_response(payload, status=status)
        response.headers['Cache-Control'] = 'no-store'
        return self._cors(response)

    @http.route('/api/<path:subpath>', type='http', auth='public', csrf=False, save_session=False,
                methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'])
    def dispatch(self, subpath, **kw):
        method = request.httprequest.method
        if method == 'OPTIONS':
            return self._cors(request.make_response('', status=204))
        path = subpath.strip('/')
        for verb, pattern, role, func in ROUTES:
            match = pattern.match(path)
            if verb != method or not match:
                continue
            try:
                with request.env.cr.savepoint():
                    ctx = Ctx()
                    if role:
                        ctx.authenticate(role)
                    settings = ctx.env['techlink.settings'].get()
                    if settings.maintenance_mode and role in ('client', 'provider'):
                        raise ApiError('The platform is under maintenance.', 503)
                    result = func(ctx, **match.groupdict())
                if isinstance(result, dict):
                    return self._json(result)
                return self._cors(result)
            except ApiError as e:
                return self._error(str(e), e.status)
            except AccessError:
                return self._error('You do not have permission to do this.', 403)
            except (UserError, ValidationError) as e:
                return self._error(str(e), 400)
            except IntegrityError as e:
                _logger.warning('TechLink integrity error: %s', e)
                return self._error('This record already exists or is still in use.', 400)
            except (ValueError, TypeError):
                _logger.warning('TechLink bad input', exc_info=True)
                return self._error('Invalid data submitted.', 400)
        return self._error('Endpoint not found.', 404)

    def _error(self, message, status):
        return self._json({'success': False, 'error': message, 'message': message}, status)

    @http.route('/techlink/file/<int:att_id>', type='http', auth='public', save_session=False)
    def download(self, att_id, exp='0', sig='', **kw):
        if not (exp.isdigit() and int(exp) > time.time()
                and hmac.compare_digest(sig.encode(), sign('file:%s:%s' % (att_id, exp)).encode())):
            return request.not_found()
        att = request.env['ir.attachment'].sudo().browse(att_id).exists()
        if not att or not att.res_model.startswith(('techlink.', 'res.users', 'res.partner')):
            return request.not_found()
        raw = att.raw or b''
        mime = next((m for magic, m, _e in MAGIC if raw.startswith(magic)), 'application/octet-stream')
        return request.make_response(raw, [
            ('Content-Type', mime), ('X-Content-Type-Options', 'nosniff'),
            ('Content-Disposition', 'inline')])
