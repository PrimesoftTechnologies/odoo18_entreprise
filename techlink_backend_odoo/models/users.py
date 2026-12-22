from odoo import api, fields, models
from .common import check_admin


class Users(models.Model):
    _inherit = 'res.users'

    techlink_role = fields.Selection(
        [('client', 'Business'), ('provider', 'Software Company'), ('admin', 'Admin')], index=True, copy=False)
    tl_company_name = fields.Char('Business/Company Name')
    tl_location = fields.Char('Location')
    tl_industry = fields.Char('Business Industry')
    tl_description = fields.Text('About')
    tl_tin = fields.Char('TIN')
    tl_business_type = fields.Char('Business Type')
    tl_website = fields.Char('Company Website')
    tl_registration_number = fields.Char('Registration No.')
    tl_year_established = fields.Char('Year Established')
    tl_company_size = fields.Char('Company Size')
    tl_linkedin = fields.Char('LinkedIn')
    tl_twitter = fields.Char('Twitter')
    tl_certificate = fields.Binary('Certificate', attachment=True)
    tl_certificate_name = fields.Char()
    tl_attachment = fields.Binary('Company Document', attachment=True)
    tl_attachment_name = fields.Char()
    tl_verified = fields.Boolean('Verified', copy=False)
    tl_rejected = fields.Boolean('Rejected', copy=False)
    tl_top_company = fields.Boolean('Top Company', copy=False)

    def action_tl_verify(self):
        check_admin(self.env)
        users = self.sudo()
        users.write({'tl_verified': True, 'tl_rejected': False})
        self.env['techlink.notification'].push(
            users, 'Account verified', 'Your TechLink account has been verified.', 'verification')
        for u in users.filtered(lambda u: u.techlink_role == 'provider'):
            self.env['techlink.project'].sudo().search([('status', 'in', ('open', 'closing_soon'))])._distribute_leads(u)
        for u in users:
            self.env['techlink.activity'].log(self.env.user, 'verify_user', 'Verified %s' % u.name, 'user', u.name)
        return True

    def action_tl_reject(self):
        check_admin(self.env)
        users = self.sudo()
        users.write({'tl_verified': False, 'tl_rejected': True, 'tl_top_company': False})
        self.env['techlink.notification'].push(
            users, 'Verification rejected', 'Please contact TechLink support.', 'verification')
        return True

    def action_tl_toggle_active(self):
        check_admin(self.env)
        for u in self.sudo().with_context(active_test=False):
            if u.id != self.env.uid and u.techlink_role:
                u.active = not u.active
                self.env['techlink.token'].sudo().search([('user_id', '=', u.id)]).unlink()
        return True

    def action_tl_toggle_top(self):
        check_admin(self.env)
        for u in self.sudo().filtered(lambda u: u.techlink_role == 'provider' and u.tl_verified):
            u.tl_top_company = not u.tl_top_company
        return True

    def tl_subscription(self):
        """The provider's usable (active, not expired) subscription."""
        self.ensure_one()
        return self.env['techlink.subscription'].sudo().search(
            [('user_id', '=', self.id), ('status', '=', 'active'),
             ('end_date', '>=', fields.Date.context_today(self))], limit=1)
