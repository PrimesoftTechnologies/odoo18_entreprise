from odoo import api, fields, models


class StockMove(models.Model):
    _inherit = 'stock.move'

    # Defined directly (no analytic.mixin) to avoid duplicating stock.move's own fields
    analytic_distribution = fields.Json(string='Analytic Distribution', copy=True)
    analytic_precision = fields.Integer(
        store=False,
        default=lambda self: self.env['decimal.precision'].precision_get('Percentage Analytic'),
    )
    amount_ratio_total = fields.Float(
        string="Ordered Weight",
        digits=(16, 2),
        compute="_compute_amount_ratio_total",
        store=True,
        help="Total amount ratio in kg calculated from product demand/quantity and Amount Ratio.",
    )
    amount_ratio_uom_id = fields.Many2one(
        comodel_name="uom.uom",
        string="Ratio UoM",
        compute="_compute_amount_ratio_uom_id",
        store=True,
    )

    @api.depends("product_id", "product_id.amount_ratio_uom_id")
    def _compute_amount_ratio_uom_id(self):
        kg_uom = self.env.ref("uom.product_uom_kgm", raise_if_not_found=False)
        if not kg_uom:
            kg_uom = self.env["uom.uom"].search([("name", "=ilike", "kg")], limit=1)
        for move in self:
            if not move.product_id:
                move.amount_ratio_uom_id = False
            else:
                move.amount_ratio_uom_id = move.product_id.amount_ratio_uom_id or kg_uom

    @api.depends(
        "product_id",
        "product_id.amount_ratio",
        "product_id.amount_ratio_uom_id",
        "product_uom_qty",
        "quantity",
        "company_id",
        "company_id.use_amount_ratio",
    )
    def _compute_amount_ratio_total(self):
        kg_uom = self.env.ref("uom.product_uom_kgm", raise_if_not_found=False)
        for move in self:
            company = move.company_id or self.env.company
            if not move.product_id or not company.use_amount_ratio:
                move.amount_ratio_total = 0.0
                continue

            qty = move.quantity if move.state == "done" and move.quantity else move.product_uom_qty
            qty = qty or 0.0
            ratio = move.product_id.amount_ratio or 0.0
            total = qty * ratio

            ratio_uom = move.product_id.amount_ratio_uom_id
            if ratio_uom and kg_uom and ratio_uom != kg_uom and ratio_uom.category_id == kg_uom.category_id:
                total = ratio_uom._compute_quantity(total, kg_uom, round=False)

            move.amount_ratio_total = round(total, 2)

    def _prepare_account_move_line(self, *args, **kwargs):
        res = super()._prepare_account_move_line(*args, **kwargs)
        self.ensure_one()
        if not self.analytic_distribution:
            return res

        for cmd in res:
            if isinstance(cmd, (list, tuple)) and len(cmd) >= 3 and isinstance(cmd[2], dict):
                line_vals = cmd[2]
                if not line_vals.get("analytic_distribution"):
                    line_vals["analytic_distribution"] = self.analytic_distribution
        return res