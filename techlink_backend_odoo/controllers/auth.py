import json
import logging
import re
import secrets
from datetime import timedelta

from passlib.context import CryptContext

from odoo import SUPERUSER_ID, fields
from odoo.exceptions import AccessDenied
from odoo.http import request

from .base import (ApiError, access_token, digest, file_url, iso, issue_tokens, read_jwt, read_upload,
                   results, revoke, route)

_logger = logging.getLogger(__name__)
CRYPT = CryptContext(schemes=['pbkdf2_sha512'])
EMAIL = re.compile(r'^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$')
PROFILE_FIELDS = {
    'company_name': 'tl_company_name', 'location': 'tl_location', 'industry': 'tl_industry',
    'description': 'tl_description', 'website': 'tl_website', 'tin': 'tl_tin',
    'business_type': 'tl_business_type', 'registration_number': 'tl_registration_number',
    'year_established': 'tl_year_established', 'company_size': 'tl_company_size',
    'linkedin': 'tl_linkedin', 'twitter': 'tl_twitter'}


def image_url(user):
    return file_url(user.partner_id, 'image_1920')


def user_data(user):
    sub = user.tl_subscription() if user.techlink_role == 'provider' else False
    data = {key: user[field] or '' for key, field in PROFILE_FIELDS.items()}
    data.update({
        'id': user.id, 'username': user.login, 'email': user.email or user.login, 'name': user.name,
        'phone': user.phone or '', 'role': user.techlink_role, 'is_active': user.active,
        'is_verified': user.tl_verified, 'verified': user.tl_verified,
        'is_top_company': user.tl_top_company, 'current_plan': sub.plan_id.name if sub else None,
        'profile_image': image_url(user), 'created_at': iso(user.create_date)})
    return data


def check_password_policy(ctx, password, confirm=None):
    policy = ctx.env['techlink.settings'].get().password_policy
    if confirm is not None and password != confirm:
        raise ApiError('Passwords do not match.')
    if len(password or '') < {'low': 6, 'medium': 8, 'high': 10}[policy]:
        raise ApiError('Password is too short.')
    if policy == 'high' and not (re.search(r'[A-Z]', password) and re.search(r'\d', password)):
        raise ApiError('Password needs a capital letter and a number.')


def password_ok(user, password):
    try:
        user.with_user(user)._check_credentials(
            {'type': 'password', 'login': user.login, 'password': password}, {'interactive': False})
        return True
    except AccessDenied:
        return False


def create_account(ctx, role, data):
    email = str(data.get('email') or '').strip().lower()
    if not EMAIL.match(email):
        raise ApiError('A valid email address is required.')
    Users = ctx.env['res.users'].with_user(SUPERUSER_ID).with_context(active_test=False, no_reset_password=True)
    if Users.search_count(['|', ('login', '=ilike', email), ('email', '=ilike', email)]):
        raise ApiError('An account with this email already exists.')
    group = 'techlink_backend_odoo.group_admin' if role == 'admin' else 'base.group_portal'
    name = str(data.get('name') or data.get('company_name') or email)
    vals = {'name': name, 'login': email, 'email': email, 'phone': data.get('phone'),
            'password': data.get('password'), 'techlink_role': role,
            'tl_verified': role == 'admin', 'groups_id': [(6, 0, [ctx.env.ref(group).id])]}
    vals.update({field: data.get(key) for key, field in PROFILE_FIELDS.items() if data.get(key)})
    return Users.create(vals)


