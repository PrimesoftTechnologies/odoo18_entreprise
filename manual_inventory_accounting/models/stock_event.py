import logging

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_is_zero

_logger = logging.getLogger(__name__)

OPERATION_TYPES = [
    ('receipt', 'Goods Receipt'),
    ('supplier_return', 'Supplier Return'),
    ('delivery', 'Customer Delivery'),
    ('customer_return', 'Customer Return'),
    ('consumption', 'Consumption'),
    ('consumption_return', 'Consumption Return'),
    ('adjustment_in', 'Inventory Increase'),
    ('adjustment_out', 'Inventory Decrease'),
    ('scrap', 'Scrap'),
    ('scrap_return', 'Scrap Reversal'),
    ('internal', 'Internal Transfer'),
    ('other_in', 'Other Incoming'),
    ('other_out', 'Other Outgoing'),
    ('revaluation', 'Revaluation'),
]

ACCOUNTING_STATES = [
    ('not_accounted', 'Not Accounted'),
    ('draft', 'Draft'),
    ('posted', 'Posted'),
    ('reversed', 'Reversed'),
    ('not_required', 'No Accounting Required'),
]

PENDING_STATES = ('not_accounted', 'reversed')


class MiaStockEvent(models.Model):
    _name = 'mia.stock.event'
    _description = 'Manual Inventory Accounting Event'
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, readonly=True, default='/', copy=False, index='trigram')
    company_id = fields.Many2one('res.company', required=True, readonly=True, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id', store=True)
    date = fields.Datetime(required=True, readonly=True, index=True, help="Date of the stock valuation.")

    # --- stock side -------------------------------------------------------------------------
    svl_id = fields.Many2one('stock.valuation.layer', string='Valuation Layer', readonly=True, index=True, ondelete='restrict')
    stock_move_id = fields.Many2one('stock.move', readonly=True, index=True, ondelete='restrict')
    picking_id = fields.Many2one('stock.picking', string='Stock Operation', readonly=True, index=True)
    scrap_id = fields.Many2one('stock.scrap', readonly=True, index='btree_not_null')
    picking_type_id = fields.Many2one('stock.picking.type', string='Operation Type', readonly=True, index=True)
    warehouse_id = fields.Many2one('stock.warehouse', readonly=True, index=True)
    location_id = fields.Many2one('stock.location', string='From', readonly=True)
    location_dest_id = fields.Many2one('stock.location', string='To', readonly=True)
    partner_id = fields.Many2one('res.partner', readonly=True)
    product_id = fields.Many2one('product.product', required=True, readonly=True, index=True)
    categ_id = fields.Many2one('product.category', string='Product Category', readonly=True, index=True)
    product_uom_id = fields.Many2one('uom.uom', string='Unit', readonly=True)
    cost_method = fields.Selection([
        ('standard', 'Standard Price'), ('fifo', 'FIFO'), ('average', 'AVCO')], readonly=True)
    operation_type = fields.Selection(OPERATION_TYPES, string='Operation', required=True, readonly=True, index=True)
    direction = fields.Selection([('in', 'Increase'), ('out', 'Decrease'), ('none', 'Neutral')], readonly=True)
    quantity = fields.Float(digits='Product Unit of Measure', readonly=True, help="Absolute quantity moved.")
    value = fields.Monetary(string='Valuation', readonly=True, help="Absolute value of the valuation layer.")
    signed_value = fields.Monetary(readonly=True, help="Effect on inventory value (+ increase / − decrease).")
    unit_cost = fields.Float(digits='Product Price', readonly=True)
    purpose_id = fields.Many2one('mia.consumption.purpose', string='Consumption Purpose', index=True)
    origin_event_id = fields.Many2one(
        'mia.stock.event', string='Original Event', readonly=True,
        help="For returns: the event of the returned stock move.")
    description = fields.Char(readonly=True)

    qty_received = fields.Float(compute='_compute_quantities', store=True, digits='Product Unit of Measure')
    qty_consumed = fields.Float(compute='_compute_quantities', store=True, digits='Product Unit of Measure')
    qty_scrapped = fields.Float(compute='_compute_quantities', store=True, digits='Product Unit of Measure')
    qty_delivered = fields.Float(compute='_compute_quantities', store=True, digits='Product Unit of Measure')
    qty_adjusted = fields.Float(compute='_compute_quantities', store=True, digits='Product Unit of Measure',
                                help="Signed inventory adjustment quantity.")

    # --- accounting side --------------------------------------------------------------------
    account_move_id = fields.Many2one(
        'account.move', string='Journal Entry', readonly=True, index=True, ondelete='set null', copy=False)
    account_move_ids = fields.Many2many(
        'account.move', 'mia_event_account_move_rel', 'event_id', 'move_id',
        string='Entry History', readonly=True, copy=False,
        help="All journal entries (including reversals) ever linked to this event.")
    account_move_line_ids = fields.One2many('account.move.line', 'mia_event_id', string='Journal Items', readonly=True)
    journal_id = fields.Many2one(related='account_move_id.journal_id', store=True, string='Journal')
    accounting_date = fields.Date(related='account_move_id.date', store=True, string='Accounting Date')
    state = fields.Selection(
        ACCOUNTING_STATES, string='Accounting Status', compute='_compute_state', store=True,
        index=True, readonly=True)
    excluded = fields.Boolean(readonly=True, copy=False)
    exclusion_reason = fields.Char(readonly=True, copy=False)
    debit_account_id = fields.Many2one(
        'account.account', compute='_compute_accounting', store=True, string='Debit Account')
    credit_account_id = fields.Many2one(
        'account.account', compute='_compute_accounting', store=True, string='Credit Account')
    expense_account_id = fields.Many2one(
        'account.account', compute='_compute_accounting', store=True, string='Expense Account',
        help="The profit & loss account of the entry (expense, COGS, loss or gain), if any.")
    accounted_amount = fields.Monetary(compute='_compute_accounting', store=True)
    amount_difference = fields.Monetary(
        compute='_compute_accounting', store=True,
        help="Valuation minus accounted amount (only for accounted events).")
    accounted_by = fields.Many2one(related='account_move_id.create_uid', string='Generated By')
    accounted_on = fields.Datetime(related='account_move_id.create_date', string='Generated On')
    audit_log_ids = fields.One2many('mia.audit.log', 'event_id', string='Audit Log')

    _sql_constraints = [
        ('svl_uniq', 'unique(svl_id)', 'A valuation layer can only have one accounting event.'),
    ]

    # ------------------------------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------------------------------
    @api.depends('operation_type', 'quantity', 'direction')
    def _compute_quantities(self):
        for ev in self:
            op = ev.operation_type
            ev.qty_received = ev.quantity if op == 'receipt' else (-ev.quantity if op == 'supplier_return' else 0.0)
            ev.qty_consumed = ev.quantity if op == 'consumption' else (-ev.quantity if op == 'consumption_return' else 0.0)
            ev.qty_scrapped = ev.quantity if op == 'scrap' else (-ev.quantity if op == 'scrap_return' else 0.0)
            ev.qty_delivered = ev.quantity if op == 'delivery' else (-ev.quantity if op == 'customer_return' else 0.0)
            ev.qty_adjusted = ev.quantity if op == 'adjustment_in' else (-ev.quantity if op == 'adjustment_out' else 0.0)

    @api.depends('account_move_id.state', 'account_move_id.reversal_move_ids.state', 'excluded')
    def _compute_state(self):
        for ev in self:
            move = ev.account_move_id
            if ev.excluded:
                ev.state = 'not_required'
            elif not move or move.state == 'cancel':
                ev.state = 'not_accounted'
            elif move.reversal_move_ids.filtered(lambda m: m.state == 'posted'):
                ev.state = 'reversed'
            elif move.state == 'draft':
                ev.state = 'draft'
            else:
                ev.state = 'posted'

    @api.depends('account_move_id', 'account_move_line_ids.account_id', 'account_move_line_ids.debit',
                 'account_move_line_ids.credit', 'value')
    def _compute_accounting(self):
        for ev in self:
            lines = ev.account_move_line_ids.filtered(lambda l: l.move_id == ev.account_move_id)
            debit_lines = lines.filtered(lambda l: l.debit > 0)
            credit_lines = lines.filtered(lambda l: l.credit > 0)
            ev.debit_account_id = debit_lines[:1].account_id
            ev.credit_account_id = credit_lines[:1].account_id
            ev.expense_account_id = lines.account_id.filtered(
                lambda a: a.internal_group in ('expense', 'income'))[:1]
            ev.accounted_amount = sum(debit_lines.mapped('debit'))
            ev.amount_difference = (ev.value - ev.accounted_amount) if ev.account_move_id else 0.0

    @api.depends('name', 'product_id', 'operation_type')
    def _compute_display_name(self):
        labels = dict(OPERATION_TYPES)
        for ev in self:
            ev.display_name = f"{ev.name} - {labels.get(ev.operation_type, '')} - {ev.product_id.display_name or ''}"

    # ------------------------------------------------------------------------------------------
    # Creation from valuation layers / stock moves
    # ------------------------------------------------------------------------------------------
    @api.model
    def _classify(self, move, sign, svl=None):
        """Return the operation type of a valuation effect of `sign` (+1 in / -1 out) of `move`."""
        if not move or (svl and float_is_zero(svl.quantity, precision_rounding=svl.uom_id.rounding or 0.01)):
            return 'revaluation'
        src, dst = move.location_id, move.location_dest_id
        if move.scrap_id or dst.scrap_location or src.scrap_location:
            return 'scrap' if sign < 0 else 'scrap_return'
        if move.is_inventory:
            return 'adjustment_in' if sign > 0 else 'adjustment_out'
        if sign > 0:
            if src.usage == 'supplier':
                return 'receipt'
            if src.usage == 'customer':
                return 'customer_return'
            if src.usage in ('inventory', 'production') and move.origin_returned_move_id:
                return 'consumption_return'
            return 'other_in'
        if dst.usage == 'supplier':
            return 'supplier_return'
        if dst.usage == 'customer':
            return 'delivery'
        if dst.usage in ('inventory', 'production'):
            return 'consumption'
        return 'other_out'

    @api.model
    def _prepare_from_move(self, move, company):
        picking = move.picking_id
        warehouse = move.warehouse_id or move.picking_type_id.warehouse_id \
            or move.location_dest_id.warehouse_id or move.location_id.warehouse_id
        purpose = move.mia_purpose_id or picking.mia_purpose_id or move.picking_type_id.mia_default_purpose_id
        origin_event = self.browse()
        if move.origin_returned_move_id:
            origin_event = self.sudo().search([
                ('stock_move_id', '=', move.origin_returned_move_id.id),
                ('operation_type', '!=', 'revaluation'),
            ], order='id desc', limit=1)
            purpose = purpose or origin_event.purpose_id
        return {
            'stock_move_id': move.id,
            'picking_id': picking.id,
            'scrap_id': move.scrap_id.id,
            'picking_type_id': move.picking_type_id.id or picking.picking_type_id.id,
            'warehouse_id': warehouse.id,
            'location_id': move.location_id.id,
            'location_dest_id': move.location_dest_id.id,
            'partner_id': (picking.partner_id or move.partner_id).id,
            'purpose_id': purpose.id,
            'origin_event_id': origin_event.id,
        }

    @api.model
    def _create_from_layers(self, layers):
        vals_list = []
        for svl in layers:
            company = svl.company_id
            product = svl.product_id
            categ = product.categ_id.with_company(company)
            if not product.is_storable or not categ._mia_is_eligible(company):
                continue
            sign = 1 if (svl.value > 0 or (svl.value == 0 and svl.quantity >= 0)) else -1
            move = svl.stock_move_id
            op = self._classify(move, sign, svl)
            value = abs(svl.value)
            qty = abs(svl.quantity)
            vals = {
                'company_id': company.id,
                'date': svl.create_date or fields.Datetime.now(),
                'svl_id': svl.id,
                'product_id': product.id,
                'categ_id': categ.id,
                'product_uom_id': product.uom_id.id,
                'cost_method': categ.property_cost_method,
                'operation_type': op,
                'direction': 'in' if sign > 0 else 'out',
                'quantity': qty,
                'value': value,
                'signed_value': svl.value,
                'unit_cost': (value / qty) if qty else abs(svl.unit_cost),
                'description': svl.description,
            }
            if move:
                vals.update(self._prepare_from_move(move, company))
            if company.currency_id.is_zero(value):
                vals.update(excluded=True, exclusion_reason=self.env._('Zero valuation'))
            vals_list.append(vals)
        return self._create_events(vals_list)

    @api.model
    def _create_events(self, vals_list):
        if not vals_list:
            return self.browse()
        seq = self.env['ir.sequence'].sudo()
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = seq.with_company(vals['company_id']).next_by_code('mia.stock.event') or '/'
        return self.sudo().create(vals_list)

    @api.model
    def _create_internal_events(self, moves):
        """Exceptional internal transfers between locations with different inventory accounts."""
        vals_list = []
        for move in moves:
            company = move.company_id
            product = move.product_id.with_company(company)
            categ = product.categ_id.with_company(company)
            if move.state != 'done' or not product.is_storable or not categ._mia_is_eligible(company):
                continue
            for src, dst, qty in move._mia_internal_legs():
                src_acc = src._mia_inventory_account(product)
                dst_acc = dst._mia_inventory_account(product)
                if src_acc == dst_acc:
                    continue
                unit_cost = product.standard_price
                value = company.currency_id.round(qty * unit_cost)
                vals = {
                    'company_id': company.id,
                    'date': move.date or fields.Datetime.now(),
                    'product_id': product.id,
                    'categ_id': categ.id,
                    'product_uom_id': product.uom_id.id,
                    'cost_method': categ.property_cost_method,
                    'operation_type': 'internal',
                    'direction': 'none',
                    'quantity': qty,
                    'value': abs(value),
                    'signed_value': 0.0,
                    'unit_cost': unit_cost,
                    'description': move.reference or move.name,
                }
                vals.update(self._prepare_from_move(move, company))
                vals.update(location_id=src.id, location_dest_id=dst.id)
                if company.currency_id.is_zero(value):
                    vals.update(excluded=True, exclusion_reason=self.env._('Zero valuation'))
                vals_list.append(vals)
        return self._create_events(vals_list)

    # ------------------------------------------------------------------------------------------
    # Default accounts
    # ------------------------------------------------------------------------------------------
    def _get_valuation_account(self, location=None):
        self.ensure_one()
        product = self.product_id.with_company(self.company_id)
        location = location or (self.location_dest_id if self.direction == 'in' else self.location_id)
        if location and location._should_be_valued():
            return location._mia_inventory_account(product)
        return product.categ_id.property_stock_valuation_account_id

    def _get_purpose_account(self, purpose=None):
        self.ensure_one()
        purpose = purpose if purpose is not None else self.purpose_id
        if not purpose:
            return self.env['account.account']
        return purpose._get_account(self.product_id.categ_id, self.company_id)

    def _get_consumption_account(self, purpose=None, location=None):
        self.ensure_one()
        company = self.company_id
        categ = self.product_id.categ_id.with_company(company)
        accounts = self.product_id.product_tmpl_id.with_company(company)._get_product_accounts()
        location = location or self.location_dest_id
        return (self._get_purpose_account(purpose)
                or categ.mia_consumption_account_id
                or location.valuation_in_account_id
                or location.valuation_out_account_id
                or accounts['expense'])

    def _get_original_accounts(self):
        """Swapped accounts of the original entry for returns: (debit, credit) or (False, False)."""
        self.ensure_one()
        orig = self.origin_event_id
        if orig and orig.state == 'posted' and orig.debit_account_id and orig.credit_account_id:
            return orig.credit_account_id, orig.debit_account_id
        return False, False

    def _get_default_accounts(self, purpose=None):
        """Return (debit_account, credit_account) proposed for this event.

        :param purpose: consumption purpose to use instead of the event's purpose
        """
        self.ensure_one()
        Account = self.env['account.account']
        company = self.company_id
        product = self.product_id.with_company(company)
        categ = product.categ_id.with_company(company)
        accounts = product.product_tmpl_id.with_company(company)._get_product_accounts()
        src, dst = self.location_id, self.location_dest_id
        stock_in = accounts['stock_input'] or Account
        stock_out = accounts['stock_output'] or Account
        cogs = accounts['expense'] or Account
        op = self.operation_type
        valuation = self._get_valuation_account()

        if op in ('supplier_return', 'customer_return', 'consumption_return', 'scrap_return'):
            debit, credit = self._get_original_accounts()
            if debit and credit:
                return debit, credit

        if op == 'receipt':
            return valuation, (src.valuation_out_account_id or stock_in)
        if op == 'supplier_return':
            return (dst.valuation_in_account_id or stock_in), valuation
        if op == 'delivery':
            return cogs, valuation
        if op == 'customer_return':
            return valuation, cogs
        if op == 'consumption':
            return self._get_consumption_account(purpose, dst), valuation
        if op == 'consumption_return':
            return valuation, self._get_consumption_account(purpose, src)
        if op == 'adjustment_out':
            return (categ.mia_loss_account_id or dst.valuation_in_account_id or cogs), valuation
        if op == 'adjustment_in':
            return valuation, (categ.mia_gain_account_id or src.valuation_out_account_id or Account)
        if op == 'scrap':
            return (categ.mia_scrap_account_id or dst.valuation_in_account_id
                    or categ.mia_loss_account_id or cogs), valuation
        if op == 'scrap_return':
            return valuation, (categ.mia_scrap_account_id or src.valuation_out_account_id
                               or categ.mia_loss_account_id or cogs)
        if op == 'other_out':
            return (dst.valuation_in_account_id or stock_out), valuation
        if op == 'other_in':
            return valuation, (src.valuation_out_account_id or stock_in)
        if op == 'internal':
            return (dst._mia_inventory_account(product)), (src._mia_inventory_account(product))
        if op == 'revaluation':
            if self.stock_move_id:
                return (valuation, stock_in) if self.direction == 'in' else (stock_in, valuation)
            if self.direction == 'in':
                return valuation, (categ.mia_gain_account_id or stock_in)
            return (categ.mia_loss_account_id or stock_in), valuation
        return Account, Account

    # ------------------------------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------------------------------
    def action_create_journal_entry(self):
        events = self.filtered(lambda e: e.state in PENDING_STATES)
        if not events:
            raise UserError(self.env._('None of the selected events is waiting for accounting.'))
        if len(events.company_id) > 1:
            raise UserError(self.env._('Please select events of a single company.'))
        return self.env['mia.accounting.wizard']._action_open(events)

    def action_mark_not_required(self):
        if not self.env.user.has_group('manual_inventory_accounting.group_mia_manager'):
            raise UserError(self.env._('Only Inventory Accounting Managers can exclude events.'))
        todo = self.filtered(lambda e: e.state in PENDING_STATES)
        reason = self.env.context.get('mia_exclusion_reason') or self.env._('Excluded manually')
        todo.sudo().write({'excluded': True, 'exclusion_reason': reason})
        for ev in todo:
            self.env['mia.audit.log']._log('excluded', event_id=ev.id, picking_id=ev.picking_id.id,
                                           product_id=ev.product_id.id, note=reason)
        return True

    def action_restore(self):
        if not self.env.user.has_group('manual_inventory_accounting.group_mia_manager'):
            raise UserError(self.env._('Only Inventory Accounting Managers can restore events.'))
        todo = self.filtered('excluded')
        todo.sudo().write({'excluded': False, 'exclusion_reason': False})
        for ev in todo:
            self.env['mia.audit.log']._log('restored', event_id=ev.id, picking_id=ev.picking_id.id,
                                           product_id=ev.product_id.id)
        return True

    def action_open_journal_entries(self):
        moves = self.account_move_ids | self.account_move_id
        return self.env['account.move']._mia_action_open(moves)

    def action_open_valuation_layers(self):
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Valuation Layers'),
            'res_model': 'stock.valuation.layer',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.svl_id.ids)],
        }
