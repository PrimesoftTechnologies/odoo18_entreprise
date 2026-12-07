# -*- coding: utf-8 -*-
"""Hide the 'Update Quantity' button on the Product form for everybody who is not in the
'Helper Sales: Can Update Quantity' group. (The server-side lock in product.py stays as it is.)"""

from odoo import api, fields, models

UPDATE_QTY_GROUP = 'helper_sales.group_update_quantity'


def _restrict_update_quantity_button(arch):
    for node in arch.xpath("//button[@name='action_update_quantity_on_hand']"):
        node.set('groups', UPDATE_QTY_GROUP)


class ProductTemplateHideUpdateQty(models.Model):
    _inherit = 'product.template'

    amount_ratio = fields.Float(
        string='Ordered Weight',
        digits='Stock Weight',
        help='Ordered weight for this product (default unit in kg).',
    )
    amount_ratio_uom_id = fields.Many2one(
        comodel_name='uom.uom',
        string='Ordered Weight UoM',
        default=lambda self: self._default_amount_ratio_uom_id(),
        help='Unit of measure for Ordered Weight (default is kg).',
    )

    @api.model
    def _default_amount_ratio_uom_id(self):
        kg_uom = self.env.ref('uom.product_uom_kgm', raise_if_not_found=False)
        if not kg_uom:
            kg_uom = self.env['uom.uom'].search([('name', '=ilike', 'kg')], limit=1)
        return kg_uom.id if kg_uom else False

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'form':
            _restrict_update_quantity_button(arch)
        return arch, view


class ProductProductHideUpdateQty(models.Model):
    _inherit = 'product.product'

    amount_ratio = fields.Float(
        related='product_tmpl_id.amount_ratio',
        string='Amount Ratio',
        readonly=False,
    )
    amount_ratio_uom_id = fields.Many2one(
        related='product_tmpl_id.amount_ratio_uom_id',
        string='Ordered Weight UoM',
        readonly=False,
    )

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == 'form':
            _restrict_update_quantity_button(arch)
        return arch, view