# -*- coding: utf-8 -*-

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ResCompany(models.Model):
    _inherit = 'res.company'

    use_amount_ratio = fields.Boolean(
        string='Ordered Weight',
        default=False,
        help='Enable Amount Ratio on products, sales order lines, and sales reports for this company.',
    )


class SaleCar(models.Model):
    _name = 'sale.car'
    _description = 'Sales Car'
    _rec_name = 'name'

    name = fields.Char(string='Car Number', required=True)
    model_name = fields.Char(string='Car Model')


class SaleRegion(models.Model):
    _name = 'sale.region'
    _description = 'Sales Region'
    _rec_name = 'name'

    name = fields.Char(string='Region Name', required=True)
    code = fields.Char(string='Region Code')


class SaleDriver(models.Model):
    _name = 'sale.driver'
    _description = 'Driver'
    _order = 'name'
    _check_company_auto = True

    name = fields.Char(string='Driver Name', required=True)
    phone = fields.Char(string='Phone')
    employee_id = fields.Many2one(
        'hr.employee',
        string='Employee (optional)',
        check_company=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
        index=True,
        required=True,
    )
    active = fields.Boolean(default=True)
    is_external = fields.Boolean(
        string='External', default=False, copy=False,
        help="Typed on an order for someone who is not in the list. External names are not shown in the list.")

    @api.onchange('employee_id')
    def _onchange_employee_id(self):
        for driver in self:
            if driver.employee_id and driver.employee_id.company_id:
                driver.company_id = driver.employee_id.company_id

    @api.model
    def name_create(self, name):
        # A name typed on an order is kept for that order only, it is NOT added to the selectable list
        company_id = self.env.context.get('default_company_id') or self.env.company.id
        record = self.create({'name': name, 'is_external': True, 'company_id': company_id})
        return record.id, record.display_name


class SaleHelper(models.Model):
    _name = 'sale.helper'
    _description = 'Helper'
    _order = 'name'
    _check_company_auto = True

    name = fields.Char(string='Helper Name', required=True)
    phone = fields.Char(string='Phone')
    employee_id = fields.Many2one(
        'hr.employee',
        string='Employee (optional)',
        check_company=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
        index=True,
        required=True,
    )
    active = fields.Boolean(default=True)
    is_external = fields.Boolean(
        string='External', default=False, copy=False,
        help="Typed on an order for someone who is not in the list. External names are not shown in the list.")

    @api.onchange('employee_id')
    def _onchange_employee_id(self):
        for helper in self:
            if helper.employee_id and helper.employee_id.company_id:
                helper.company_id = helper.employee_id.company_id

    @api.model
    def name_create(self, name):
        # A name typed on an order is kept for that order only, it is NOT added to the selectable list
        company_id = self.env.context.get('default_company_id') or self.env.company.id
        record = self.create({'name': name, 'is_external': True, 'company_id': company_id})
        return record.id, record.display_name


