from odoo import fields, models


class StockMove(models.Model):
    _inherit = 'stock.move'

    # Defined directly (no analytic.mixin) to avoid duplicating stock.move's own fields
    analytic_distribution = fields.Json(string='Analytic Distribution', copy=True)
    analytic_precision = fields.Integer(
        store=False,
        default=lambda self: self.env['decimal.precision'].precision_get('Percentage Analytic'),
    )
    hide_cost_share = fields.Boolean(
        string='Hide Cost Share (%)',
        default=False,
        copy=False,
    )

    def action_hide_cost_share(self):
        """Inaruhusu kuendelea na move ya by-product hata kama cost_share haijawekwa (0)."""
        self.ensure_one()
        self.sudo().write({'hide_cost_share': True})
        return {
            'type': 'ir.actions.act_window',
            'name': self._description,
            'res_model': 'stock.move',
            'res_id': self.id,
            'views': [[False, 'form']],
            'target': 'new',
            'context': self.env.context,
        }