from odoo import fields, models
from odoo.exceptions import UserError


class MiaBackfillWizard(models.TransientModel):
    _name = 'mia.backfill.wizard'
    _description = 'Register historical stock valuation for manual accounting'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    date_from = fields.Date(required=True)
    date_to = fields.Date(required=True, default=fields.Date.context_today)
    mark_not_required = fields.Boolean(
        string='Mark as already accounted outside the module',
        help="Use for history that was already journalised manually: the events are registered "
             "for traceability but flagged 'No Accounting Required'.")
    reason = fields.Char(default=lambda self: self.env._('Historical movement registered at installation'))

    def action_register(self):
        self.ensure_one()
        if not self.env.user.has_group('manual_inventory_accounting.group_mia_manager'):
            raise UserError(self.env._('Only Inventory Accounting Managers can register historical movements.'))
        layers = self.env['stock.valuation.layer'].sudo().search([
            ('company_id', '=', self.company_id.id),
            ('create_date', '>=', fields.Datetime.to_datetime(self.date_from)),
            ('create_date', '<', fields.Datetime.add(fields.Datetime.to_datetime(self.date_to), days=1)),
            ('mia_event_ids', '=', False),
        ], order='id')
        events = self.env['mia.stock.event']._create_from_layers(layers)
        if self.mark_not_required and events:
            events.sudo().write({'excluded': True, 'exclusion_reason': self.reason})
        action = self.env['ir.actions.act_window']._for_xml_id('manual_inventory_accounting.action_mia_stock_event')
        action['domain'] = [('id', 'in', events.ids)]
        action['context'] = {}
        return action