class SaleOrder(models.Model):
    _inherit = "sale.order"

    # Legacy fields
    driver_id = fields.Many2one("hr.employee", string="Driver (Old)")
    helper_ids = fields.Many2many(
        "hr.employee", "sale_order_helper_rel", "order_id", "employee_id",
        string="Helpers (Old)",
    )

    # Old free-text fields (kept only so old data is not lost; not shown on the forms)
    driver_name = fields.Char(string="Driver (Old Text)")
    helper_name = fields.Char(string="Helper (Old Text)")

    # Pick people from the list, or type an outside name (kept on this order only, not added to the list)
    driver_ids = fields.Many2many(
        "sale.driver", "sale_order_sale_driver_rel", "order_id", "driver_id",
        string="Drivers", tracking=True,
        required=True,
    )
    sale_helper_ids = fields.Many2many(
        "sale.helper", "sale_order_sale_helper_rel", "order_id", "helper_id",
        string="Helpers", tracking=True,
        required=True,
    )

    car_id = fields.Many2one("sale.car", string="Car Number", required=True, tracking=True)
    region_id = fields.Many2one("sale.region", string="Region", required=True, tracking=True)

    total_weight = fields.Float(
        string="Total Weight",
        digits=(16, 2),
        compute="_compute_total_weight",
        store=True,
        help="Total weight / amount ratio across all order lines.",
    )
    total_weight_uom_id = fields.Many2one(
        comodel_name="uom.uom",
        string="Weight Unit",
        compute="_compute_total_weight",
        store=True,
    )

    @api.depends(
        "order_line.amount_ratio_total",
        "order_line.amount_ratio_uom_id",
        "order_line.display_type",
        "company_id",
        "company_id.use_amount_ratio",
    )
    def _compute_total_weight(self):
        kg_uom = self.env.ref("uom.product_uom_kgm", raise_if_not_found=False)
        if not kg_uom:
            kg_uom = self.env["uom.uom"].search([("name", "=ilike", "kg")], limit=1)

        for order in self:
            company = order.company_id or self.env.company
            if not company.use_amount_ratio:
                order.total_weight = 0.0
                order.total_weight_uom_id = kg_uom
                continue

            total = 0.0
            uom_found = False
            for line in order.order_line:
                if line.display_type in ("line_section", "line_subsection", "line_note"):
                    continue
                total += line.amount_ratio_total or 0.0
                if not uom_found and line.amount_ratio_uom_id:
                    uom_found = line.amount_ratio_uom_id

            order.total_weight = round(total, 2)
            order.total_weight_uom_id = uom_found or kg_uom

    def _prepare_invoice(self):
        invoice_vals = super()._prepare_invoice()
        invoice_vals.update({
            'driver_ids': [(6, 0, self.driver_ids.ids)],
            'sale_helper_ids': [(6, 0, self.sale_helper_ids.ids)],
            'car_id': self.car_id.id,
            'region_id': self.region_id.id,
        })
        return invoice_vals

    def action_confirm(self):
        for order in self:
            if not order.driver_ids or not order.sale_helper_ids:
                raise UserError(_("Driver and Helper are required on %s.", order.name))
            order.partner_id.commercial_partner_id._check_tin_required()
        return super().action_confirm()

    def _check_unfinished_payment_limit(self):
        enabled, cutoff, period_label = self.env['res.config.settings']._get_payment_pending_rule()
        if not enabled or not cutoff:
            return

        for order in self:
            partner = order.partner_id.commercial_partner_id
            if not partner:
                continue
            unfinished_payment = self.env['account.payment'].search([
                ('partner_id', '=', partner.id),
                ('state', 'in', ['draft', 'in_process']),
                ('create_date', '<', cutoff),
            ], limit=1)
            if unfinished_payment:
                raise UserError(_(
                    "Customer '%(partner)s' has a previous payment that is still incomplete "
                    "for more than %(period)s (Reference: %(ref)s). "
                    "Please complete the previous payment before creating a new invoice.",
                    partner=partner.display_name,
                    period=period_label,
                    ref=unfinished_payment.name or unfinished_payment.id,
                ))

    def action_view_invoice(self, invoices=False):
        return super().action_view_invoice(invoices)


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    amount_ratio_total = fields.Float(
        string="Ordered Weight",
        digits=(16, 2),
        compute="_compute_amount_ratio_total",
        store=True,
        help="Total amount ratio in kg calculated as Quantity multiplied by product Amount Ratio.",
    )
    amount_ratio_uom_id = fields.Many2one(
        comodel_name="uom.uom",
        string="Weight",
        compute="_compute_amount_ratio_uom_id",
        store=True,
    )

    @api.depends("product_id", "product_id.amount_ratio_uom_id")
    def _compute_amount_ratio_uom_id(self):
        kg_uom = self.env.ref("uom.product_uom_kgm", raise_if_not_found=False)
        if not kg_uom:
            kg_uom = self.env["uom.uom"].search([("name", "=ilike", "kg")], limit=1)
        for line in self:
            if line.display_type or not line.product_id:
                line.amount_ratio_uom_id = False
            else:
                line.amount_ratio_uom_id = line.product_id.amount_ratio_uom_id or kg_uom

    @api.depends(
        "product_id",
        "product_id.amount_ratio",
        "product_id.amount_ratio_uom_id",
        "product_uom_qty",
        "order_id.company_id",
        "order_id.company_id.use_amount_ratio",
    )
    def _compute_amount_ratio_total(self):
        kg_uom = self.env.ref("uom.product_uom_kgm", raise_if_not_found=False)
        for line in self:
            company = line.order_id.company_id or self.env.company
            if line.display_type or not line.product_id or not company.use_amount_ratio:
                line.amount_ratio_total = 0.0
                continue

            ratio = line.product_id.amount_ratio or 0.0
            qty = line.product_uom_qty or 0.0
            total = qty * ratio

            ratio_uom = line.product_id.amount_ratio_uom_id
            if ratio_uom and kg_uom and ratio_uom != kg_uom and ratio_uom.category_id == kg_uom.category_id:
                total = ratio_uom._compute_quantity(total, kg_uom, round=False)

            line.amount_ratio_total = round(total, 2)


class SaleAdvancePaymentInv(models.TransientModel):
    _inherit = 'sale.advance.payment.inv'

    def create_invoices(self):
        active_ids = self.env.context.get('active_ids') or self.env.context.get('active_id')
        if self.env.context.get('active_model') == 'sale.order' and active_ids:
            orders = self.env['sale.order'].browse(active_ids)
            orders._check_unfinished_payment_limit()
        return super().create_invoices()