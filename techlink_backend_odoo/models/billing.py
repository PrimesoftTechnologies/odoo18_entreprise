from dateutil.relativedelta import relativedelta
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .common import check_admin

METHODS = [('mpesa', 'M-Pesa'), ('airtel', 'Airtel Money'), ('halopesa', 'HaloPesa'),
           ('mixx', 'Mixx by Yass'), ('crdb', 'CRDB Bank'), ('nmb', 'NMB Bank')]


class Plan(models.Model):
    _name = 'techlink.plan'
    _description = 'Subscription Plan'
    _order = 'price'

    name = fields.Char(required=True)
    code = fields.Char(required=True)
    price = fields.Integer(required=True)
    leads = fields.Integer('Leads per month')
    features = fields.Text(help='One feature per line')
    active = fields.Boolean(default=True)

    _sql_constraints = [('code_uniq', 'unique(code)', 'Plan code must be unique.')]


class Subscription(models.Model):
    _name = 'techlink.subscription'
    _description = 'Subscription'
    _order = 'id desc'
    _rec_name = 'user_id'

    user_id = fields.Many2one('res.users', 'Software Company', required=True, ondelete='cascade', index=True)
    plan_id = fields.Many2one('techlink.plan', required=True, ondelete='restrict')
    status = fields.Selection([('pending', 'Pending'), ('under_verification', 'Under Verification'),
                               ('active', 'Active'), ('expired', 'Expired')], default='pending', required=True)
    start_date = fields.Date()
    end_date = fields.Date()
    leads_used = fields.Integer()
    payment_ids = fields.One2many('techlink.payment', 'subscription_id')

    def action_activate(self, months=1):
        check_admin(self.env)
        today = fields.Date.context_today(self)
        for s in self.sudo():
            self.search([('user_id', '=', s.user_id.id), ('status', '=', 'active'), ('id', '!=', s.id)]
                        ).sudo().write({'status': 'expired'})
            s.write({'status': 'active', 'start_date': today,
                     'end_date': today + relativedelta(months=months), 'leads_used': 0})
            self.env['techlink.notification'].push(
                s.user_id, 'Subscription active', '%s until %s' % (s.plan_id.name, s.end_date), 'subscription')
            self.env['techlink.project'].sudo().search(
                [('status', 'in', ('open', 'closing_soon'))])._distribute_leads(s.user_id)
        return True

    def action_approve(self):
        check_admin(self.env)
        for s in self.sudo():
            payment = s.payment_ids.filtered(lambda p: p.status != 'paid')[:1]
            if payment:
                payment.action_verify()
            else:
                s.action_activate()
        return True

    def action_expire(self):
        check_admin(self.env)
        self.sudo().write({'status': 'expired'})
        return True

    def action_extend(self, months=1):
        check_admin(self.env)
        today = fields.Date.context_today(self)
        for s in self.sudo():
            base = max(s.end_date or today, today)
            s.write({'end_date': base + relativedelta(months=months), 'status': 'active'})
        return True

    @api.model
    def _cron_expire(self):
        today = fields.Date.context_today(self)
        expired = self.search([('status', '=', 'active'), ('end_date', '<', today)])
        expired.write({'status': 'expired'})
        self.env['techlink.notification'].push(
            expired.user_id, 'Subscription expired', 'Renew to keep receiving leads.', 'subscription')


class Payment(models.Model):
    _name = 'techlink.payment'
    _description = 'Subscription Payment'
    _order = 'id desc'
    _rec_name = 'invoice_number'

    invoice_number = fields.Char(readonly=True, copy=False)
    user_id = fields.Many2one('res.users', 'Software Company', required=True, ondelete='cascade', index=True)
    subscription_id = fields.Many2one('techlink.subscription', ondelete='cascade')
    plan_id = fields.Many2one('techlink.plan', ondelete='restrict')
    amount = fields.Integer('Amount (TZS)', required=True)
    method = fields.Selection(METHODS, default='mpesa')
    transaction_id = fields.Char()
    payment_date = fields.Date()
    receipt = fields.Binary(attachment=True)
    receipt_name = fields.Char()
    invoice = fields.Binary('Uploaded Invoice', attachment=True)
    invoice_name = fields.Char()
    status = fields.Selection([('pending', 'Pending'), ('under_verification', 'Under Verification'),
                               ('paid', 'Paid'), ('failed', 'Failed')], default='pending', required=True)
    verified_by = fields.Many2one('res.users', readonly=True)
    verified_at = fields.Datetime(readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals['invoice_number'] = self.env['ir.sequence'].sudo().next_by_code('techlink.payment')
        return super().create(vals_list)

    def action_verify(self):
        check_admin(self.env)
        for p in self.sudo():
            if p.status == 'paid':
                raise UserError(_('Already verified.'))
            p.write({'status': 'paid', 'verified_by': self.env.uid, 'verified_at': fields.Datetime.now(),
                     'payment_date': p.payment_date or fields.Date.context_today(p)})
            if p.subscription_id:
                p.subscription_id.action_activate()
            self.env['techlink.activity'].log(
                self.env.user, 'verify_payment', 'Verified payment %s' % p.invoice_number, 'payment', p.invoice_number)
        return True

    def action_fail(self):
        check_admin(self.env)
        for p in self.sudo().filtered(lambda p: p.status != 'paid'):
            p.status = 'failed'
            if p.subscription_id.status != 'active':
                p.subscription_id.status = 'pending'
            self.env['techlink.notification'].push(
                p.user_id, 'Payment rejected', 'Invoice %s: please submit again.' % p.invoice_number, 'payment')
        return True
