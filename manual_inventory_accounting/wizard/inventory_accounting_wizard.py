from odoo import Command, api, fields, models
from odoo.exceptions import UserError

from ..models.stock_event import ACCOUNTING_STATES, OPERATION_TYPES, PENDING_STATES

CONSUMPTION_OPS = ('consumption', 'consumption_return')
MIA_LOCK_NAMESPACE = 0x4D4941  # "MIA": advisory lock class id


class MiaAccountingWizard(models.TransientModel):
    _name = 'mia.accounting.wizard'
    _description = 'Create Inventory Journal Entry'
    _check_company_auto = True

    state = fields.Selection([('draft', 'Draft'), ('done', 'Done')], default='draft', readonly=True)
    company_id = fields.Many2one('res.company', required=True, readonly=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    picking_ids = fields.Many2many('stock.picking', string='Stock Operations', readonly=True)
    scrap_ids = fields.Many2many('stock.scrap', string='Scraps', readonly=True)
    date = fields.Date(string='Accounting Date', required=True)
    journal_id = fields.Many2one(
        'account.journal', required=True, check_company=True,
        domain="[('active', '=', True), ('type', '=', 'general')]")
    ref = fields.Char(string='Reference')
    partner_id = fields.Many2one('res.partner', string='Partner', check_company=True)
    purpose_id = fields.Many2one(
        'mia.consumption.purpose', string='Consumption Purpose', check_company=True,
        help="Applied to every consumption line. Only accounts still equal to their default are re-proposed.")
    has_consumption = fields.Boolean(compute='_compute_info')
    require_purpose = fields.Boolean(compute='_compute_info')
    can_edit_amount = fields.Boolean(compute='_compute_info')
    line_ids = fields.One2many('mia.accounting.wizard.line', 'wizard_id', string='Journal Lines')
    excluded_line_ids = fields.One2many('mia.accounting.wizard.excluded', 'wizard_id', string='Excluded Items', readonly=True)
    total_debit = fields.Monetary(compute='_compute_totals')
    total_credit = fields.Monetary(compute='_compute_totals')
    missing_account_count = fields.Integer(compute='_compute_totals')
    warning_message = fields.Text(compute='_compute_totals')

    @api.depends('line_ids.operation_type')
    def _compute_info(self):
        is_manager = self.env.user.has_group('manual_inventory_accounting.group_mia_manager')
        for wiz in self:
            consumption = wiz.line_ids.filtered(lambda l: l.operation_type in CONSUMPTION_OPS)
            wiz.has_consumption = bool(consumption)
            wiz.require_purpose = bool(consumption.event_id.picking_type_id.filtered('mia_require_purpose'))
            wiz.can_edit_amount = is_manager

    @api.depends('line_ids.amount', 'line_ids.debit_account_id', 'line_ids.credit_account_id')
    def _compute_totals(self):
        for wiz in self:
            wiz.total_debit = sum(wiz.line_ids.mapped('amount'))
            wiz.total_credit = sum(wiz.line_ids.mapped('amount'))
            missing = wiz.line_ids.filtered(lambda l: not l.debit_account_id or not l.credit_account_id)
            wiz.missing_account_count = len(missing)
            wiz.warning_message = missing and self.env._(
                "Select the missing accounts for: %s", ', '.join(missing.mapped('product_id.display_name'))) or False

    # ------------------------------------------------------------------------------------------
    # Opening
    # ------------------------------------------------------------------------------------------
    @api.model
    def _action_open(self, events):
        wizard = self.create(self._prepare_wizard_vals(events))
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Create Journal Entry'),
            'res_model': self._name,
            'res_id': wizard.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
            'context': dict(self.env.context, active_model=self._name),
        }

    @api.model
    def _prepare_wizard_vals(self, events):
        events = events.sudo().filtered(lambda e: e.state in PENDING_STATES)
        company = events.company_id
        company.ensure_one()
        events = events.with_company(company)
        pickings = events.picking_id
        scraps = events.scrap_id
        last_date = max(events.mapped('date'))
        journal = events[:1].product_id.categ_id._mia_journal(company)
        purposes = events.filtered(lambda e: e.operation_type in CONSUMPTION_OPS).purpose_id
        partners = pickings.partner_id
        refs = pickings.mapped('name') + scraps.filtered(lambda s: not s.picking_id).mapped('name')
        if not refs:
            refs = [dict(OPERATION_TYPES)[op] for op in sorted(set(events.mapped('operation_type')))]
        origin_moves = events.origin_event_id.filtered(lambda e: e.state == 'posted').account_move_id
        ref = ', '.join(refs)
        if origin_moves:
            ref = self.env._('%(ref)s (return of %(moves)s)', ref=ref, moves=', '.join(origin_moves.mapped('name')))
        return {
            'company_id': company.id,
            'picking_ids': [Command.set(pickings.ids)],
            'scrap_ids': [Command.set(scraps.ids)],
            'date': fields.Date.context_today(self, timestamp=last_date),
            'journal_id': journal.id,
            'ref': ref,
            'partner_id': partners.id if len(partners) == 1 else False,
            'purpose_id': purposes.id if len(purposes) == 1 else False,
            'line_ids': [Command.create(self.env['mia.accounting.wizard.line']._prepare_line_vals(ev)) for ev in events],
            'excluded_line_ids': [Command.create(v) for v in self._prepare_excluded_vals(events, pickings | scraps.picking_id, scraps)],
        }

    @api.model
    def _prepare_excluded_vals(self, events, pickings, scraps):
        """Moves of the selected documents that will NOT be part of the entry, with the reason."""
        result = []
        moves = (pickings.move_ids | scraps.move_ids).filtered(lambda m: m.state == 'done')
        Categ = self.env['product.category']
        for move in moves:
            move_events = move.sudo().mia_event_ids
            if move_events & events:
                continue
            reason = False
            if move_events:
                ev = move_events[0]
                if ev.state == 'not_required':
                    reason = self.env._('No accounting required: %s', ev.exclusion_reason or '')
                else:
                    reason = self.env._('Already accounted in %s', ev.account_move_id.name or '')
            else:
                reason = Categ._mia_ineligibility_reason(move.product_id, move.company_id) or self.env._(
                    'No change of inventory value (e.g. internal transfer)')
            result.append({
                'product_id': move.product_id.id,
                'move_id': move.id,
                'quantity': move.quantity,
                'product_uom_id': move.product_uom.id,
                'reason': reason,
            })
        return result

    # ------------------------------------------------------------------------------------------
    # Recalculation
    # ------------------------------------------------------------------------------------------
    @api.onchange('purpose_id')
    def _onchange_purpose_id(self):
        for line in self.line_ids.filtered(lambda l: l.operation_type in CONSUMPTION_OPS):
            line.purpose_id = self.purpose_id
            line._apply_defaults()

    # ------------------------------------------------------------------------------------------
    # Confirmation
    # ------------------------------------------------------------------------------------------
    def action_create_draft(self):
        return self._create_entry(post=False)

    def action_create_post(self):
        return self._create_entry(post=True)

    def _lock_events(self, events):
        """Serialize accounting of the same events across concurrent transactions.

        1. transaction-level advisory try-lock: a concurrent click fails immediately with a clear message
           (no blocking, no SQL error in the logs);
        2. row lock: under Odoo's REPEATABLE READ isolation, if another transaction already committed an
           entry for these events after our snapshot, PostgreSQL raises a serialization failure; Odoo then
           retries the request, which sees the events as accounted and refuses the duplicate.
        """
        cr = self.env.cr
        cr.execute("SELECT bool_and(pg_try_advisory_xact_lock(%s, id)) FROM unnest(%s::int[]) AS id",
                   [MIA_LOCK_NAMESPACE, events.ids])
        if not cr.fetchone()[0]:
            raise UserError(self.env._(
                'These stock movements are being accounted by another user right now. '
                'Refresh the page and check their accounting status.'))
        cr.execute("SELECT id FROM mia_stock_event WHERE id IN %s FOR UPDATE", [tuple(events.ids)])
        self.env.invalidate_all()

    def _check_entry(self, lines, events):
        _ = self.env._
        company = self.company_id
        currency = company.currency_id
        Account = self.env['account.account']
        errors = []
        if self.state == 'done':
            raise UserError(_('This journal entry proposal has already been used.'))
        if not lines:
            raise UserError(_('There is nothing to account.'))
        already = events.filtered(lambda e: e.state not in PENDING_STATES)
        if already:
            raise UserError(_(
                'Accounting was already generated for: %s. No duplicate entry was created.',
                ', '.join(f"{e.name} ({e.account_move_id.name or dict(ACCOUNTING_STATES)[e.state]})" for e in already)))
        if events.company_id != company:
            raise UserError(_('All lines must belong to company %s.', company.name))
        journal = self.journal_id
        if not journal.active:
            errors.append(_('Journal %s is archived.', journal.display_name))
        if journal.company_id != company:
            errors.append(_('Journal %(j)s does not belong to %(c)s.', j=journal.display_name, c=company.name))
        not_done = events.stock_move_id.filtered(lambda m: m.state != 'done')
        if not_done:
            errors.append(_('Stock moves not completed: %s', ', '.join(not_done.mapped('reference'))))
        missing = lines.filtered(lambda l: not l.debit_account_id or not l.credit_account_id)
        if missing:
            errors.append(_('Missing debit or credit account for: %s. Please select the accounts.',
                            ', '.join(missing.mapped('product_id.display_name'))))
        accounts = lines.debit_account_id | lines.credit_account_id
        foreign = accounts - accounts.filtered_domain(Account._check_company_domain(company))
        if foreign:
            errors.append(_('Accounts not available in %(c)s: %(a)s', c=company.name,
                            a=', '.join(foreign.mapped('display_name'))))
        deprecated = accounts.filtered('deprecated')
        if deprecated:
            errors.append(_('Deprecated accounts cannot be used: %s', ', '.join(deprecated.mapped('display_name'))))
        same = lines.filtered(lambda l: l.debit_account_id and l.debit_account_id == l.credit_account_id)
        if same:
            errors.append(_('Debit and credit accounts are identical for: %s',
                            ', '.join(same.mapped('product_id.display_name'))))
        if any(currency.compare_amounts(l.amount, 0.0) <= 0 for l in lines):
            errors.append(_('Every valuation amount must be strictly positive.'))
        if not self.env.user.has_group('manual_inventory_accounting.group_mia_manager'):
            changed = lines.filtered(lambda l: currency.compare_amounts(l.amount, l.computed_amount))
            if changed:
                errors.append(_('Only Inventory Accounting Managers can change valuation amounts.'))
        if self.require_purpose:
            no_purpose = lines.filtered(lambda l: l.operation_type in CONSUMPTION_OPS and not l.purpose_id)
            if no_purpose:
                errors.append(_('A consumption purpose is required for: %s',
                                ', '.join(no_purpose.mapped('product_id.display_name'))))
        if currency.compare_amounts(self.total_debit, self.total_credit):
            errors.append(_('The journal entry is not balanced.'))
        if errors:
            raise UserError('\n'.join(errors))

    def _prepare_move_vals(self, lines):
        line_cmds = []
        for line in lines:
            debit_acc, credit_acc = line.debit_account_id, line.credit_account_id
            debit_analytic = credit_analytic = False
            if line.analytic_distribution:
                if debit_acc.internal_group in ('expense', 'income'):
                    debit_analytic = line.analytic_distribution
                elif credit_acc.internal_group in ('expense', 'income'):
                    credit_analytic = line.analytic_distribution
                else:
                    debit_analytic = line.analytic_distribution
            common = {
                'name': line.name,
                'product_id': line.product_id.id,
                'quantity': line.quantity,
                'product_uom_id': line.product_uom_id.id,
                'partner_id': line.partner_id.id,
                'mia_event_id': line.event_id.id,
            }
            line_cmds.append(Command.create({
                **common, 'account_id': debit_acc.id, 'debit': line.amount, 'credit': 0.0,
                'analytic_distribution': debit_analytic,
            }))
            line_cmds.append(Command.create({
                **common, 'account_id': credit_acc.id, 'debit': 0.0, 'credit': line.amount,
                'analytic_distribution': credit_analytic,
            }))
        return {
            'move_type': 'entry',
            'company_id': self.company_id.id,
            'journal_id': self.journal_id.id,
            'date': self.date,
            'ref': self.ref,
            'partner_id': self.partner_id.id,
            'mia_is_inventory_entry': True,
            'line_ids': line_cmds,
        }

    def _create_entry(self, post):
        self.ensure_one()
        lines = self.line_ids
        events = lines.event_id.sudo()
        if not events:
            raise UserError(self.env._('There is nothing to account.'))
        self._lock_events(events)
        self._check_entry(lines, events)
        move = self.env['account.move'].with_company(self.company_id).create(self._prepare_move_vals(lines))
        for line in lines:
            vals = {'account_move_id': move.id, 'account_move_ids': [Command.link(move.id)]}
            if line.purpose_id != line.event_id.purpose_id:
                vals['purpose_id'] = line.purpose_id.id
            line.event_id.sudo().write(vals)
        self._log_creation(move, lines)
        self.state = 'done'
        if post:
            move.action_post()
        return self.env['account.move']._mia_action_open(move)

    def _log_creation(self, move, lines):
        Log = self.env['mia.audit.log']
        for line in lines:
            ev = line.event_id
            common = dict(account_move_id=move.id, event_id=ev.id, picking_id=ev.picking_id.id,
                          product_id=line.product_id.id, company_id=self.company_id.id)
            Log._log('created', new_value=f"{line.debit_account_id.code} / {line.credit_account_id.code}: {line.amount}",
                     **common)
            if line.debit_account_id != line.default_debit_account_id:
                Log._log('account_change', field_name='debit_account_id',
                         old_value=line.default_debit_account_id.display_name,
                         new_value=line.debit_account_id.display_name,
                         note=self.env._('Default debit account replaced in the wizard'), **common)
            if line.credit_account_id != line.default_credit_account_id:
                Log._log('account_change', field_name='credit_account_id',
                         old_value=line.default_credit_account_id.display_name,
                         new_value=line.credit_account_id.display_name,
                         note=self.env._('Default credit account replaced in the wizard'), **common)
            if self.currency_id.compare_amounts(line.amount, line.computed_amount):
                Log._log('amount_change', field_name='amount', old_value=str(line.computed_amount),
                         new_value=str(line.amount), note=self.env._('Valuation amount overridden'), **common)


