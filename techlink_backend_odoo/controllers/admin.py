"""Admin dashboard endpoints (all require techlink_role == 'admin')."""
import base64
from collections import Counter

from dateutil.relativedelta import relativedelta

from odoo import SUPERUSER_ID, fields
from odoo.http import content_disposition, request

from .auth import check_password_policy, create_account, image_url, set_password, user_data
from .base import MAGIC, ApiError, file_url, iso, read_upload, results, revoke, route
from .business import PROJECT_STATUS, project_data
from .provider import PAY_STATUS, payment_data, pdf_response


def admin(method, pattern):
    return route(method, 'admin/' + pattern, 'admin')


# ---------------------------------------------------------------- users
def admin_user_data(u):
    data = user_data(u)
    paid = u.env['techlink.payment'].search([('user_id', '=', u.id)], limit=1)
    sub = u.env['techlink.subscription'].search([('user_id', '=', u.id)], limit=1)
    words = (u.name or '').split()
    data.update({
        'name': u.tl_company_name or u.name, 'status': 'Active' if u.active else 'Inactive',
        'joined': iso(u.create_date), 'avatar': ''.join(w[0] for w in words[:2]).upper(),
        'first_name': words[0] if words else '', 'middle_name': ' '.join(words[1:-1]),
        'last_name': words[-1] if len(words) > 1 else '',
        'plan': sub.plan_id.name, 'planAmount': sub.plan_id.price, 'plan_amount': sub.plan_id.price,
        'invoiceNumber': paid.invoice_number, 'invoice_number': paid.invoice_number,
        'certificate': file_url(u, 'tl_certificate'), 'attachment': file_url(u, 'tl_attachment')})
    return data


def all_users(ctx):
    return ctx.env['res.users'].with_context(active_test=False)


def target_user(ctx, uid):
    return ctx.get('res.users', uid, [('techlink_role', '!=', False)])


@admin('GET', 'users')
def users(ctx):
    domain = [('techlink_role', '!=', False)]
    a = ctx.args
    if a.get('role'):
        domain.append(('techlink_role', '=', a['role']))
    if a.get('status'):
        domain.append(('active', '=', a['status'] == 'Active'))
    if a.get('search'):
        q = a['search']
        domain += ['|', '|', ('name', 'ilike', q), ('login', 'ilike', q), ('tl_company_name', 'ilike', q)]
    return results([admin_user_data(u) for u in all_users(ctx).search(domain, order='id desc', limit=ctx.limit(500))])


@admin('POST', 'users/create')
def user_create(ctx):
    first, last, email, password = ctx.required('first_name', 'last_name', 'email', 'password')
    check_password_policy(ctx, password, ctx.data.get('confirm_password'))
    name = ' '.join(filter(None, [first, ctx.data.get('middle_name'), last]))
    u = create_account(ctx, 'admin', {'name': name, 'email': email, 'password': password,
                                      'phone': ctx.data.get('phone')})
    ctx.log('create_admin', 'Created admin %s' % name, 'user', name)
    return {'success': True, 'message': 'Admin created.', 'user': admin_user_data(u)}


@admin('POST', r'users/(?P<uid>\d+)/(?P<what>verify|reject)')
def user_verify(ctx, uid, what):
    u = target_user(ctx, uid)
    u.action_tl_verify() if what == 'verify' else u.action_tl_reject()
    if what == 'reject':
        ctx.log('reject_user', 'Rejected %s' % u.name, 'user', u.name)
    return {'success': True, 'message': 'User %s.' % ('verified' if what == 'verify' else 'rejected')}


@admin('PATCH', r'users/(?P<uid>\d+)/toggle-status')
def user_toggle(ctx, uid):
    u = target_user(ctx, uid)
    if u == ctx.user or u.id == SUPERUSER_ID:
        raise ApiError('You cannot deactivate this account.')
    wanted = ctx.data.get('status')
    u.active = wanted == 'Active' if wanted else not u.active
    if not u.active:
        revoke(u)
    ctx.log('toggle_user', '%s set to %s' % (u.name, 'Active' if u.active else 'Inactive'), 'user', u.name)
    return {'success': True, 'message': 'Status updated.'}