@route('POST', 'auth/register', None)
def register(ctx):
    d = ctx.data
    settings = ctx.env['techlink.settings'].get()
    if not settings.registration_open:
        raise ApiError('Registration is currently closed.', 403)
    role = d.get('role')
    if role not in ('client', 'provider'):
        raise ApiError('Invalid role.')
    ctx.required('email', 'password', 'company_name')
    check_password_policy(ctx, d['password'], d.get('confirm_password'))
    user = create_account(ctx, role, d)

    questions = d.get('security_questions') or []
    if isinstance(questions, str):
        questions = json.loads(questions)
    for q in questions[:3]:
        if q.get('question') and q.get('answer'):
            ctx.env['techlink.security.question'].create({
                'user_id': user.id, 'question': q['question'],
                'answer_hash': CRYPT.hash(q['answer'].strip().lower())})

    if ctx.files.get('profile_image'):
        user.image_1920 = read_upload(ctx.files['profile_image'], ('png', 'jpg', 'webp'))[0]
    for field in ('certificate', 'attachment'):
        if ctx.files.get(field):
            blob, name = read_upload(ctx.files[field])
            user.write({'tl_%s' % field: blob, 'tl_%s_name' % field: name})

    if role == 'provider':
        Plan = ctx.env['techlink.plan']
        plan = Plan.search([('code', '=', d.get('selected_plan'))], limit=1) or Plan.search(
            [('code', '=', 'professional')], limit=1)
        sub = ctx.env['techlink.subscription'].create({'user_id': user.id, 'plan_id': plan.id})
        method = d.get('payment_method')
        vals = {'user_id': user.id, 'subscription_id': sub.id, 'plan_id': plan.id, 'amount': plan.price,
                'method': method if method in dict(ctx.env['techlink.payment']._fields['method'].selection) else 'mpesa'}
        if ctx.files.get('receipt'):
            vals['receipt'], vals['receipt_name'] = read_upload(ctx.files['receipt'])
            vals['status'] = sub.status = 'under_verification'
        ctx.env['techlink.payment'].create(vals)

    if settings.new_user_alert:
        ctx.env['techlink.notification'].push_admins(
            'New registration', '%s (%s)' % (user.tl_company_name, role), 'user')
    ctx.env['techlink.activity'].log(user, 'register', 'New %s registered' % role, 'user', user.name)
    return {'success': True, 'message': 'Registration successful.', 'role': role,
            'user': user_data(user), 'tokens': issue_tokens(user)}


@route('POST', 'auth/login', None)
def login(ctx):
    name, password = ctx.required('username', 'password')
    credential = {'type': 'password', 'login': name.strip().lower(), 'password': password}
    try:
        # Odoo's own authenticate keeps its brute-force cooldown
        info = request.env['res.users'].sudo().authenticate(request.db, credential, {'interactive': False})
    except AccessDenied:
        raise ApiError('Invalid email or password.', 401)
    user = ctx.env['res.users'].browse(info['uid'] if isinstance(info, dict) else info)
    if not user.techlink_role and user.has_group('techlink_backend_odoo.group_admin'):
        user.techlink_role = 'admin'
    if not user.techlink_role:
        raise ApiError('This account cannot use TechLink.', 403)
    wanted = ctx.data.get('role') or 'all'
    if wanted != 'all' and wanted != user.techlink_role:
        raise ApiError('This account is not registered for the selected role.', 403)
    return {'success': True, 'message': 'Login successful.', 'role': user.techlink_role,
            'user': user_data(user), 'tokens': issue_tokens(user)}


@route('POST', 'auth/logout')
def logout(ctx):
    ctx.session.unlink()
    return {'success': True}


@route('POST', 'auth/refresh-token', None)
def refresh(ctx):
    session = read_jwt(str(ctx.data.get('refresh') or ''), 'refresh')
    return {'success': True, 'access': access_token(session)}


@route('GET', 'auth/check-role')
def check_role(ctx):
    return {'success': True, 'role': ctx.user.techlink_role}


