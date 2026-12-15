from collections import defaultdict

from odoo import Command, api, fields, models

from .stock_event import PENDING_STATES

SECTIONS = [
    ('unaccounted', '1. Validated stock movements without journal entry'),
    ('orphan', '2. Journal entries without valid stock reference'),
    ('duplicate', '3. Duplicate accounting entries'),
    ('draft', '4. Draft entries awaiting posting'),
    ('interim', '5. Stock interim balances awaiting clearance'),
    ('amount_diff', '6a. Entry amount differs from stock valuation'),
    ('valuation_gl', '6b. Stock valuation vs general ledger'),
]
SEVERITIES = [
    ('outstanding', 'Genuine Outstanding'),
    ('error', 'Accounting Error'),
    ('review', 'To Review'),
    ('ok', 'Reconciled'),
]


class MiaReconciliation(models.TransientModel):
    _name = 'mia.reconciliation'
    _description = 'Manual Inventory Accounting Reconciliation'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')
    date_from = fields.Date(required=True, default=lambda self: fields.Date.context_today(self).replace(month=1, day=1))
    date_to = fields.Date(required=True, default=fields.Date.context_today)
    line_ids = fields.One2many('mia.reconciliation.line', 'reconciliation_id', readonly=True)
    computed = fields.Boolean(readonly=True)
    error_count = fields.Integer(compute='_compute_counts')
    outstanding_count = fields.Integer(compute='_compute_counts')
    review_count = fields.Integer(compute='_compute_counts')

    @api.depends('date_from', 'date_to', 'company_id')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = self.env._('Reconciliation %(f)s – %(t)s', f=rec.date_from, t=rec.date_to)

    @api.depends('line_ids.severity')
    def _compute_counts(self):
        for rec in self:
            rec.error_count = len(rec.line_ids.filtered(lambda l: l.severity == 'error'))
            rec.outstanding_count = len(rec.line_ids.filtered(lambda l: l.severity == 'outstanding'))
            rec.review_count = len(rec.line_ids.filtered(lambda l: l.severity == 'review'))

    # ------------------------------------------------------------------------------------------
    def _dt_range(self):
        start = fields.Datetime.to_datetime(self.date_from)
        stop = fields.Datetime.add(fields.Datetime.to_datetime(self.date_to), days=1)
        return start, stop

    def _event_domain(self):
        start, stop = self._dt_range()
        return [('company_id', '=', self.company_id.id), ('date', '>=', start), ('date', '<', stop)]

    def _account_sets(self):
        """Valuation accounts and interim accounts used by manual-accounting categories."""
        company = self.company_id
        categs = self.env['product.category'].with_company(company).search([])
        manual = categs.filtered(lambda c: c._mia_is_eligible(company))
        valuation = manual.property_stock_valuation_account_id
        valuation |= self.env['stock.location'].search([
            ('company_id', '=', company.id), ('mia_valuation_account_id', '!=', False)]).mia_valuation_account_id
        interim = manual.property_stock_account_input_categ_id | manual.property_stock_account_output_categ_id
        interim -= valuation
        return categs, manual, valuation, interim

    def action_compute(self):
        self.ensure_one()
        Event = self.env['mia.stock.event'].sudo()
        vals = []
        vals += self._check_unaccounted(Event)
        vals += self._check_orphans()
        vals += self._check_duplicates(Event)
        vals += self._check_drafts(Event)
        vals += self._check_interim()
        vals += self._check_amount_differences(Event)
        vals += self._check_valuation_vs_gl(Event)
        self.line_ids = [Command.clear()] + [Command.create(v) for v in vals]
        self.computed = True
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_print(self):
        self.ensure_one()
        if not self.computed:
            self.action_compute()
        return self.env.ref('manual_inventory_accounting.action_report_mia_reconciliation').report_action(self)

    # ------------------------------------------------------------------------------------------
    def _event_line(self, ev, section, severity, description, amount=None, expected=None):
        amount = ev.value if amount is None else amount
        return {
            'section': section, 'severity': severity, 'name': description,
            'event_id': ev.id, 'picking_id': ev.picking_id.id, 'product_id': ev.product_id.id,
            'account_move_id': ev.account_move_id.id, 'date': ev.date.date(),
            'amount': amount, 'expected_amount': expected if expected is not None else amount,
            'difference': (expected - amount) if expected is not None else 0.0,
        }

    def _check_unaccounted(self, Event):
        events = Event.search(self._event_domain() + [('state', 'in', PENDING_STATES)])
        res = []
        for ev in events:
            label = dict(ev._fields['operation_type'].selection)[ev.operation_type]
            if ev.state == 'reversed':
                desc = self.env._('%(op)s: entry %(move)s was reversed and no replacement entry exists',
                                  op=label, move=ev.account_move_id.name)
            else:
                desc = self.env._('%s validated but not yet accounted', label)
            res.append(self._event_line(ev, 'unaccounted', 'outstanding', desc))
        return res

    def _check_orphans(self):
        start, stop = self.date_from, self.date_to
        res = []
        moves = self.env['account.move'].search([
            ('company_id', '=', self.company_id.id), ('mia_is_inventory_entry', '=', True),
            ('state', '!=', 'cancel'), ('date', '>=', start), ('date', '<=', stop)])
        for move in moves:
            bad = move.line_ids.filtered(lambda l: not l.mia_event_id)
            if bad:
                res.append({
                    'section': 'orphan', 'severity': 'error', 'account_move_id': move.id, 'date': move.date,
                    'amount': sum(bad.mapped('debit')),
                    'name': self.env._('%(n)s journal item(s) of an inventory entry have no stock movement reference',
                                       n=len(bad)),
                })
            events = move.line_ids.mia_event_id.sudo()
            invalid = events.filtered(lambda e: e.stock_move_id and e.stock_move_id.state != 'done')
            for ev in invalid:
                res.append(self._event_line(ev, 'orphan', 'error',
                                            self.env._('Referenced stock move %s is not done', ev.stock_move_id.reference)))
        # manual entries posted directly on inventory valuation accounts, outside of the module
        _categs, _manual, valuation, _interim = self._account_sets()
        if valuation:
            other = self.env['account.move.line'].search([
                ('company_id', '=', self.company_id.id), ('account_id', 'in', valuation.ids),
                ('parent_state', '=', 'posted'), ('date', '>=', start), ('date', '<=', stop),
                ('mia_event_id', '=', False), ('move_id.mia_is_inventory_entry', '=', False),
                ('move_id.stock_move_id', '=', False), ('move_id.stock_valuation_layer_ids', '=', False),
            ])
            for move, lines in other.grouped('move_id').items():
                res.append({
                    'section': 'orphan', 'severity': 'review', 'account_move_id': move.id, 'date': move.date,
                    'account_id': lines[:1].account_id.id, 'amount': sum(lines.mapped('balance')),
                    'name': self.env._('Entry on an inventory valuation account without stock reference '
                                       '(opening balance or manual adjustment?)'),
                })
        return res

    def _check_duplicates(self, Event):
        res = []
        lines = self.env['account.move.line'].sudo().search([
            ('company_id', '=', self.company_id.id), ('mia_event_id', '!=', False), ('parent_state', '=', 'posted')])
        moves_by_event = defaultdict(lambda: self.env['account.move'])
        for line in lines:
            moves_by_event[line.mia_event_id] |= line.move_id
        for ev, moves in moves_by_event.items():
            reversals = moves.filtered(lambda m: m.reversed_entry_id in moves)
            effective = moves - reversals - reversals.reversed_entry_id
            if len(effective) > 1:
                res.append(self._event_line(ev, 'duplicate', 'error', self.env._(
                    'Valuation accounted %(n)s times: %(moves)s', n=len(effective),
                    moves=', '.join(effective.mapped('name'))), amount=sum(
                    lines.filtered(lambda l: l.mia_event_id == ev and l.move_id in effective).mapped('debit'))))
        return res

    def _check_drafts(self, Event):
        events = Event.search(self._event_domain() + [('state', '=', 'draft')])
        return [self._event_line(ev, 'draft', 'outstanding',
                                 self.env._('Draft entry %s awaiting posting', ev.account_move_id.name or ''))
                for ev in events]

    def _check_interim(self):
        _categs, _manual, _valuation, interim = self._account_sets()
        if not interim:
            return []
        groups = self.env['account.move.line']._read_group(
            [('company_id', '=', self.company_id.id), ('account_id', 'in', interim.ids),
             ('parent_state', '=', 'posted'), ('date', '<=', self.date_to)],
            ['account_id'], ['balance:sum'])
        res = []
        currency = self.company_id.currency_id
        for account, balance in groups:
            if currency.is_zero(balance):
                continue
            res.append({
                'section': 'interim', 'severity': 'outstanding', 'account_id': account.id, 'amount': balance,
                'date': self.date_to,
                'name': self.env._('Balance awaiting clearance (goods received not billed / delivered not invoiced)')
                if balance < 0 else self.env._('Balance awaiting clearance (billed before receipt / invoiced before delivery)'),
            })
        return res

    def _check_amount_differences(self, Event):
        events = Event.search(self._event_domain() + [('state', 'in', ('draft', 'posted'))])
        currency = self.company_id.currency_id
        res = []
        for ev in events:
            if currency.compare_amounts(ev.value, ev.accounted_amount):
                res.append(self._event_line(
                    ev, 'amount_diff', 'error',
                    self.env._('Entry amount %(a)s differs from the stock valuation %(v)s',
                               a=ev.accounted_amount, v=ev.value),
                    amount=ev.accounted_amount, expected=ev.value))
        return res

    def _check_valuation_vs_gl(self, Event):
        company = self.company_id
        currency = company.currency_id
        categs, manual, valuation, _interim = self._account_sets()
        if not valuation:
            return []
        stop = fields.Datetime.add(fields.Datetime.to_datetime(self.date_to), days=1)
        res = []
        for account in valuation:
            categ_ids = categs.filtered(lambda c: c.property_stock_valuation_account_id == account).ids
            svl_total = 0.0
            if categ_ids:
                svl_total = self.env['stock.valuation.layer'].sudo()._read_group(
                    [('company_id', '=', company.id), ('categ_id', 'in', categ_ids), ('create_date', '<', stop)],
                    [], ['value:sum'])[0][0] or 0.0
            gl = self.env['account.move.line']._read_group(
                [('company_id', '=', company.id), ('account_id', '=', account.id),
                 ('parent_state', '=', 'posted'), ('date', '<=', self.date_to)],
                [], ['balance:sum'])[0][0] or 0.0
            pending_events = Event.search([
                ('company_id', '=', company.id), ('date', '<', stop), ('categ_id', 'in', manual.ids),
                ('state', 'in', PENDING_STATES + ('draft',)), ('operation_type', '!=', 'internal')])
            pending_events = pending_events.filtered(lambda e: e._get_valuation_account() == account)
            pending = sum(pending_events.mapped('signed_value'))
            location_accounted = self._location_account_effect(account, stop)
            expected = svl_total + location_accounted
            diff = currency.round(expected - gl)
            unexplained = currency.round(diff - pending)
            base = {'section': 'valuation_gl', 'account_id': account.id, 'date': self.date_to,
                    'expected_amount': expected, 'amount': gl}
            if not currency.is_zero(pending):
                res.append(dict(base, severity='outstanding', difference=pending, name=self.env._(
                    'Difference explained by %(n)s not yet posted stock movements', n=len(pending_events))))
            if not currency.is_zero(unexplained):
                res.append(dict(base, severity='error', difference=unexplained, name=self.env._(
                    'Unexplained difference between stock valuation and the ledger (manual postings, edited '
                    'amounts or history not registered in the module)')))
            if currency.is_zero(diff):
                res.append(dict(base, severity='ok', difference=0.0, name=self.env._('Valuation agrees with the ledger')))
        return res

    def _location_account_effect(self, account, stop):
        """Value moved in/out of `account` by location overrides (it is not visible in SVL per category)."""
        events = self.env['mia.stock.event'].sudo().search([
            ('company_id', '=', self.company_id.id), ('date', '<', stop)])
        effect = 0.0
        for ev in events:
            categ_account = ev.categ_id.with_company(self.company_id).property_stock_valuation_account_id
            if ev.operation_type == 'internal':
                product = ev.product_id
                src = ev.location_id._mia_inventory_account(product)
                dst = ev.location_dest_id._mia_inventory_account(product)
                effect += (ev.value if dst == account else 0.0) - (ev.value if src == account else 0.0)
                continue
            actual = ev._get_valuation_account()
            if actual != categ_account:
                if actual == account:
                    effect += ev.signed_value
                elif categ_account == account:
                    effect -= ev.signed_value
        return effect