@admin('PATCH', r'users/(?P<uid>\d+)/toggle-top-company')
def user_top(ctx, uid):
    u = target_user(ctx, uid)
    if u.techlink_role != 'provider' or not u.tl_verified:
        raise ApiError('Only verified software companies can be top companies.')
    u.action_tl_toggle_top()
    return {'success': True, 'is_top_company': u.tl_top_company, 'message': 'Updated.'}


@admin('DELETE', r'users/(?P<uid>\d+)/delete')
def user_delete(ctx, uid):
    u = target_user(ctx, uid)
    if u == ctx.user or u.has_group('base.group_system'):
        raise ApiError('You cannot delete this account.')
    name, partner = u.name, u.partner_id
    revoke(u)
    try:
        with ctx.env.cr.savepoint():
            u.unlink()
            partner.unlink()
    except Exception:  # still referenced elsewhere in Odoo: archive instead
        u.write({'active': False, 'techlink_role': False, 'login': 'deleted-%s-%s' % (u.id, u.login),
                 'email': False})
    ctx.log('delete_user', 'Deleted %s' % name, 'user', name)
    return {'success': True, 'message': 'User deleted.'}


# ---------------------------------------------------------------- projects
@admin('GET', 'projects')
def projects(ctx):
    domain, a = [], ctx.args
    keys = {v: k for k, v in PROJECT_STATUS.items()}
    if a.get('status') in keys:
        domain.append(('status', '=', keys[a['status']]))
    if a.get('category'):
        domain.append(('service', 'ilike', a['category']))
    if a.get('search'):
        domain += ['|', ('service', 'ilike', a['search']), ('user_id.tl_company_name', 'ilike', a['search'])]
    found = ctx.env['techlink.project'].search(domain, limit=ctx.limit(500))
    return results([project_data(p, True) for p in found])


@admin('PATCH', r'projects/(?P<pid>\d+)/update-status')
def project_status(ctx, pid):
    p = ctx.get('techlink.project', pid)
    status = {v: k for k, v in PROJECT_STATUS.items()}.get(ctx.data.get('status'))
    if not status:
        raise ApiError('Invalid status.')
    if p.status == 'pending' and status == 'open':
        p.action_approve()
    else:
        p.status = status
    ctx.log('update_project', '%s set to %s' % (p.service, PROJECT_STATUS[status]), 'project', p.service)
    return {'success': True, 'data': project_data(p, True)}


@admin('PATCH', r'projects/(?P<pid>\d+)/toggle-feature')
def project_feature(ctx, pid):
    p = ctx.get('techlink.project', pid)
    p.featured = not p.featured
    return {'success': True, 'featured': p.featured}


@admin('POST', r'projects/(?P<pid>\d+)/close')
def project_close(ctx, pid):
    p = ctx.get('techlink.project', pid)
    p.action_close()
    ctx.log('close_project', 'Closed %s' % p.service, 'project', p.service)
    return {'success': True}


@admin('DELETE', r'projects/(?P<pid>\d+)/delete')
def project_delete(ctx, pid):
    p = ctx.get('techlink.project', pid)
    ctx.log('delete_project', 'Deleted %s' % p.service, 'project', p.service)
    p.unlink()
    return {'success': True}


# ---------------------------------------------------------------- subscriptions
def sub_data(s):
    pay = s.payment_ids[:1]
    method = dict(pay._fields['method'].selection).get(pay.method) if pay else None
    company = s.user_id.tl_company_name or s.user_id.name
    data = {'id': s.id, 'user': s.user_id.name, 'company_name': company, 'companyName': company,
            'email': s.user_id.email, 'plan': s.plan_id.name, 'amount': s.plan_id.price,
            'status': dict(s._fields['status'].selection)[s.status], 'payment_method': method,
            'paymentMethod': method, 'invoice_number': pay.invoice_number, 'invoiceNumber': pay.invoice_number,
            'transaction_id': pay.transaction_id, 'transactionId': pay.transaction_id,
            'created_at': iso(s.create_date), 'createdAt': iso(s.create_date),
            'start_date': iso(s.start_date), 'startDate': iso(s.start_date), 'end_date': iso(s.end_date),
            'endDate': iso(s.end_date), 'next_billing': iso(s.end_date), 'nextBilling': iso(s.end_date)}
    return data


