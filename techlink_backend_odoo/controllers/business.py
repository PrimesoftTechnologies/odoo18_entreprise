"""Public project list, business (client) requests, proposals and notifications."""
from odoo import fields

from .base import ApiError, file_url, iso, read_upload, results, route
from ..models.project import PUBLIC

PROJECT_STATUS = {'pending': 'Pending', 'open': 'Open', 'in_progress': 'In Progress',
                  'closing_soon': 'Closing Soon', 'completed': 'Completed', 'closed': 'Closed'}


def project_data(p, private=False):
    """private=True adds the business identity; never set it for public lists."""
    days = (fields.Date.today() - p.create_date.date()).days
    data = {
        'id': p.id, 'title': p.service, 'service': p.service, 'service_needed': p.service,
        'category': p.service, 'description': p.description, 'project_description': p.description,
        'requirements': p.description, 'budget': p.budget, 'budget_range': p.budget,
        'timeline': p.timeline, 'duration': p.timeline, 'status': PROJECT_STATUS[p.status],
        'location': p.user_id.tl_location or 'Tanzania', 'industry': p.user_id.tl_industry or '',
        'featured': p.featured, 'isFeatured': p.featured, 'isNew': days < 3, 'deadline': iso(p.deadline),
        'projectType': p.service, 'experienceLevel': 'Any', 'posted': iso(p.create_date),
        'created_at': iso(p.create_date), 'date': iso(p.create_date), 'proposals_count': len(p.proposal_ids)}
    if private:
        u = p.user_id
        data.update({'company': u.tl_company_name or u.name, 'company_name': u.tl_company_name or u.name,
                     'current_system': p.current_system, 'number_of_users': p.number_of_users,
                     'preferred_contact': p.preferred_contact})
    return data


def proposal_data(p, viewer):
    project, provider, client = p.project_id, p.provider_id, p.project_id.user_id
    pdf = file_url(p, 'pdf')
    data = {
        'id': p.id, 'project': project.id, 'project_id': project.id, 'project_title': project.service,
        'provider': provider.id, 'provider_name': provider.tl_company_name or provider.name,
        'company_name': client.tl_company_name or client.name, 'cover_message': p.cover_message,
        'estimated_cost': p.estimated_cost, 'estimated_duration': p.estimated_duration,
        'additional_notes': p.additional_notes, 'pdf': pdf, 'proposal_pdf': pdf,
        'status': p.status.capitalize(), 'created_at': iso(p.create_date)}
    if viewer.techlink_role == 'admin' or p.status == 'accepted':
        data.update({'client_name': client.name, 'client_email': client.email, 'client_phone': client.phone,
                     'email': provider.email, 'phone': provider.phone})
    return data


@route('GET', 'projects/public', None)
def public_projects(ctx):
    found = ctx.env['techlink.project'].search(
        [('status', 'in', PUBLIC)], order='featured desc, id desc', limit=ctx.limit())
    return results([project_data(p) for p in found])


def own_requests(ctx, limit):
    """Clients see their own; verified providers with a plan see open ones; admins all."""
    u = ctx.user
    Project = ctx.env['techlink.project']
    if u.techlink_role == 'client':
        return Project.search([('user_id', '=', u.id)], limit=limit), True
    if u.techlink_role == 'admin':
        return Project.search([], limit=limit), True
    lead_ids = ctx.env['techlink.lead'].search([('provider_id', '=', u.id)]).project_id.ids
    return Project.search([('id', 'in', lead_ids)], limit=limit), False


@route('GET', 'business/requests')
def requests_list(ctx):
    found, _private = own_requests(ctx, ctx.limit())
    return results([project_data(p, True) for p in found])


@route('GET', 'business/requests/recent', 'client')
def requests_recent(ctx):
    found, _private = own_requests(ctx, ctx.limit(5))
    return results([project_data(p, True) for p in found])


@route('GET', r'business/requests/(?P<pid>\d+)')
def request_detail(ctx, pid):
    found, _private = own_requests(ctx, None)
    project = found.filtered(lambda p: p.id == int(pid))
    if not project:
        raise ApiError('Record not found.', 404)
    return dict(project_data(project, True), success=True)


@route('POST', 'business/requests/create', 'client')
def request_create(ctx):
    ctx.required('service', 'description')
    keys = ('service', 'description', 'budget', 'timeline', 'current_system', 'number_of_users',
            'preferred_contact')
    vals = {k: str(ctx.data.get(k) or '') for k in keys}
    project = ctx.env['techlink.project'].create(dict(vals, user_id=ctx.user.id))
    settings = ctx.env['techlink.settings'].get()
    if settings.new_project_alert:
        ctx.env['techlink.notification'].push_admins(
            'New project request', '%s from %s' % (project.service, ctx.user.name), 'project')
    ctx.log('create_project', 'Submitted %s' % project.service, 'project', project.service)
    if settings.auto_approve_projects:
        project.action_approve()
    return {'success': True, 'message': 'Request submitted.', 'data': project_data(project, True)}


@route('GET', 'business/dashboard', 'client')
def business_dashboard(ctx):
    Project = ctx.env['techlink.project']
    count = lambda *d: Project.search_count([('user_id', '=', ctx.user.id)] + list(d))
    return {'success': True, 'total_requests': count(), 'pending': count(('status', '=', 'pending')),
            'open': count(('status', 'in', ('open', 'closing_soon'))),
            'in_progress': count(('status', '=', 'in_progress')),
            'completed': count(('status', '=', 'completed'))}