@route('GET', 'auth/profile')
def profile(ctx):
    u = ctx.user
    data = user_data(u)
    Project, Lead = ctx.env['techlink.project'], ctx.env['techlink.lead']
    data.update({
        'total_requests': Project.search_count([('user_id', '=', u.id)]),
        'completed_requests': Project.search_count([('user_id', '=', u.id), ('status', '=', 'completed')]),
        'pending_requests': Project.search_count([('user_id', '=', u.id), ('status', '=', 'pending')]),
        'total_leads': Lead.search_count([('provider_id', '=', u.id)]),
        'total_clients': ctx.env['techlink.client'].search_count([('provider_id', '=', u.id)]),
        'active_projects': ctx.env['techlink.proposal'].search_count(
            [('provider_id', '=', u.id), ('status', '=', 'accepted')])})
    return {'success': True, 'user': data}


@route('PUT', 'auth/update-profile')
def update_profile(ctx):
    vals = {field: ctx.data[key] for key, field in PROFILE_FIELDS.items() if key in ctx.data}
    if 'phone' in ctx.data:
        vals['phone'] = ctx.data['phone']
    if ctx.data.get('company_name'):
        vals['name'] = ctx.data['company_name']
    email = str(ctx.data.get('email') or '').strip().lower()
    if email and email != ctx.user.login:
        if not EMAIL.match(email) or ctx.env['res.users'].with_context(active_test=False).search_count(
                [('login', '=ilike', email), ('id', '!=', ctx.user.id)]):
            raise ApiError('That email address cannot be used.')
        vals.update(email=email, login=email)
    ctx.user.write(vals)
    return {'success': True, 'message': 'Profile updated.', 'user': user_data(ctx.user)}


def set_password(ctx, current, new, confirm):
    if not password_ok(ctx.user, current or ''):
        raise ApiError('Current password is incorrect.')
    check_password_policy(ctx, new, confirm)
    ctx.user.password = new
    revoke_others = ctx.env['techlink.token'].search([('user_id', '=', ctx.user.id), ('id', '!=', ctx.session.id)])
    revoke_others.unlink()


@route('POST', 'auth/change-password')
def change_password(ctx):
    d = ctx.data
    set_password(ctx, d.get('old_password') or d.get('current_password'), d.get('new_password'),
                 d.get('confirm_password'))
    return {'success': True, 'message': 'Password changed.'}


@route('POST', 'auth/upload-profile-image')
def upload_image(ctx):
    if not ctx.files.get('profile_image'):
        raise ApiError('No image uploaded.')
    ctx.user.image_1920 = read_upload(ctx.files['profile_image'], ('png', 'jpg', 'webp'))[0]
    url = image_url(ctx.user)
    return {'success': True, 'image_url': url, 'profile_image': url, 'user': user_data(ctx.user)}


@route('DELETE', 'auth/delete-profile-image')
def delete_image(ctx):
    ctx.user.image_1920 = False
    return {'success': True, 'user': user_data(ctx.user)}


@route('GET', 'auth/providers/top', None)
def top_providers(ctx):
    providers = ctx.env['res.users'].search(
        [('techlink_role', '=', 'provider'), ('tl_verified', '=', True)],
        order='tl_top_company desc, id desc', limit=ctx.limit(8))
    items = []
    for u in providers:
        sub = u.tl_subscription()
        done = ctx.env['techlink.proposal'].search_count([('provider_id', '=', u.id), ('status', '=', 'accepted')])
        logo = image_url(u)
        items.append({'id': u.id, 'name': u.tl_company_name or u.name, 'company_name': u.tl_company_name or u.name,
                      'logo': logo, 'profile_image': logo, 'verified': True, 'is_verified': True,
                      'plan': sub.plan_id.name if sub else None, 'current_plan': sub.plan_id.name if sub else None,
                      'projects_count': done, 'completed_projects': done, 'rating': None})
    return results(items)


# ---------------------------------------------------------------- forgot password
def find_user(ctx):
    email = str(ctx.data.get('email') or ctx.args.get('email') or '').strip()
    user = ctx.env['res.users'].search([('login', '=ilike', email.replace('%', '').replace('_', r'\_')),
                                        ('techlink_role', '!=', False)], limit=1)
    if not user:
        raise ApiError('User not found.', 404)
    return user


