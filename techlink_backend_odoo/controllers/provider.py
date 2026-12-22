"""Software company: leads, clients, staff, dashboard, analytics, subscription."""
import io
from collections import Counter

from dateutil.relativedelta import relativedelta
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from odoo import fields
from odoo.http import content_disposition, request

from .base import ApiError, iso, read_upload, results, route

LEAD_STATUS = {'new': 'New', 'contacted': 'Contacted', 'in_progress': 'In Progress', 'closed': 'Closed'}
PAY_STATUS = {'pending': 'Pending', 'under_verification': 'Under Verification', 'paid': 'Paid',
              'failed': 'Failed'}


def mine(ctx):
    return [('provider_id', '=', ctx.user.id)]


def lead_data(l):
    return {'id': l.id, 'company': l.company_name, 'company_name': l.company_name, 'email': l.email,
            'phone': l.phone, 'service': l.service, 'budget': l.budget, 'description': l.description,
            'status': LEAD_STATUS[l.status], 'priority': l.priority, 'assigned_to': l.assigned_to or '',
            'follow_up_date': iso(l.follow_up_date), 'project_request_id': l.project_id.id or None,
            'created_at': iso(l.create_date), 'date': iso(l.create_date)}


def leads_of(ctx, limit=None):
    return ctx.env['techlink.lead'].search(mine(ctx), limit=limit)


@route('GET', 'leads', 'provider')
def leads(ctx):
    return results([lead_data(l) for l in leads_of(ctx, ctx.limit(500))])


@route('GET', 'leads/recent', 'provider')
def leads_recent(ctx):
    return results([lead_data(l) for l in leads_of(ctx, ctx.limit(5))])


@route('GET', r'leads/(?P<lid>\d+)', 'provider')
def lead_one(ctx, lid):
    return dict(lead_data(ctx.get('techlink.lead', lid, mine(ctx))), success=True)


@route('DELETE', r'leads/(?P<lid>\d+)', 'provider')
def lead_delete(ctx, lid):
    # archived, so the quota and the project are not handed out again
    ctx.get('techlink.lead', lid, mine(ctx)).active = False
    return {'success': True}


@route('PATCH', r'leads/(?P<lid>\d+)/update-status', 'provider')
def lead_status(ctx, lid):
    lead = ctx.get('techlink.lead', lid, mine(ctx))
    status = str(ctx.data.get('status', '')).lower().replace(' ', '_')
    if status not in LEAD_STATUS:
        raise ApiError('Invalid status.')
    lead.status = status
    return {'success': True, 'data': lead_data(lead)}


@route('PATCH', r'leads/(?P<lid>\d+)/assign', 'provider')
def lead_assign(ctx, lid):
    lead = ctx.get('techlink.lead', lid, mine(ctx))
    lead.write({'assigned_to': ctx.data.get('assigned_to'),
                'follow_up_date': ctx.data.get('follow_up_date') or False})
    return {'success': True, 'data': lead_data(lead)}


@route('GET', 'leads/status-count', 'provider')
@route('GET', 'leads/status_count', 'provider')
def lead_counts(ctx):
    counts = Counter(l.status for l in leads_of(ctx))
    return dict({k: counts[k] for k in LEAD_STATUS}, success=True)


@route('GET', 'leads/by-service', 'provider')
def lead_services(ctx):
    counts = Counter(l.service for l in leads_of(ctx))
    return results([{'service': s, 'count': c} for s, c in counts.most_common()])


@route('GET', 'leads/monthly-growth', 'provider')
def lead_growth(ctx):
    found = leads_of(ctx)
    today = fields.Date.today()
    items = []
    for back in range(5, -1, -1):
        month = today - relativedelta(months=back)
        n = len([l for l in found if (l.create_date.year, l.create_date.month) == (month.year, month.month)])
        items.append({'month': month.strftime('%b'), 'leads': n, 'count': n})
    return results(items)


# ---------------------------------------------------------------- clients & staff
CLIENT_KEYS = ('company_name', 'contact_person', 'email', 'phone', 'service', 'status', 'location',
               'industry', 'description', 'notes', 'project_progress', 'project_status',
               'project_start_date', 'project_end_date')
STAFF_KEYS = ('name', 'email', 'phone', 'role', 'department', 'status')


