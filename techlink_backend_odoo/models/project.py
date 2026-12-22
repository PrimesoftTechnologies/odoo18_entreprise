from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .common import check_admin

PUBLIC = ('open', 'in_progress', 'closing_soon')


class Project(models.Model):
    _name = 'techlink.project'
    _description = 'Business Project Request'
    _order = 'id desc'
    _rec_name = 'service'

    user_id = fields.Many2one('res.users', 'Business', required=True, ondelete='cascade', index=True)
    service = fields.Char(required=True)
    description = fields.Text(required=True)
    budget = fields.Char()
    timeline = fields.Char()
    current_system = fields.Char()
    number_of_users = fields.Char()
    preferred_contact = fields.Char()
    deadline = fields.Date()
    featured = fields.Boolean()
    status = fields.Selection([
        ('pending', 'Pending Approval'), ('open', 'Open'), ('in_progress', 'In Progress'),
        ('closing_soon', 'Closing Soon'), ('completed', 'Completed'), ('closed', 'Closed')],
        default='pending', required=True, index=True)
    proposal_ids = fields.One2many('techlink.proposal', 'project_id')

    def action_approve(self):
        check_admin(self.env)
        for p in self.sudo().filtered(lambda p: p.status == 'pending'):
            p.status = 'open'
            self.env['techlink.notification'].push(
                p.user_id, 'Project published', 'Your "%s" request is now live.' % p.service, 'project')
            p._distribute_leads()
        return True

    def action_close(self):
        check_admin(self.env)
        self.sudo().write({'status': 'closed'})
        return True

    def _distribute_leads(self, providers=None):
        """Give each eligible provider a lead, within the plan's lead quota."""
        providers = providers or self.env['res.users'].sudo().search(
            [('techlink_role', '=', 'provider'), ('tl_verified', '=', True)])
        Lead = self.env['techlink.lead'].sudo()
        for provider in providers:
            sub = provider.tl_subscription()
            if not sub or not provider.tl_verified:
                continue
            for p in self:
                if sub.leads_used >= sub.plan_id.leads:
                    break
                if Lead.with_context(active_test=False).search_count(
                        [('provider_id', '=', provider.id), ('project_id', '=', p.id)]):
                    continue
                client = p.user_id
                Lead.create({
                    'provider_id': provider.id, 'project_id': p.id,
                    'company_name': client.tl_company_name or client.name, 'email': client.email,
                    'phone': client.phone, 'service': p.service, 'budget': p.budget,
                    'description': p.description})
                sub.leads_used += 1
                self.env['techlink.notification'].push(
                    provider, 'New project lead', '%s - %s' % (p.service, p.budget or ''), 'lead')


class Proposal(models.Model):
    _name = 'techlink.proposal'
    _description = 'Proposal'
    _order = 'id desc'
    _rec_name = 'project_id'

    project_id = fields.Many2one('techlink.project', required=True, ondelete='cascade', index=True)
    provider_id = fields.Many2one('res.users', 'Software Company', required=True, ondelete='cascade', index=True)
    cover_message = fields.Text(required=True)
    estimated_cost = fields.Char()
    estimated_duration = fields.Char()
    additional_notes = fields.Text()
    pdf = fields.Binary(attachment=True)
    pdf_name = fields.Char()
    status = fields.Selection(
        [('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')],
        default='pending', required=True)

    _sql_constraints = [('one_per_provider', 'unique(project_id, provider_id)',
                         'You have already submitted a proposal for this project.')]

    def action_accept(self):
        self._decide('accepted')
        return True

    def action_reject(self):
        self._decide('rejected')
        return True

    def _decide(self, status):
        for p in self:
            if not (self.env.su or p.project_id.user_id == self.env.user):
                check_admin(self.env)
            p = p.sudo()
            if p.status != 'pending':
                raise UserError(_('This proposal has already been decided.'))
            if status == 'accepted':
                if p.project_id.status not in PUBLIC:
                    raise UserError(_('This project is not open.'))
                if p.project_id.proposal_ids.filtered(lambda x: x.status == 'accepted'):
                    raise UserError(_('Another company has already been selected.'))
                p.project_id.status = 'in_progress'
                others = p.project_id.proposal_ids.filtered(lambda x: x.status == 'pending') - p
                others.write({'status': 'rejected'})
                self.env['techlink.notification'].push(
                    others.provider_id, 'Proposal not selected', p.project_id.service, 'proposal')
            p.status = status
            self.env['techlink.notification'].push(
                p.provider_id, 'Proposal %s' % status, p.project_id.service, 'proposal')


class Lead(models.Model):
    _name = 'techlink.lead'
    _description = 'Lead'
    _order = 'id desc'
    _rec_name = 'company_name'

    provider_id = fields.Many2one('res.users', required=True, ondelete='cascade', index=True)
    project_id = fields.Many2one('techlink.project', ondelete='set null')
    active = fields.Boolean(default=True)
    company_name = fields.Char()
    email = fields.Char()
    phone = fields.Char()
    service = fields.Char()
    budget = fields.Char()
    description = fields.Text()
    status = fields.Selection([('new', 'New'), ('contacted', 'Contacted'),
                               ('in_progress', 'In Progress'), ('closed', 'Closed')], default='new')
    priority = fields.Char(default='Medium')
    assigned_to = fields.Char()
    follow_up_date = fields.Date()
