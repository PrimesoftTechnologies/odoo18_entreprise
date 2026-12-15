from odoo import api, fields, models
from odoo.exceptions import UserError

from .stock_event import PENDING_STATES

PICKING_STATES = [
    ('not_applicable', 'Not Applicable'),
    ('not_accounted', 'Not Accounted'),
    ('partial', 'Partially Accounted'),
    ('draft', 'Draft'),
    ('posted', 'Posted'),
    ('reversed', 'Reversed'),
]


def _aggregate_state(events):
    states = set(events.mapped('state')) - {'not_required'}
    if not states:
        return 'not_applicable'
    if states == {'reversed'}:
        return 'reversed'
    pending = states & set(PENDING_STATES)
    if pending:
        return 'partial' if states - pending else 'not_accounted'
    if 'draft' in states:
        return 'draft'
    return 'posted'


class MiaAccountingMixin(models.AbstractModel):
    """Shared accounting fields/buttons for documents holding accounting events."""
    _name = 'mia.accounting.mixin'
    _description = 'Manual Inventory Accounting Document'

    # Fields are declared on the concrete models (they depend on their own mia_event_ids).

    @api.depends('mia_event_ids.state')
    def _compute_mia_accounting_status(self):
        for rec in self:
            rec.mia_accounting_status = _aggregate_state(rec.mia_event_ids)

    @api.depends('mia_event_ids.state', 'mia_event_ids.account_move_ids', 'state')
    def _compute_mia_entries(self):
        for rec in self:
            events = rec.mia_event_ids
            moves = (events.account_move_ids | events.account_move_id).sorted('id')
            rec.mia_account_move_ids = moves
            rec.mia_account_move_count = len(moves)
            rec.mia_can_create_entry = rec.state == 'done' and any(e.state in PENDING_STATES for e in events)
            rec.mia_can_reverse_entry = any(e.state == 'posted' for e in events)

    def action_mia_create_journal_entry(self):
        self.ensure_one()
        if self.state != 'done':
            raise UserError(self.env._('Validate the stock operation before creating its journal entry.'))
        return self.mia_event_ids.action_create_journal_entry()

    def action_mia_view_journal_entries(self):
        self.ensure_one()
        return self.env['account.move']._mia_action_open(self.mia_account_move_ids)

    def action_mia_view_events(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('manual_inventory_accounting.action_mia_stock_event')
        action['domain'] = [('id', 'in', self.mia_event_ids.ids)]
        action['context'] = {'search_default_group_state': 0}
        return action

    def action_mia_reverse_journal_entries(self):
        self.ensure_one()
        moves = self.mia_event_ids.filtered(lambda e: e.state == 'posted').account_move_id
        if not moves:
            raise UserError(self.env._('There is no posted inventory journal entry to reverse.'))
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_view_account_move_reversal')
        action['context'] = {
            'active_model': 'account.move',
            'active_ids': moves.ids,
            'active_id': moves[:1].id,
        }
        return action


class StockPicking(models.Model):
    _name = 'stock.picking'
    _inherit = ['stock.picking', 'mia.accounting.mixin']

    mia_purpose_id = fields.Many2one(
        'mia.consumption.purpose', string='Consumption Purpose', check_company=True,
        help="Purpose of the stock consumption; drives the default expense account of the journal entry.")
    mia_event_ids = fields.One2many('mia.stock.event', 'picking_id', string='Accounting Events')
    mia_accounting_status = fields.Selection(
        PICKING_STATES, string='Inventory Accounting', compute='_compute_mia_accounting_status',
        store=True, index=True, copy=False)
    mia_can_create_entry = fields.Boolean(compute='_compute_mia_entries')
    mia_can_reverse_entry = fields.Boolean(compute='_compute_mia_entries')
    mia_account_move_ids = fields.Many2many(
        'account.move', string='Inventory Journal Entries', compute='_compute_mia_entries')
    mia_account_move_count = fields.Integer(compute='_compute_mia_entries')
    mia_show_purpose = fields.Boolean(compute='_compute_mia_show_purpose')
    mia_require_purpose = fields.Boolean(related='picking_type_id.mia_require_purpose')

    @api.depends('location_dest_id.usage', 'location_id.usage', 'picking_type_id.mia_require_purpose')
    def _compute_mia_show_purpose(self):
        for picking in self:
            picking.mia_show_purpose = picking.picking_type_id.mia_require_purpose or bool(
                picking.picking_type_id.mia_default_purpose_id) or 'inventory' in (
                picking.location_dest_id.usage, picking.location_id.usage) or 'production' in (
                picking.location_dest_id.usage, picking.location_id.usage)

    @api.onchange('picking_type_id')
    def _onchange_mia_picking_type(self):
        if self.picking_type_id.mia_default_purpose_id and not self.mia_purpose_id:
            self.mia_purpose_id = self.picking_type_id.mia_default_purpose_id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('mia_purpose_id') and vals.get('picking_type_id'):
                ptype = self.env['stock.picking.type'].browse(vals['picking_type_id'])
                if ptype.mia_default_purpose_id:
                    vals['mia_purpose_id'] = ptype.mia_default_purpose_id.id
        return super().create(vals_list)

    def write(self, vals):
        res = super().write(vals)
        if 'mia_purpose_id' in vals:
            # keep the purpose of not-yet-accounted events in line with the operation
            events = self.mia_event_ids.filtered(
                lambda e: e.state in PENDING_STATES and e.operation_type in ('consumption', 'consumption_return')
                and not e.stock_move_id.mia_purpose_id)
            events.sudo().write({'purpose_id': vals['mia_purpose_id']})
        return res

    def _action_done(self):
        for picking in self:
            if picking.picking_type_id.mia_require_purpose and not picking.mia_purpose_id:
                consumption = picking.move_ids.filtered(
                    lambda m: m.location_dest_id.usage in ('inventory', 'production') and not m.mia_purpose_id)
                if consumption:
                    raise UserError(self.env._(
                        'Operation %(name)s requires a Consumption Purpose before validation.', name=picking.name))
        return super()._action_done()


class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    mia_require_purpose = fields.Boolean(
        string='Require Consumption Purpose',
        help="Consumption operations of this type cannot be validated without a consumption purpose.")
    mia_default_purpose_id = fields.Many2one(
        'mia.consumption.purpose', string='Default Consumption Purpose', check_company=True)


class StockScrap(models.Model):
    _name = 'stock.scrap'
    _inherit = ['stock.scrap', 'mia.accounting.mixin']

    mia_event_ids = fields.One2many('mia.stock.event', 'scrap_id', string='Accounting Events')
    mia_accounting_status = fields.Selection(
        PICKING_STATES, string='Inventory Accounting', compute='_compute_mia_accounting_status',
        store=True, index=True, copy=False)
    mia_can_create_entry = fields.Boolean(compute='_compute_mia_entries')
    mia_can_reverse_entry = fields.Boolean(compute='_compute_mia_entries')
    mia_account_move_ids = fields.Many2many(
        'account.move', string='Inventory Journal Entries', compute='_compute_mia_entries')
    mia_account_move_count = fields.Integer(compute='_compute_mia_entries')
