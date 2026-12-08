import json
from odoo import _, api, fields, models
from odoo.exceptions import UserError

NON_ACCOUNTING_DISPLAY_TYPES = ('line_section', 'line_subsection', 'line_note')


class AccountAccount(models.Model):
    _inherit = "account.account"

    analytic_account_required = fields.Boolean(
        string="Require Analytic Account",
        default=False,
        help="If checked, any journal item, invoice line, or reconciliation operation using this account requires an Analytic Account.",
    )


class AccountMove(models.Model):
    _inherit = "account.move"

    # Legacy fields (kept so old data is not lost)
    driver_id = fields.Many2one("hr.employee", string="Driver (Old)")
    helper_ids = fields.Many2many(
        "hr.employee", "account_move_helper_rel", "move_id", "employee_id",
        string="Helpers (Old)",
    )

    driver_name = fields.Char(string="Driver (Old Text)")
    helper_name = fields.Char(string="Helper (Old Text)")

    driver_ids = fields.Many2many(
        "sale.driver", "account_move_sale_driver_rel", "move_id", "driver_id",
        string="Drivers", tracking=True,
    )
    sale_helper_ids = fields.Many2many(
        "sale.helper", "account_move_sale_helper_rel", "move_id", "helper_id",
        string="Helpers", tracking=True,
    )
    car_id = fields.Many2one("sale.car", string="Car Number", tracking=True)
    region_id = fields.Many2one("sale.region", string="Region", tracking=True)

    # Total weight chini ya fomu ya Invoice / Move
    total_weight = fields.Float(
        string="Total Weight",
        digits=(16, 2),
        compute="_compute_total_weight",
        store=True,
        help="Total weight / amount ratio across all invoice lines.",
    )
    total_weight_uom_id = fields.Many2one(
        comodel_name="uom.uom",
        string="Weight Unit",
        compute="_compute_total_weight",
        store=True,
    )

    @api.depends(
        "invoice_line_ids.amount_ratio_total",
        "invoice_line_ids.amount_ratio_uom_id",
        "invoice_line_ids.display_type",
        "company_id",
        "company_id.use_amount_ratio",
    )
    def _compute_total_weight(self):
        kg_uom = self.env.ref("uom.product_uom_kgm", raise_if_not_found=False)
        if not kg_uom:
            kg_uom = self.env["uom.uom"].search([("name", "=ilike", "kg")], limit=1)

        for move in self:
            company = move.company_id or self.env.company
            if not company.use_amount_ratio:
                move.total_weight = 0.0
                move.total_weight_uom_id = kg_uom
                continue

            total = 0.0
            uom_found = False
            for line in move.invoice_line_ids:
                if line.display_type in NON_ACCOUNTING_DISPLAY_TYPES:
                    continue
                total += line.amount_ratio_total or 0.0
                if not uom_found and line.amount_ratio_uom_id:
                    uom_found = line.amount_ratio_uom_id

            move.total_weight = round(total, 2)
            move.total_weight_uom_id = uom_found or kg_uom

    # Idadi ya mara Gate Pass ilivyochapishwa (0 = haijaprintwa, 1 = print ya 1, >1 = COPY)
    gate_pass_print_count = fields.Integer(
        string="Gate Pass Print Count",
        default=0,
        copy=False,
    )

    # Fields maalum kwa ajili ya Gate Pass report
    gate_pass_driver_name = fields.Char(
        string="Gate Pass Driver",
        compute="_compute_gate_pass_logistics",
    )
    gate_pass_helper_names_str = fields.Char(
        string="Gate Pass Helpers",
        compute="_compute_gate_pass_logistics",
    )
    gate_pass_helper_list_json = fields.Text(
        string="Gate Pass Helper List JSON",
        compute="_compute_gate_pass_logistics",
    )
    gate_pass_truck_name = fields.Char(
        string="Gate Pass Truck",
        compute="_compute_gate_pass_logistics",
    )

    def action_print_gate_pass(self):
        """ Huongeza print counter mara moja kwa kila ombi la kuchapisha Gate Pass na kurudisha report action """
        for move in self:
            move.sudo().write({'gate_pass_print_count': move.gate_pass_print_count + 1})
        return self.env.ref('helper_sales.action_report_gate_pass').report_action(self)

    def _get_linked_sale_orders(self):
        self.ensure_one()
        if 'sale_line_ids' in self.invoice_line_ids._fields:
            return self.invoice_line_ids.mapped('sale_line_ids.order_id')
        return self.env['sale.order']

    @api.depends(
        'driver_ids',
        'driver_ids.name',
        'sale_helper_ids',
        'sale_helper_ids.name',
        'car_id',
        'car_id.name',
        'driver_id',
        'driver_id.name',
        'helper_ids',
        'helper_ids.name',
        'driver_name',
        'helper_name',
        'invoice_line_ids',
    )
    def _compute_gate_pass_logistics(self):
        for move in self:
            orders = move._get_linked_sale_orders()

            # 1. Driver name
            driver = ""
            if 'current_driver_id' in move._fields and move.current_driver_id:
                driver = move.current_driver_id.name or ""
            if not driver and orders and 'current_driver_id' in orders._fields:
                order_drivers = orders.mapped('current_driver_id.name')
                driver = ", ".join([d for d in order_drivers if d])
            if not driver and move.driver_ids:
                driver = ", ".join(move.driver_ids.mapped('name'))
            if not driver and orders and 'driver_ids' in orders._fields:
                order_m2m_drivers = orders.mapped('driver_ids.name')
                driver = ", ".join([d for d in order_m2m_drivers if d])
            if not driver and move.driver_name:
                driver = move.driver_name
            if not driver and move.driver_id:
                driver = move.driver_id.name or ""

            # 2. Helpers list
            helpers = []
            if move.sale_helper_ids:
                helpers.extend(move.sale_helper_ids.mapped('name'))
            if not helpers and orders and 'sale_helper_ids' in orders._fields:
                helpers.extend(orders.mapped('sale_helper_ids.name'))
            if not helpers and move.helper_ids:
                helpers.extend(move.helper_ids.mapped('name'))
            if not helpers and move.helper_name:
                helpers.append(move.helper_name)

            # Ondoa majina tupu au yaliyojirudia huku ukihifadhi mpangilio
            clean_helpers = []
            for h in helpers:
                if h and h not in clean_helpers:
                    clean_helpers.append(h)

            # 3. Truck name
            truck = ""
            if 'vehicle_id' in move._fields and move.vehicle_id:
                truck = move.vehicle_id.license_plate or move.vehicle_id.name or ""
            if not truck and orders and 'vehicle_id' in orders._fields:
                trucks = []
                for v in orders.mapped('vehicle_id'):
                    t_label = v.license_plate or v.name
                    if t_label and t_label not in trucks:
                        trucks.append(t_label)
                truck = ", ".join(trucks)
            if not truck and move.car_id:
                truck = move.car_id.name or ""
            if not truck and orders and 'car_id' in orders._fields:
                car_names = []
                for c in orders.mapped('car_id.name'):
                    if c and c not in car_names:
                        car_names.append(c)
                truck = ", ".join(car_names)

            move.gate_pass_driver_name = driver
            move.gate_pass_helper_names_str = ", ".join(clean_helpers) if clean_helpers else "-"
            move.gate_pass_helper_list_json = json.dumps(clean_helpers)
            move.gate_pass_truck_name = truck

    # Sharti la kuangalia kama mtumiaji yuko kwenye list ya Reviewers
    can_review = fields.Boolean(compute='_compute_can_review')

    @api.depends('company_id.account_reviewer_ids')
    def _compute_can_review(self):
        for move in self:
            reviewers = move.company_id.account_reviewer_ids
            if not reviewers:
                move.can_review = True
            else:
                move.can_review = self.env.user in reviewers

    # Kuongeza 'reviewed' moja kwa moja kwenye state ya asili ya Odoo
    state = fields.Selection(
        selection_add=[('reviewed', 'Reviewed')],
        ondelete={'reviewed': 'set default'}
    )

    def action_review(self):
        """ Inabadilisha state kutoka 'posted' kwenda 'reviewed' baada ya ukaguzi """
        for move in self:
            reviewers = move.company_id.account_reviewer_ids
            if reviewers and self.env.user not in reviewers:
                raise UserError(_("You are not authorized to review this entry. Please contact your administrator."))
            move.state = 'reviewed'
        return True

    def button_draft(self):
        """ Huruhusu Reset to Draft kufanya kazi hata kama entry ipo 'reviewed' """
        reviewed_moves = self.filtered(lambda m: m.state == 'reviewed')
        if reviewed_moves:
            reviewed_moves.write({'state': 'posted'})
        return super().button_draft()

    def action_reverse(self):
        """ Huruhusu Credit Note / Reverse Entry kufanya kazi hata kama entry ipo 'reviewed' """
        reviewed_moves = self.filtered(lambda m: m.state == 'reviewed')
        if reviewed_moves:
            reviewed_moves.write({'state': 'posted'})
        return super().action_reverse()

    def _get_manual_attachments(self):
        """ Attachments uploaded by users (not the auto-generated invoice PDF). """
        self.ensure_one()
        attachments = self.env['ir.attachment'].sudo().search([
            ('res_model', '=', 'account.move'),
            ('res_id', '=', self.id),
            ('res_field', '=', False),
        ])
        pdf_id = self.invoice_pdf_report_id.id if 'invoice_pdf_report_id' in self._fields else False
        prefix = (self.name or '').replace('/', '_')

        def _is_manual(att):
            if pdf_id and att.id == pdf_id:
                return False
            if prefix and prefix != '/' and (att.name or '').startswith(prefix):
                return False
            return True

        return attachments.filtered(_is_manual)

    def _check_credit_note_attachments(self):
        """ Inakagua kama Credit Note ina attachments kabla ya kuifanya Posted """
        for move in self.filtered(lambda m: m.move_type == 'out_refund'):
            if not move._get_manual_attachments():
                raise UserError(_(
                    "Please attach the Delivery Slip signed with the customer and the "
                    "Return Documents from the Inventory person before posting this Credit Note."
                ))

    @api.model
    def _check_analytic_required_on_lines(self, lines, context_label=""):
        """ Inakagua mistari ya ledger/move na kuzuia kama akaunti yenye analytic_account_required haina analytic """
        missing_lines = lines.filtered(
            lambda line: (
                line.display_type not in NON_ACCOUNTING_DISPLAY_TYPES
                and getattr(line.account_id, 'analytic_account_required', False)
                and not line.analytic_distribution
            )
        )
        if missing_lines:
            names = []
            for acc in missing_lines.mapped('account_id'):
                if acc.display_name not in names:
                    names.append(acc.display_name)
            prefix = f"{context_label} " if context_label else ""
            raise UserError(_(
                "%sAnalytic Account is required for the selected account(s):\n%s"
            ) % (prefix, ", ".join(names)))

    def _check_analytic_required_on_moves(self):
        """ Inazuia ku-post muamala wowote (Journal Entry, Invoice, n.k.) bila Analytic """
        target_moves = self.filtered(
            lambda m: m.move_type in (
                'entry', 'out_invoice', 'out_refund', 'in_invoice', 'in_refund', 'out_receipt', 'in_receipt'
            )
        )
        for move in target_moves:
            self._check_analytic_required_on_lines(move.line_ids)

    def _post(self, soft=True):
        # Kagua attachment kwenye Credit Note (out_refund) wakati wa ku-post
        self._check_credit_note_attachments()

        # Kagua Analytic Account kwenye mistari yote ya ledger kabla ya ku-post
        self._check_analytic_required_on_moves()

        for move in self.filtered(lambda m: m.move_type in ('out_invoice', 'out_refund', 'in_invoice', 'in_refund')):
            move.partner_id.commercial_partner_id._check_tin_required()
        return super()._post(soft=soft)


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    amount_ratio_total = fields.Float(
        string="Ordered Weight",
        digits=(16, 2),
        compute="_compute_amount_ratio_total",
        store=True,
        help="Total amount ratio in kg calculated from Quantity and product Amount Ratio.",
    )
    amount_ratio_uom_id = fields.Many2one(
        comodel_name="uom.uom",
        string="Ratio UoM",
        compute="_compute_amount_ratio_uom_id",
        store=True,
    )

    @api.depends("product_id", "product_id.amount_ratio_uom_id", "move_id.move_type")
    def _compute_amount_ratio_uom_id(self):
        kg_uom = self.env.ref("uom.product_uom_kgm", raise_if_not_found=False)
        if not kg_uom:
            kg_uom = self.env["uom.uom"].search([("name", "=ilike", "kg")], limit=1)
        for line in self:
            if line.display_type in NON_ACCOUNTING_DISPLAY_TYPES or not line.product_id:
                line.amount_ratio_uom_id = False
            else:
                line.amount_ratio_uom_id = line.product_id.amount_ratio_uom_id or kg_uom

    @api.depends(
        "product_id",
        "product_id.amount_ratio",
        "product_id.amount_ratio_uom_id",
        "quantity",
        "move_id.company_id",
        "move_id.company_id.use_amount_ratio",
    )
    def _compute_amount_ratio_total(self):
        kg_uom = self.env.ref("uom.product_uom_kgm", raise_if_not_found=False)
        for line in self:
            company = line.move_id.company_id or self.env.company
            if (
                line.display_type in NON_ACCOUNTING_DISPLAY_TYPES
                or not line.product_id
                or not company.use_amount_ratio
            ):
                line.amount_ratio_total = 0.0
                continue

            if 'sale_line_ids' in line._fields and line.sale_line_ids:
                sale_lines = line.sale_line_ids.filtered(lambda sol: sol.product_id == line.product_id)
                if sale_lines and line.quantity == sum(sale_lines.mapped("product_uom_qty")):
                    line.amount_ratio_total = round(sum(sale_lines.mapped("amount_ratio_total")), 2)
                    continue

            ratio = line.product_id.amount_ratio or 0.0
            qty = line.quantity or 0.0
            total = qty * ratio

            ratio_uom = line.product_id.amount_ratio_uom_id
            if ratio_uom and kg_uom and ratio_uom != kg_uom and ratio_uom.category_id == kg_uom.category_id:
                total = ratio_uom._compute_quantity(total, kg_uom, round=False)

            line.amount_ratio_total = round(total, 2)

    @api.onchange('account_id')
    def _onchange_account_id_analytic(self):
        """ Inavuta Analytic Account kutoka kwenye Chart of Account (analytic_account_id) kiotomatiki """
        for line in self:
            if line.account_id and getattr(line.account_id, 'analytic_account_id', False):
                line.analytic_distribution = {str(line.account_id.analytic_account_id.id): 100}
            elif line.account_id and not line.analytic_distribution:
                line.analytic_distribution = False

    @api.constrains('account_id', 'analytic_distribution')
    def _check_analytic_required_bank_statement_lines(self):
        """
        Ngazi ya chini kabisa: inashika mistari ya Manual Operations kwenye Bank Reconciliation
        (mistari ya move ya bank statement line), bila kujali inapitia button gani.
        """
        for line in self:
            move = line.move_id
            if move.state == 'draft':
                continue
            is_statement_move = bool(
                getattr(move, 'statement_line_id', False)
                or getattr(move, 'statement_line_ids', False)
            )
            if not is_statement_move:
                continue
            move._check_analytic_required_on_lines(
                line,
                context_label=_("Bank Reconciliation:"),
            )

    def reconcile(self):
        """ Inakagua pia wakati wa ku-reconcile mistari """
        self.env['account.move']._check_analytic_required_on_lines(
            self,
            context_label=_("Cannot reconcile because"),
        )
        return super().reconcile()


