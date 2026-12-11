from odoo import api, fields, models


class StockValuationLayer(models.Model):
    _inherit = 'stock.valuation.layer'

    mia_event_ids = fields.One2many('mia.stock.event', 'svl_id', string='Manual Accounting Event')

    @api.model_create_multi
    def create(self, vals_list):
        layers = super().create(vals_list)
        # Automated valuation layers are filtered out inside: Odoo already accounts them.
        self.env['mia.stock.event']._create_from_layers(layers.sudo())
        return layers
