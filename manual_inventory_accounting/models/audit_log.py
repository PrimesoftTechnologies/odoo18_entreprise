from odoo import api, fields, models
from odoo.exceptions import UserError


class MiaAuditLog(models.Model):
    _name = 'mia.audit.log'
    _description = 'Manual Inventory Accounting Audit Log'
    _order = 'create_date desc, id desc'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    event_id = fields.Many2one('mia.stock.event', string='Accounting Event', index=True, ondelete='set null')
    account_move_id = fields.Many2one('account.move', string='Journal Entry', index=True, ondelete='set null')
    account_move_name = fields.Char(string='Entry Number')
    picking_id = fields.Many2one('stock.picking', index=True, ondelete='set null')
    product_id = fields.Many2one('product.product', ondelete='set null')
    action = fields.Selection([
        ('created', 'Entry Created'),
        ('account_change', 'Account Changed'),
        ('amount_change', 'Amount Changed'),
        ('analytic_change', 'Analytic Changed'),
        ('posted', 'Posted'),
        ('reset_draft', 'Reset to Draft'),
        ('cancelled', 'Cancelled'),
        ('deleted', 'Draft Deleted'),
        ('reversed', 'Reversed'),
        ('excluded', 'Marked Not Required'),
        ('restored', 'Restored to Not Accounted'),
    ], required=True)
    field_name = fields.Char(string='Field')
    old_value = fields.Char()
    new_value = fields.Char()
    note = fields.Char()
    user_id = fields.Many2one('res.users', string='User', default=lambda self: self.env.user, readonly=True)
    create_date = fields.Datetime(string='Date', readonly=True)

    @api.model
    def _log(self, action, **vals):
        vals['action'] = action
        move = self.env['account.move'].browse(vals.get('account_move_id'))
        if move and not vals.get('account_move_name'):
            vals['account_move_name'] = move.name
        if not vals.get('company_id'):
            company = move.company_id or self.env['mia.stock.event'].browse(vals.get('event_id')).company_id
            vals['company_id'] = (company or self.env.company).id
        return self.sudo().create(vals)

    def write(self, vals):
        raise UserError(self.env._('Audit log entries cannot be modified.'))

    def unlink(self):
        raise UserError(self.env._('Audit log entries cannot be deleted.'))