@admin('GET', 'subscriptions')
def subscriptions(ctx):
    return results([sub_data(s) for s in ctx.env['techlink.subscription'].search([], limit=ctx.limit(500))])


@admin('POST', r'subscriptions/(?P<sid>\d+)/approve')
def sub_approve(ctx, sid):
    ctx.get('techlink.subscription', sid).action_approve()
    return {'success': True, 'message': 'Subscription approved.'}


@admin('PATCH', r'subscriptions/(?P<sid>\d+)/toggle-status')
def sub_toggle(ctx, sid):
    s = ctx.get('techlink.subscription', sid)
    wanted = ctx.data.get('status') or ('Expired' if s.status == 'active' else 'Active')
    if wanted != 'Active':
        s.action_expire()
    elif s.end_date and s.end_date >= fields.Date.today():
        s.status = 'active'
    else:
        s.action_activate()
    ctx.log('toggle_subscription', '%s: %s' % (s.user_id.name, wanted), 'subscription', s.user_id.name)
    return {'success': True, 'message': 'Subscription updated.'}


@admin('POST', r'subscriptions/(?P<sid>\d+)/extend')
def sub_extend(ctx, sid):
    months = int(ctx.data.get('months') or 1)
    if not 1 <= months <= 36:
        raise ApiError('Months must be between 1 and 36.')
    ctx.get('techlink.subscription', sid).action_extend(months)
    return {'success': True, 'message': 'Extended.'}


@admin('DELETE', r'subscriptions/(?P<sid>\d+)/delete')
def sub_delete(ctx, sid):
    s = ctx.get('techlink.subscription', sid)
    if s.payment_ids.filtered(lambda p: p.status == 'paid'):
        raise ApiError('This subscription has paid invoices; deactivate it instead.')
    s.unlink()
    return {'success': True, 'message': 'Deleted.'}


# ---------------------------------------------------------------- payments
def admin_payment_data(p):
    company = p.user_id.tl_company_name or p.user_id.name
    return dict(payment_data(p), company_name=company, email=p.user_id.email,
                receipt_url=file_url(p, 'receipt'), verified_by=p.verified_by.name or None,
                verified_at=iso(p.verified_at))


def payment(ctx, pid):
    return ctx.get('techlink.payment', pid)


@admin('GET', 'payments')
def admin_payments(ctx):
    return results([admin_payment_data(p) for p in ctx.env['techlink.payment'].search([], limit=ctx.limit(1000))])


@admin('POST', r'payments/(?P<pid>\d+)/verify')
def payment_verify(ctx, pid):
    payment(ctx, pid).action_verify()
    return {'success': True, 'message': 'Payment verified.'}


@admin('DELETE', r'payments/(?P<pid>\d+)/delete')
def payment_delete(ctx, pid):
    p = payment(ctx, pid)
    if p.status == 'paid':
        raise ApiError('Paid payments cannot be deleted.')
    ctx.log('delete_payment', 'Deleted %s' % p.invoice_number, 'payment', p.invoice_number)
    p.unlink()
    return {'success': True}


@admin('POST', r'payments/(?P<pid>\d+)/generate-invoice')
def payment_invoice_generate(ctx, pid):
    p = payment(ctx, pid)
    return {'success': True, 'invoice_number': p.invoice_number, 'message': 'Invoice ready.'}