# ---------------------------------------------------------------- proposals
@route('GET', 'proposals')
def proposals(ctx):
    u = ctx.user
    domain = {'admin': [], 'provider': [('provider_id', '=', u.id)],
              'client': [('project_id.user_id', '=', u.id)]}[u.techlink_role]
    return results([proposal_data(p, u) for p in ctx.env['techlink.proposal'].search(domain, limit=ctx.limit(500))])


@route('GET', 'proposals/by_project')
def proposals_by_project(ctx):
    domain = [('user_id', '=', ctx.user.id)] if ctx.user.techlink_role != 'admin' else []
    project = ctx.get('techlink.project', ctx.args.get('project_id') or 0, domain)
    return results([proposal_data(p, ctx.user) for p in project.proposal_ids])


@route('POST', 'proposals', 'provider')
def proposal_create(ctx):
    u = ctx.user
    if not u.tl_verified or not u.tl_subscription():
        raise ApiError('You need a verified account and an active subscription to send proposals.', 403)
    pid, message = ctx.required('project', 'cover_message')
    # only projects that reached this company as a lead
    lead = ctx.env['techlink.lead'].search([('provider_id', '=', u.id), ('project_id', '=', int(pid))], limit=1)
    project = lead.project_id
    if not project or project.status not in PUBLIC or project.status == 'in_progress':
        raise ApiError('This project is not open to you.', 403)
    if ctx.env['techlink.proposal'].search_count([('provider_id', '=', u.id), ('project_id', '=', project.id)]):
        raise ApiError('You have already submitted a proposal for this project.')
    vals = {k: ctx.data.get(k) for k in ('estimated_cost', 'estimated_duration', 'additional_notes')}
    if ctx.files.get('proposal_pdf'):
        vals['pdf'], vals['pdf_name'] = read_upload(ctx.files['proposal_pdf'], ('pdf',))
    proposal = ctx.env['techlink.proposal'].create(
        dict(vals, project_id=project.id, provider_id=u.id, cover_message=message))
    lead.status = 'contacted'
    ctx.env['techlink.notification'].push(
        project.user_id, 'New proposal', '%s sent a proposal for %s' % (u.name, project.service), 'proposal')
    return {'success': True, 'message': 'Proposal submitted.', 'data': proposal_data(proposal, u)}


@route('PATCH', r'proposals/(?P<pid>\d+)/update_status')
def proposal_status(ctx, pid):
    domain = [] if ctx.user.techlink_role == 'admin' else [('project_id.user_id', '=', ctx.user.id)]
    proposal = ctx.get('techlink.proposal', pid, domain)
    status = str(ctx.data.get('status', '')).lower()
    if status not in ('accepted', 'rejected'):
        raise ApiError('Invalid status.')
    proposal._decide(status)
    return {'success': True, 'data': proposal_data(proposal, ctx.user)}


# ---------------------------------------------------------------- notifications
def note_data(n):
    return {'id': n.id, 'title': n.title, 'message': n.message, 'text': n.message, 'type': n.type,
            'notification_type': n.type, 'is_read': n.is_read, 'status': 'read' if n.is_read else 'unread',
            'recipient': n.user_id.name, 'created_at': iso(n.create_date), 'timestamp': iso(n.create_date),
            'date': iso(n.create_date)}


def mine(ctx):
    return [('user_id', '=', ctx.user.id)]


@route('GET', 'notifications')
def notifications(ctx):
    found = ctx.env['techlink.notification'].search(mine(ctx), limit=ctx.limit(100))
    return results([note_data(n) for n in found])


@route('GET', 'notifications/unread-count')
def unread(ctx):
    return {'success': True, 'count': ctx.env['techlink.notification'].search_count(
        mine(ctx) + [('is_read', '=', False)])}


@route('POST', r'notifications/(?P<nid>\d+)/mark-read')
def mark_read(ctx, nid):
    ctx.get('techlink.notification', nid, mine(ctx)).is_read = True
    return {'success': True}


@route('POST', 'notifications/mark-all-read')
def mark_all(ctx):
    ctx.env['techlink.notification'].search(mine(ctx) + [('is_read', '=', False)]).write({'is_read': True})
    return {'success': True}


@route('DELETE', r'notifications/(?P<nid>\d+)/delete')
def note_delete(ctx, nid):
    ctx.get('techlink.notification', nid, mine(ctx)).unlink()
    return {'success': True}


@route('POST', 'notifications/create', 'admin')
def note_create(ctx):
    title, message = ctx.required('title', 'message')
    target = str(ctx.data.get('recipient') or 'all').strip().lower()
    role = {'provider': 'provider', 'providers': 'provider', 'client': 'client', 'clients': 'client',
            'businesses': 'client', 'admin': 'admin', 'admins': 'admin'}.get(target)
    Users = ctx.env['res.users']
    if target == 'all':
        users = Users.search([('techlink_role', '!=', False)])
    elif role:
        users = Users.search([('techlink_role', '=', role)])
    else:
        users = Users.search([('login', '=', target), ('techlink_role', '!=', False)])
    if not users:
        raise ApiError('No recipient found.')
    ctx.env['techlink.notification'].push(users, title, message, ctx.data.get('type') or 'system')
    return {'success': True, 'message': 'Sent to %s users.' % len(users)}