class MiaAccountingWizardLine(models.TransientModel):
    _name = 'mia.accounting.wizard.line'
    _description = 'Inventory Journal Entry Proposal Line'
    _inherit = ['analytic.mixin']

    wizard_id = fields.Many2one('mia.accounting.wizard', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='wizard_id.company_id')
    currency_id = fields.Many2one(related='wizard_id.currency_id')
    event_id = fields.Many2one('mia.stock.event', required=True, readonly=True)
    name = fields.Char(string='Label', required=True)
    product_id = fields.Many2one('product.product', readonly=True)
    operation_type = fields.Selection(OPERATION_TYPES, readonly=True)
    cost_method = fields.Selection(related='event_id.cost_method')
    stock_reference = fields.Char(string='Stock Reference', readonly=True)
    quantity = fields.Float(digits='Product Unit of Measure', readonly=True)
    product_uom_id = fields.Many2one('uom.uom', string='Unit', readonly=True)
    unit_cost = fields.Float(digits='Product Price', compute='_compute_unit_cost')
    computed_amount = fields.Monetary(string='Valuation', readonly=True,
                                      help="Value of the stock valuation layer (Odoo costing).")
    amount = fields.Monetary(string='Amount', required=True)
    purpose_id = fields.Many2one('mia.consumption.purpose', string='Purpose')
    partner_id = fields.Many2one('res.partner')
    debit_account_id = fields.Many2one(
        'account.account', string='Debit Account',
        domain="[('deprecated', '=', False), ('company_ids', 'parent_of', company_id)]")
    credit_account_id = fields.Many2one(
        'account.account', string='Credit Account',
        domain="[('deprecated', '=', False), ('company_ids', 'parent_of', company_id)]")
    default_debit_account_id = fields.Many2one('account.account', readonly=True)
    default_credit_account_id = fields.Many2one('account.account', readonly=True)
    debit_changed = fields.Boolean(compute='_compute_changed')
    credit_changed = fields.Boolean(compute='_compute_changed')
    debit_user_set = fields.Boolean(help="Technical: the debit account was chosen by the user; never re-proposed.")
    credit_user_set = fields.Boolean(help="Technical: the credit account was chosen by the user; never re-proposed.")

    @api.depends('amount', 'quantity')
    def _compute_unit_cost(self):
        for line in self:
            line.unit_cost = line.amount / line.quantity if line.quantity else 0.0

    @api.depends('debit_account_id', 'credit_account_id', 'default_debit_account_id', 'default_credit_account_id')
    def _compute_changed(self):
        for line in self:
            line.debit_changed = line.debit_account_id != line.default_debit_account_id
            line.credit_changed = line.credit_account_id != line.default_credit_account_id

    @api.model
    def _prepare_line_vals(self, event):
        debit, credit = event._get_default_accounts()
        labels = dict(OPERATION_TYPES)
        reference = event.picking_id.name or event.scrap_id.name or event.stock_move_id.reference or event.name
        vals = {
            'event_id': event.id,
            'name': f"{reference} - {labels[event.operation_type]} - {event.product_id.display_name}",
            'product_id': event.product_id.id,
            'operation_type': event.operation_type,
            'stock_reference': reference,
            'quantity': event.quantity,
            'product_uom_id': event.product_uom_id.id,
            'computed_amount': event.value,
            'amount': event.value,
            'purpose_id': event.purpose_id.id,
            'partner_id': event.partner_id.id,
            'debit_account_id': debit.id,
            'credit_account_id': credit.id,
            'default_debit_account_id': debit.id,
            'default_credit_account_id': credit.id,
        }
        distribution = self._default_distribution(event, debit, credit)
        if distribution:
            vals['analytic_distribution'] = distribution
        return vals

    @api.model
    def _default_distribution(self, event, debit, credit):
        pl_account = (debit | credit).filtered(lambda a: a.internal_group in ('expense', 'income'))[:1]
        if not pl_account:
            return False
        distribution = self.env['account.analytic.distribution.model']._get_distribution({
            'product_id': event.product_id.id,
            'product_categ_id': event.categ_id.id,
            'partner_id': event.partner_id.id,
            'partner_category_id': event.partner_id.category_id.ids,
            'account_prefix': pl_account.code,
            'company_id': event.company_id.id,
        })
        distribution = {k: v for k, v in (distribution or {}).items() if k != '__update__'}
        return distribution or False

    def _apply_defaults(self):
        """Re-propose accounts after a purpose change, without overwriting user choices."""
        for line in self:
            event = line.event_id.with_company(line.wizard_id.company_id or line.event_id.company_id)
            debit, credit = event._get_default_accounts(purpose=line.purpose_id)
            # an account differing from its default was chosen by the user: it becomes sticky
            if line.debit_account_id != line.default_debit_account_id:
                line.debit_user_set = True
            if line.credit_account_id != line.default_credit_account_id:
                line.credit_user_set = True
            if not line.debit_user_set:
                line.debit_account_id = debit
            if not line.credit_user_set:
                line.credit_account_id = credit
            line.default_debit_account_id = debit
            line.default_credit_account_id = credit

    @api.onchange('purpose_id')
    def _onchange_purpose_id(self):
        self._apply_defaults()


class MiaAccountingWizardExcluded(models.TransientModel):
    _name = 'mia.accounting.wizard.excluded'
    _description = 'Item excluded from the inventory journal entry'

    wizard_id = fields.Many2one('mia.accounting.wizard', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', readonly=True)
    move_id = fields.Many2one('stock.move', readonly=True)
    quantity = fields.Float(digits='Product Unit of Measure', readonly=True)
    product_uom_id = fields.Many2one('uom.uom', string='Unit', readonly=True)
    reason = fields.Char(readonly=True)