def binary_response(blob, filename):
    raw = base64.b64decode(blob)
    mime = next((m for magic, m, _e in MAGIC if raw.startswith(magic)), 'application/octet-stream')
    return request.make_response(raw, [('Content-Type', mime), ('X-Content-Type-Options', 'nosniff'),
                                       ('Content-Disposition', content_disposition(filename or 'file'))])


@admin('GET', r'payments/(?P<pid>\d+)/download-receipt')
def payment_receipt(ctx, pid):
    p = payment(ctx, pid)
    p = p.with_context(bin_size=False)
    return binary_response(p.receipt, p.receipt_name) if p.receipt else pdf_response(p, 'Receipt')


@admin('GET', r'payments/(?P<pid>\d+)/invoice-pdf')
def payment_pdf(ctx, pid):
    return pdf_response(payment(ctx, pid), 'Invoice')


@admin('POST', r'payments/(?P<pid>\d+)/upload-invoice')
def payment_upload(ctx, pid):
    if not ctx.files.get('attachment'):
        raise ApiError('No file uploaded.')
    blob, name = read_upload(ctx.files['attachment'])
    payment(ctx, pid).write({'invoice': blob, 'invoice_name': name})
    return {'success': True, 'message': 'Invoice uploaded.'}


@admin('POST', r'payments/(?P<pid>\d+)/send-invoice')
def payment_send(ctx, pid):
    p = payment(ctx, pid).with_context(bin_size=False)
    email = str(ctx.data.get('email') or p.user_id.email or '').strip()
    if p.invoice:
        name, data = p.invoice_name, p.invoice
    else:
        response = pdf_response(p, 'Invoice')
        name, data = '%s.pdf' % p.invoice_number, base64.b64encode(response.data)
    attachment = ctx.env['ir.attachment'].create({'name': name, 'datas': data})
    mail = ctx.env['mail.mail'].create({
        'subject': 'TechLink invoice %s' % p.invoice_number, 'email_to': email,
        'body_html': '<p>Please find your invoice attached.</p>', 'attachment_ids': [(4, attachment.id)]})
    mail.send()
    if mail.exists() and mail.state == 'exception':
        raise ApiError('The email could not be sent. Check the outgoing mail server.')
    return {'success': True, 'message': 'Invoice sent to %s.' % email}


# ---------------------------------------------------------------- dashboard
def paid_payments(ctx):
    return ctx.env['techlink.payment'].search([('status', '=', 'paid')])


def months():
    today = fields.Date.today().replace(day=1)
    return [today - relativedelta(months=i) for i in range(5, -1, -1)]


@admin('GET', 'dashboard/stats')
def stats(ctx):
    Users = ctx.env['res.users']
    return {'success': True, 'total_users': Users.search_count([('techlink_role', '!=', False)]),
            'total_projects': ctx.env['techlink.project'].search_count([]),
            'active_subscriptions': ctx.env['techlink.subscription'].search_count([('status', '=', 'active')]),
            'total_revenue': sum(paid_payments(ctx).mapped('amount')),
            'pending_verifications': pending(ctx)['pending_verifications']}


def pending(ctx):
    count = lambda model, domain: ctx.env[model].search_count(domain)
    return {'success': True,
            'pending_verifications': count('res.users', [('techlink_role', 'in', ('client', 'provider')),
                                                         ('tl_verified', '=', False), ('tl_rejected', '=', False)]),
            'pending_payments': count('techlink.payment', [('status', 'in', ('pending', 'under_verification'))]),
            'pending_projects': count('techlink.project', [('status', '=', 'pending')]),
            'active_proposals': count('techlink.proposal', [('status', '=', 'pending')])}


admin('GET', 'dashboard/pending-actions')(pending)


# these four return plain arrays because the React charts expect them
def array(payload):
    return request.make_json_response(payload)


@admin('GET', 'dashboard/user-growth')
def user_growth(ctx):
    found = ctx.env['res.users'].search([('techlink_role', '!=', False)])
    return array([{'month': m.strftime('%b'), 'users': len(found.filtered(
        lambda u: u.create_date.date() < m + relativedelta(months=1)))} for m in months()])