def client_data(c):
    data = {k: c[k] or '' for k in CLIENT_KEYS if not k.endswith('_date')}
    data.update({'id': c.id, 'company': c.company_name, 'name': c.company_name, 'contact': c.contact_person,
                 'project_progress': c.project_progress, 'project_start_date': iso(c.project_start_date),
                 'project_end_date': iso(c.project_end_date), 'projects': 1 if c.project_status else 0,
                 'created_at': iso(c.create_date), 'date': iso(c.create_date)})
    return data


def client_vals(ctx):
    d = dict(ctx.data)
    d.setdefault('company_name', d.get('company') or d.get('name'))
    d.setdefault('contact_person', d.get('contact'))
    vals = {k: d[k] for k in CLIENT_KEYS if k in d and d[k] is not None}
    if 'project_progress' in vals:
        vals['project_progress'] = max(0, min(100, int(vals['project_progress'] or 0)))
    for k in ('project_start_date', 'project_end_date'):
        if k in vals:
            vals[k] = vals[k] or False
    return vals


@route('GET', 'clients', 'provider')
@route('GET', 'clients/recent', 'provider')
def clients(ctx):
    found = ctx.env['techlink.client'].search(mine(ctx), limit=ctx.limit(500))
    return results([client_data(c) for c in found])


@route('POST', 'clients', 'provider')
def client_create(ctx):
    vals = client_vals(ctx)
    if not vals.get('company_name'):
        raise ApiError('Required: company name')
    c = ctx.env['techlink.client'].create(dict(vals, provider_id=ctx.user.id))
    return {'success': True, 'message': 'Client added.', 'data': client_data(c)}


@route('PUT', r'clients/(?P<cid>\d+)/update', 'provider')
def client_update(ctx, cid):
    c = ctx.get('techlink.client', cid, mine(ctx))
    c.write({k: v for k, v in client_vals(ctx).items() if k != 'company_name' or v})
    return {'success': True, 'message': 'Client updated.', 'data': client_data(c)}


@route('DELETE', r'clients/(?P<cid>\d+)/delete', 'provider')
def client_delete(ctx, cid):
    ctx.get('techlink.client', cid, mine(ctx)).unlink()
    return {'success': True, 'message': 'Client deleted.'}


def staff_data(s):
    assigned = s.env['techlink.lead'].search_count(
        [('provider_id', '=', s.provider_id.id), ('assigned_to', '=', s.name)])
    data = {k: s[k] or '' for k in STAFF_KEYS}
    data.update({'id': s.id, 'leads_assigned': assigned, 'leadsAssigned': assigned, 'projects': 0,
                 'avatar': ''.join(w[0] for w in s.name.split()[:2]).upper(),
                 'created_at': iso(s.create_date), 'joinDate': iso(s.create_date.date())})
    return data


@route('GET', 'staff', 'provider')
def staff(ctx):
    return results([staff_data(s) for s in ctx.env['techlink.staff'].search(mine(ctx))])


@route('POST', 'staff', 'provider')
def staff_create(ctx):
    ctx.required('name')
    s = ctx.env['techlink.staff'].create(dict(
        {k: ctx.data[k] for k in STAFF_KEYS if ctx.data.get(k)}, provider_id=ctx.user.id))
    return {'success': True, 'message': 'Staff added.', 'data': staff_data(s)}


@route('PUT', r'staff/(?P<sid>\d+)/update', 'provider')
def staff_update(ctx, sid):
    s = ctx.get('techlink.staff', sid, mine(ctx))
    s.write({k: ctx.data[k] for k in STAFF_KEYS if k in ctx.data and (ctx.data[k] or k != 'name')})
    return {'success': True, 'data': staff_data(s)}


@route('DELETE', r'staff/(?P<sid>\d+)/delete', 'provider')
def staff_delete(ctx, sid):
    ctx.get('techlink.staff', sid, mine(ctx)).unlink()
    return {'success': True}


@route('GET', 'staff/performance', 'provider')
def staff_performance(ctx):
    found = leads_of(ctx)
    items = []
    for s in ctx.env['techlink.staff'].search(mine(ctx)):
        own = found.filtered(lambda l: l.assigned_to == s.name)
        done = len(own.filtered(lambda l: l.status == 'closed'))
        items.append({'name': s.name, 'leads': len(own), 'converted': done,
                      'rate': round(done * 100 / len(own)) if own else 0})
    return results(items)