class AccountBankStatementLine(models.Model):
    _inherit = "account.bank.statement.line"

    def _check_analytic_on_statement_lines(self):
        for st_line in self:
            if st_line.move_id:
                st_line.move_id._check_analytic_required_on_lines(
                    st_line.move_id.line_ids,
                    context_label=_("Bank Reconciliation:"),
                )

    def write(self, vals):
        res = super().write(vals)
        if 'line_ids' in vals or 'is_reconciled' in vals:
            self._check_analytic_on_statement_lines()
        return res


class BankRecWidget(models.Model):
    _inherit = "bank.rec.widget"

    _ANALYTIC_SKIP_FLAGS = (
        'liquidity', 'auto_balance', 'tax_line', 'exchange_diff', 'early_payment',
    )

    def _check_analytic_manual_lines(self):
        """ Inakagua mistari ya Manual Operations kwenye widget kabla ya Validate """
        for widget in self:
            missing_accounts = []
            for rec_line in widget.line_ids:
                if rec_line.flag in self._ANALYTIC_SKIP_FLAGS:
                    continue
                account = rec_line.account_id
                if (
                    account
                    and getattr(account, 'analytic_account_required', False)
                    and not rec_line.analytic_distribution
                    and account.display_name not in missing_accounts
                ):
                    missing_accounts.append(account.display_name)
            if missing_accounts:
                raise UserError(_(
                    "Cannot validate reconciliation because Analytic Account is required for:\n%s"
                ) % ", ".join(missing_accounts))

    def button_validate(self, *args, **kwargs):
        self._check_analytic_manual_lines()
        return super().button_validate(*args, **kwargs)

    # Methods zifuatazo zitaitwa tu kama zipo kwenye version yako ya Odoo
    # (kama hazipo kwenye parent, hazitaitwa kamwe, kwa hiyo ni salama).
    def js_action_validate(self, *args, **kwargs):
        self._check_analytic_manual_lines()
        return super().js_action_validate(*args, **kwargs)

    def _action_validate(self, *args, **kwargs):
        self._check_analytic_manual_lines()
        return super()._action_validate(*args, **kwargs)


class IrActionsReportGatePass(models.Model):
    _inherit = "ir.actions.report"

    def _render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        report_name = self._get_report(report_ref).report_name if hasattr(self, '_get_report') else report_ref
        if report_name == 'helper_sales.report_gate_pass_document' and res_ids:
            moves = self.env['account.move'].browse(res_ids).exists()
            for move in moves:
                move.sudo().write({'gate_pass_print_count': move.gate_pass_print_count + 1})
        return super()._render_qweb_pdf(report_ref, res_ids=res_ids, data=data)