@admin('GET', 'dashboard/revenue-trends')
def revenue_trends(ctx):
    found = paid_payments(ctx)
    return array([{'month': m.strftime('%b'), 'revenue': sum(found.filtered(
        lambda p: p.verified_at and (p.verified_at.year, p.verified_at.month) == (m.year, m.month)
    ).mapped('amount'))} for m in months()])


@admin('GET', 'dashboard/project-categories')
def categories(ctx):
    counts = Counter(p.service for p in ctx.env['techlink.project'].search([]))
    return array([{'category': c, 'count': n} for c, n in counts.most_common(6)])


@admin('GET', 'dashboard/recent-activity')
def recent_activity(ctx):
    return array([{'id': a.id, 'text': a.description, 'time': iso(a.create_date), 'type': a.target_type}
                  for a in ctx.env['techlink.activity'].search([], limit=8)])


@admin('GET', 'dashboard/revenue-by-method')
def revenue_method(ctx):
    found = paid_payments(ctx)
    total = sum(found.mapped('amount'))
    items = []
    for key, label in ctx.env['techlink.payment']._fields['method'].selection:
        own = found.filtered(lambda p: p.method == key)
        if own:
            amount = sum(own.mapped('amount'))
            items.append({'method': label, 'amount': amount, 'count': len(own),
                          'percentage': round(amount * 100 / total) if total else 0})
    return results(items, total_amount=total)


@admin('GET', 'dashboard/top-providers')
def top_paying(ctx):
    totals, count = Counter(), Counter()
    for p in paid_payments(ctx):
        totals[p.user_id] += p.amount
        count[p.user_id] += 1
    return results([{'provider_name': u.tl_company_name or u.name, 'email': u.email, 'revenue': amount,
                     'payments': count[u]} for u, amount in totals.most_common(5)])


# ---------------------------------------------------------------- activity log
@admin('GET', 'activities')
def activities(ctx):
    a, domain = ctx.args, []
    if a.get('action'):
        domain.append(('action', '=', a['action']))
    if a.get('search'):
        domain += ['|', ('description', 'ilike', a['search']), ('user_id.name', 'ilike', a['search'])]
    if a.get('date_from'):
        domain.append(('create_date', '>=', fields.Date.to_date(a['date_from'])))
    if a.get('date_to'):
        domain.append(('create_date', '<', fields.Date.to_date(a['date_to']) + relativedelta(days=1)))
    Activity = ctx.env['techlink.activity']
    found = Activity.search(domain, limit=ctx.limit(50), offset=max(0, int(a.get('offset') or 0)))
    return {'success': True, 'count': Activity.search_count(domain), 'results': [{
        'id': x.id, 'action': x.action, 'action_display': x.action.replace('_', ' ').title(),
        'admin_name': x.user_id.name or 'System', 'admin_email': x.user_id.email or '',
        'target_type': x.target_type or '', 'target_name': x.target_name or '',
        'description': x.description, 'ip_address': x.ip_address or '',
        'created_at': iso(x.create_date)} for x in found]}


@admin('GET', 'activities/stats')
def activity_stats(ctx):
    today = fields.Date.today()
    count = lambda since: ctx.env['techlink.activity'].search_count([('create_date', '>=', since)] if since else [])
    return {'success': True, 'total': count(None), 'today': count(today),
            'this_week': count(today - relativedelta(days=today.weekday())), 'this_month': count(today.replace(day=1))}


@admin('DELETE', r'activities/(?P<aid>\d+)/delete')
def activity_delete(ctx, aid):
    ctx.get('techlink.activity', aid).unlink()
    return {'success': True}


@admin('POST', 'activities/clear-old')
def activity_clear(ctx):
    days = max(7, int(ctx.data.get('days') or 30))
    old = ctx.env['techlink.activity'].search(
        [('create_date', '<', fields.Datetime.now() - relativedelta(days=days))])
    n = len(old)
    old.unlink()
    return {'success': True, 'message': '%s activities removed.' % n}