# ---------------------------------------------------------------- dashboard
def provider_stats(ctx):
    found = leads_of(ctx)
    clients = ctx.env['techlink.client'].search(mine(ctx))
    accepted = ctx.env['techlink.proposal'].search([('provider_id', '=', ctx.user.id), ('status', '=', 'accepted')])
    revenue = sum(int(''.join(c for c in (p.estimated_cost or '') if c.isdigit()) or 0) for p in accepted)
    closed = len(found.filtered(lambda l: l.status == 'closed'))
    data = {'total_leads': len(found), 'new_leads': len(found.filtered(lambda l: l.status == 'new')),
            'total_clients': len(clients), 'active_clients': len(clients.filtered(lambda c: c.status == 'Active')),
            'completed_projects': len(accepted.filtered(lambda p: p.project_id.status == 'completed')),
            'current_projects': len(accepted.filtered(lambda p: p.project_id.status == 'in_progress')),
            'revenue': revenue, 'total_revenue': revenue, 'last_month_revenue': 0, 'growth': 0,
            'conversion_rate': round(closed * 100 / len(found)) if found else 0}
    data.update({'totalLeads': data['total_leads'], 'newLeads': data['new_leads'],
                 'activeClients': data['active_clients'], 'conversionRate': data['conversion_rate']})
    return dict(data, success=True)


route('GET', 'dashboard/provider', 'provider')(provider_stats)
route('GET', 'analytics/provider', 'provider')(provider_stats)


@route('GET', 'activities/recent')
def my_activity(ctx):
    found = ctx.env['techlink.notification'].search([('user_id', '=', ctx.user.id)], limit=ctx.limit(10))
    return results([{'id': n.id, 'type': n.type, 'text': '%s: %s' % (n.title, n.message or ''),
                     'message': n.message, 'created_at': iso(n.create_date), 'timestamp': iso(n.create_date),
                     'time': iso(n.create_date)} for n in found])


# ---------------------------------------------------------------- subscription & payments
def current_sub(ctx):
    Sub = ctx.env['techlink.subscription']
    return ctx.user.tl_subscription() or Sub.search([('user_id', '=', ctx.user.id)], limit=1)


def features(plan):
    return [f.strip() for f in (plan.features or '').splitlines() if f.strip()]


@route('GET', 'subscriptions/current', 'provider')
def subscription_current(ctx):
    s = current_sub(ctx)
    if not s:
        return {'success': True, 'plan': None, 'status': 'Inactive'}
    status = dict(s._fields['status'].selection)[s.status]
    return {'success': True, 'id': s.id, 'plan': s.plan_id.name, 'plan_id': s.plan_id.code,
            'amount': s.plan_id.price, 'currency': 'TZS', 'period': 'month', 'status': status,
            'next_billing': iso(s.end_date), 'nextBilling': iso(s.end_date), 'leads_used': s.leads_used,
            'leads_total': s.plan_id.leads, 'leadsUsed': s.leads_used, 'leadsTotal': s.plan_id.leads,
            'features': features(s.plan_id)}


@route('GET', 'subscriptions/plans', 'provider')
def plans(ctx):
    active = ctx.user.tl_subscription().plan_id
    return {'success': True, 'plans': [{
        'id': p.code, 'name': p.name, 'amount': p.price, 'currency': 'TZS', 'period': 'month',
        'leads': p.leads, 'features': features(p), 'isCurrent': p == active,
        'isUpgrade': bool(active) and p.price > active.price,
        'isDowngrade': bool(active) and p.price < active.price}
        for p in ctx.env['techlink.plan'].search([])]}


def payment_data(p):
    method = dict(p._fields['method'].selection).get(p.method, '')
    return {'id': p.id, 'invoice_number': p.invoice_number, 'transaction_id': p.transaction_id,
            'amount': p.amount, 'plan': p.plan_id.name, 'status': PAY_STATUS[p.status], 'method': method,
            'payment_method': method, 'date': iso(p.payment_date or p.create_date.date()),
            'payment_date': iso(p.payment_date or p.create_date.date()), 'created_at': iso(p.create_date)}


@route('GET', 'subscriptions/payments', 'provider')
def payments(ctx):
    found = ctx.env['techlink.payment'].search([('user_id', '=', ctx.user.id)])
    return results([payment_data(p) for p in found])


