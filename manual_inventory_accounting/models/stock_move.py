from collections import defaultdict

from odoo import api, fields, models

from .stock_event import ACCOUNTING_STATES, PENDING_STATES


class StockMove(models.Model):
    _inherit = 'stock.move'

    mia_purpose_id = fields.Many2one(
        'mia.consumption.purpose', string='Consumption Purpose', check_company=True,
        help="Overrides the operation's consumption purpose for this line.")
    mia_event_ids = fields.One2many('mia.stock.event', 'stock_move_id', string='Accounting Events')
    mia_state = fields.Selection(
        ACCOUNTING_STATES + [('not_applicable', 'Not Applicable')],
        string='Inventory Accounting', compute='_compute_mia_state')

    @api.depends('mia_event_ids.state')
    def _compute_mia_state(self):
        for move in self:
            states = set(move.mia_event_ids.mapped('state')) - {'not_required'}
            if not states:
                move.mia_state = 'not_applicable'
            elif states & set(PENDING_STATES):
                move.mia_state = 'reversed' if states == {'reversed'} else 'not_accounted'
            elif 'draft' in states:
                move.mia_state = 'draft'
            else:
                move.mia_state = 'posted'

    def _mia_internal_legs(self):
        """(source, destination, quantity in product UoM) of the internal-to-internal part of the move."""
        self.ensure_one()
        legs = defaultdict(float)
        for line in self.move_line_ids:
            src, dst = line.location_id, line.location_dest_id
            if src == dst or not (src._should_be_valued() and dst._should_be_valued()):
                continue
            if line._should_exclude_for_valuation():
                continue
            legs[(src, dst)] += line.quantity_product_uom
        return [(src, dst, qty) for (src, dst), qty in legs.items() if qty]

    def _action_done(self, cancel_backorder=False):
        res = super()._action_done(cancel_backorder=cancel_backorder)
        done = (self | res).filtered(lambda m: m.state == 'done' and not m.mia_event_ids)
        internal = done.filtered(lambda m: m._mia_internal_legs())
        if internal:
            self.env['mia.stock.event']._create_internal_events(internal.sudo())
        return res

    def action_mia_create_journal_entry(self):
        return self.mia_event_ids.action_create_journal_entry()