class MiaReconciliationLine(models.TransientModel):
    _name = 'mia.reconciliation.line'
    _description = 'Manual Inventory Accounting Reconciliation Line'
    _order = 'sequence, severity, date, id'

    reconciliation_id = fields.Many2one('mia.reconciliation', required=True, ondelete='cascade')
    currency_id = fields.Many2one(related='reconciliation_id.currency_id')
    section = fields.Selection(SECTIONS, required=True)
    sequence = fields.Integer(compute='_compute_sequence', store=True)
    severity = fields.Selection(SEVERITIES, required=True)
    name = fields.Char(string='Description')
    date = fields.Date()
    event_id = fields.Many2one('mia.stock.event', string='Event')
    picking_id = fields.Many2one('stock.picking', string='Stock Operation')
    product_id = fields.Many2one('product.product')
    account_move_id = fields.Many2one('account.move', string='Journal Entry')
    account_id = fields.Many2one('account.account', string='Account')
    amount = fields.Monetary()
    expected_amount = fields.Monetary(string='Expected')
    difference = fields.Monetary()

    @api.depends('section')
    def _compute_sequence(self):
        order = [key for key, _label in SECTIONS]
        for line in self:
            line.sequence = order.index(line.section) if line.section in order else 99

    def action_open_record(self):
        self.ensure_one()
        record = self.event_id or self.account_move_id or self.picking_id
        if not record:
            return False
        return {'type': 'ir.actions.act_window', 'res_model': record._name, 'res_id': record.id,
                'view_mode': 'form', 'target': 'current'}