def open_payment(ctx, plan):
    """One unpaid invoice per plan; the price always comes from the server."""
    Payment = ctx.env['techlink.payment']
    found = Payment.search([('user_id', '=', ctx.user.id), ('plan_id', '=', plan.id),
                            ('status', 'in', ('pending', 'failed'))], limit=1)
    if found:
        found.amount = plan.price
        return found
    sub = ctx.env['techlink.subscription'].create({'user_id': ctx.user.id, 'plan_id': plan.id})
    return Payment.create({'user_id': ctx.user.id, 'subscription_id': sub.id, 'plan_id': plan.id,
                           'amount': plan.price})


def find_plan(ctx, key):
    plan = ctx.env['techlink.plan'].search([('code', '=', str(key or '').lower())], limit=1)
    if not plan:
        raise ApiError('Unknown plan.')
    return plan


@route('POST', 'subscriptions/upgrade', 'provider')
def upgrade(ctx):
    payment = open_payment(ctx, find_plan(ctx, ctx.data.get('plan_id')))
    return {'success': True, 'message': 'Invoice created.', 'payment_id': payment.id,
            'invoice_number': payment.invoice_number, 'amount': payment.amount}


@route('POST', 'subscriptions/submit-payment', 'provider')
def submit_payment(ctx):
    d = ctx.data
    reference = str(d.get('transaction_id') or '').strip()
    if not reference:
        raise ApiError('Transaction ID is required.')
    if ctx.env['techlink.payment'].search_count(
            [('transaction_id', '=ilike', reference), ('status', 'in', ('under_verification', 'paid'))]):
        raise ApiError('This transaction ID has already been used.')
    payment = open_payment(ctx, find_plan(ctx, d.get('plan')))
    vals = {'transaction_id': reference, 'payment_date': d.get('payment_date') or fields.Date.today(),
            'status': 'under_verification'}
    if d.get('payment_method') in dict(payment._fields['method'].selection):
        vals['method'] = d['payment_method']
    if ctx.files.get('receipt'):
        vals['receipt'], vals['receipt_name'] = read_upload(ctx.files['receipt'])
    payment.write(vals)
    if payment.subscription_id.status != 'active':
        payment.subscription_id.status = 'under_verification'
    if ctx.env['techlink.settings'].get().payment_alert:
        ctx.env['techlink.notification'].push_admins(
            'Payment to verify', '%s - %s' % (ctx.user.name, payment.invoice_number), 'payment')
    return {'success': True, 'message': 'Payment submitted for verification.', 'data': payment_data(payment)}


def pdf_response(payment, title):
    settings = payment.env['techlink.settings'].get()
    out = io.BytesIO()
    pdf = canvas.Canvas(out, pagesize=A4)
    pdf.setFont('Helvetica-Bold', 18)
    pdf.drawString(50, 790, settings.platform_name or 'TechLink Tanzania')
    pdf.setFont('Helvetica', 11)
    pdf.drawString(50, 772, '%s | %s' % (settings.platform_email, settings.platform_phone))
    pdf.setFont('Helvetica-Bold', 14)
    pdf.drawString(50, 735, '%s %s' % (title, payment.invoice_number))
    pdf.setFont('Helvetica', 11)
    rows = [('Company', payment.user_id.tl_company_name or payment.user_id.name),
            ('Email', payment.user_id.email), ('Plan', payment.plan_id.name),
            ('Amount', 'TZS {:,}'.format(payment.amount)),
            ('Method', dict(payment._fields['method'].selection).get(payment.method)),
            ('Transaction ID', payment.transaction_id or '-'),
            ('Date', iso(payment.payment_date or payment.create_date.date())),
            ('Status', PAY_STATUS[payment.status].upper())]
    for i, (label, value) in enumerate(rows):
        pdf.drawString(50, 700 - i * 22, label)
        pdf.drawString(200, 700 - i * 22, str(value or '-'))
    pdf.save()
    name = '%s_%s.pdf' % (title.lower(), payment.invoice_number)
    return request.make_response(out.getvalue(), [
        ('Content-Type', 'application/pdf'), ('Content-Disposition', content_disposition(name))])


def own_payment(ctx, pid):
    return ctx.get('techlink.payment', pid, [('user_id', '=', ctx.user.id)])


@route('GET', r'subscriptions/payments/(?P<pid>\d+)/invoice-pdf', 'provider')
def my_invoice(ctx, pid):
    return pdf_response(own_payment(ctx, pid), 'Invoice')


@route('GET', r'subscriptions/payments/(?P<pid>\d+)/download-receipt', 'provider')
def my_receipt(ctx, pid):
    p = own_payment(ctx, pid)
    return pdf_response(p, 'Receipt' if p.status == 'paid' else 'Invoice')