# ---------------------------------------------------------------- settings
SECTIONS = {
    'general': {'platformName': 'platform_name', 'platformEmail': 'platform_email',
                'platformPhone': 'platform_phone', 'platformAddress': 'platform_address', 'currency': 'currency',
                'timezone': 'timezone', 'maintenanceMode': 'maintenance_mode',
                'registrationOpen': 'registration_open'},
    'payment': {'mpesaNumber': 'mpesa_number', 'airtelNumber': 'airtel_number',
                'halopesaNumber': 'halopesa_number', 'mixxNumber': 'mixx_number', 'crdbAccount': 'crdb_account',
                'nmbAccount': 'nmb_account', 'bankName': 'bank_name', 'accountName': 'account_name'},
    'notifications': {'emailNotifications': 'email_notifications', 'smsNotifications': 'sms_notifications',
                      'newUserAlert': 'new_user_alert', 'newProjectAlert': 'new_project_alert',
                      'paymentAlert': 'payment_alert', 'subscriptionAlert': 'subscription_alert',
                      'dailyDigest': 'daily_digest'},
    'security': {'twoFactorAuth': 'two_factor_auth', 'sessionTimeout': 'session_timeout',
                 'maxLoginAttempts': 'max_login_attempts', 'passwordPolicy': 'password_policy'},
}


@admin('GET', 'settings')
def settings_get(ctx):
    s = ctx.env['techlink.settings'].get()
    data = {section: {k: s[f] for k, f in keys.items()} for section, keys in SECTIONS.items()}
    data['plans'] = [{'id': p.code, 'name': p.name, 'price': p.price, 'leads': p.leads,
                      'features': (p.features or '').splitlines()} for p in ctx.env['techlink.plan'].search([])]
    u = ctx.user
    data['profile'] = {'name': u.name, 'email': u.email, 'phone': u.phone or '', 'profile_image': image_url(u)}
    return dict(data, success=True)


@admin('PUT', 'settings/update')
def settings_update(ctx):
    vals = {f: ctx.data[section][k] for section, keys in SECTIONS.items()
            for k, f in keys.items() if k in (ctx.data.get(section) or {})}
    for f, low in (('session_timeout', 5), ('max_login_attempts', 3)):
        if f in vals:
            vals[f] = max(low, int(vals[f]))
    ctx.env['techlink.settings'].get().write(vals)
    ctx.log('update_settings', 'Updated platform settings', 'settings', 'Platform')
    return {'success': True}


@admin('PUT', 'settings/plans')
def settings_plans(ctx):
    for item in ctx.data.get('plans') or []:
        p = ctx.env['techlink.plan'].search([('code', '=', item.get('id'))], limit=1)
        if p:
            feats = item.get('features') or []
            p.write({'name': item.get('name') or p.name, 'price': max(0, int(item.get('price', p.price))),
                     'leads': max(0, int(item.get('leads', p.leads))),
                     'features': '\n'.join(feats) if isinstance(feats, list) else feats})
    ctx.log('update_plans', 'Updated subscription plans', 'settings', 'Plans')
    return {'success': True}


@admin('PUT', 'profile/update')
def admin_profile(ctx):
    d, u = ctx.data, ctx.user
    if d.get('new_password'):
        set_password(ctx, d.get('current_password'), d['new_password'], d.get('confirm_password'))
    vals = {k: d[k] for k in ('name', 'phone') if d.get(k)}
    email = str(d.get('email') or '').strip().lower()
    if email and email != (u.email or '').lower():
        if ctx.env['res.users'].with_context(active_test=False).search_count(
                [('login', '=ilike', email), ('id', '!=', u.id)]):
            raise ApiError('That email address cannot be used.')
        # the Odoo super admin keeps the login name used for /web
        vals['email'] = email
        if not u.has_group('base.group_system'):
            vals['login'] = email
    u.write(vals)
    return {'success': True, 'user': user_data(u)}