def reset_record(ctx, user):
    Reset = ctx.env['techlink.reset.code']
    return Reset.search([('user_id', '=', user.id), ('expires', '>', fields.Datetime.now())],
                        order='id desc', limit=1) or Reset.create(
        {'user_id': user.id, 'expires': fields.Datetime.now() + timedelta(minutes=15)})


def fail_attempt(record):
    """Count a wrong guess and return the error (returned, so the counter is committed)."""
    record.attempts += 1
    return {'success': False, 'error': 'Incorrect code or answer.'}


def guard(ctx, record):
    if record.attempts >= ctx.env['techlink.settings'].get().max_login_attempts:
        raise ApiError('Too many attempts. Try again in 15 minutes.', 429)


def grant_reset(record):
    token = secrets.token_urlsafe(32)
    record.write({'token_hash': digest(token), 'code_hash': False,
                  'expires': fields.Datetime.now() + timedelta(minutes=15)})
    return {'success': True, 'reset_token': token}


def bad_request(payload):
    return request.make_json_response(payload, status=400)


@route('POST', 'auth/forgot-password/check-email', None)
def check_email(ctx):
    user = find_user(ctx)
    return {'success': True, 'has_security_questions': bool(ctx.env['techlink.security.question'].search_count(
        [('user_id', '=', user.id)]))}


@route('POST', 'auth/forgot-password/send-code', None)
@route('POST', 'auth/forgot-password', None)
def send_code(ctx):
    user = find_user(ctx)
    record = reset_record(ctx, user)
    guard(ctx, record)
    if record.write_date and record.code_hash and (fields.Datetime.now() - record.write_date).total_seconds() < 60:
        raise ApiError('Please wait a minute before asking for another code.', 429)
    code = '%06d' % secrets.randbelow(10 ** 6)
    record.code_hash = digest(code)
    ctx.env['mail.mail'].create({
        'subject': 'TechLink password reset code', 'email_to': user.email,
        'body_html': '<p>Your TechLink code is <b>%s</b>. It expires in 15 minutes.</p>' % code,
        'auto_delete': True}).send()
    return {'success': True, 'message': 'A code has been sent to your email.'}


@route('POST', 'auth/forgot-password/verify-code', None)
def verify_code(ctx):
    record = reset_record(ctx, find_user(ctx))
    guard(ctx, record)
    if not record.code_hash or record.code_hash != digest(str(ctx.data.get('code') or '')):
        return bad_request(fail_attempt(record))
    return grant_reset(record)


@route('GET', 'auth/security-questions', None)
def questions(ctx):
    user = find_user(ctx)
    found = ctx.env['techlink.security.question'].search([('user_id', '=', user.id)])
    return {'success': True, 'questions': [{'id': q.id, 'question': q.question} for q in found]}


@route('POST', 'auth/security-questions/verify', None)
def verify_answer(ctx):
    user = find_user(ctx)
    record = reset_record(ctx, user)
    guard(ctx, record)
    question = ctx.get('techlink.security.question', ctx.data.get('question_id') or 0, [('user_id', '=', user.id)])
    if not CRYPT.verify(str(ctx.data.get('answer') or '').strip().lower(), question.answer_hash):
        return bad_request(fail_attempt(record))
    return grant_reset(record)


@route('POST', 'auth/forgot-password/reset', None)
@route('POST', 'auth/reset-password', None)
def reset_password(ctx):
    token, password = ctx.required('reset_token', 'new_password')
    record = ctx.env['techlink.reset.code'].search(
        [('token_hash', '=', digest(token)), ('expires', '>', fields.Datetime.now())], limit=1)
    if not record:
        raise ApiError('This reset session has expired.')
    check_password_policy(ctx, password, ctx.data.get('confirm_password'))
    record.user_id.password = password
    revoke(record.user_id)
    record.unlink()
    return {'success': True, 'message': 'Password reset successful.'}
