# -*- coding: utf-8 -*-

import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    car_id = fields.Many2one(
        'sale.car', string='Car Number',
        compute='_compute_car_id', store=True, readonly=False, tracking=True,
    )

    company_use_amount_ratio = fields.Boolean(
        related='company_id.use_amount_ratio',
        string='Company Uses Ordered Weight',
    )
    amount_ratio_total = fields.Float(
        string='Ordered Weight',
        digits=(16, 2),
        compute='_compute_amount_ratio_total',
        store=True,
        help='Total ordered weight across all move lines in this picking.',
    )
    amount_ratio_uom_id = fields.Many2one(
        comodel_name='uom.uom',
        string='Ordered Weight UoM',
        compute='_compute_amount_ratio_uom_id',
        store=True,
    )

    # Alias / Total Weight fields kwa fomu ya chini ya Delivery
    total_weight = fields.Float(
        string='Total Weight',
        digits=(16, 2),
        compute='_compute_total_weight',
        store=True,
        help='Total weight across all delivery moves.',
    )
    total_weight_uom_id = fields.Many2one(
        comodel_name='uom.uom',
        string='Weight Unit',
        compute='_compute_total_weight',
        store=True,
    )

    @api.depends('sale_id.car_id')
    def _compute_car_id(self):
        for picking in self:
            picking.car_id = picking.sale_id.car_id or picking.car_id

    @api.depends(
        'move_ids',
        'move_ids.amount_ratio_uom_id',
        'company_id',
        'company_id.use_amount_ratio',
    )
    def _compute_amount_ratio_uom_id(self):
        kg_uom = self.env.ref('uom.product_uom_kgm', raise_if_not_found=False)
        if not kg_uom:
            kg_uom = self.env['uom.uom'].search([('name', '=ilike', 'kg')], limit=1)
        for picking in self:
            company = picking.company_id or self.env.company
            if not company.use_amount_ratio:
                picking.amount_ratio_uom_id = False
                continue
            uoms = picking.move_ids.mapped('amount_ratio_uom_id').filtered(lambda u: u)
            picking.amount_ratio_uom_id = uoms[:1].id if uoms else (kg_uom.id if kg_uom else False)

    @api.depends(
        'move_ids',
        'move_ids.amount_ratio_total',
        'company_id',
        'company_id.use_amount_ratio',
    )
    def _compute_amount_ratio_total(self):
        for picking in self:
            company = picking.company_id or self.env.company
            if not company.use_amount_ratio:
                picking.amount_ratio_total = 0.0
                continue
            picking.amount_ratio_total = round(sum(picking.move_ids.mapped('amount_ratio_total')), 2)

    @api.depends(
        'amount_ratio_total',
        'amount_ratio_uom_id',
        'move_ids.amount_ratio_total',
        'move_ids.amount_ratio_uom_id',
        'company_id',
        'company_id.use_amount_ratio',
    )
    def _compute_total_weight(self):
        kg_uom = self.env.ref('uom.product_uom_kgm', raise_if_not_found=False)
        if not kg_uom:
            kg_uom = self.env['uom.uom'].search([('name', '=ilike', 'kg')], limit=1)
        for picking in self:
            company = picking.company_id or self.env.company
            if not company.use_amount_ratio:
                picking.total_weight = 0.0
                picking.total_weight_uom_id = kg_uom
                continue
            picking.total_weight = round(picking.amount_ratio_total or 0.0, 2)
            picking.total_weight_uom_id = picking.amount_ratio_uom_id or kg_uom

    # ---- Rule: Return needs signed delivery slip attached before validating ----------------
    def _check_signed_delivery_slip_attached(self):
        for picking in self:
            # Angalia kama ni Return (kwa mfano kama ina return_id au inatoka kwa mteja kwenda stock)
            if picking.return_id or (picking.picking_type_code == 'incoming' and picking.location_id.usage == 'customer'):
                count = self.env['ir.attachment'].sudo().search_count([
                    ('res_model', '=', 'stock.picking'),
                    ('res_id', '=', picking.id),
                    ('res_field', '=', False),
                ])
                if not count:
                    raise UserError(_(
                        "Please attach the Delivery Slip that is signed by the customer before validating this Return."
                    ))

    def button_validate(self):
        """ Kagua attachment ya Delivery Slip wakati wa kubonyeza Validate kwenye Return """
        self._check_signed_delivery_slip_attached()
        return super().button_validate()

    # ---- Rule: Receipts only from a Purchase Order ----------------------------------------
    @api.model
    def _check_receipt_has_purchase_order(self, vals):
        ptype_id = vals.get('picking_type_id') or self.env.context.get('default_picking_type_id')
        ptype = self.env['stock.picking.type'].browse(ptype_id) if ptype_id else self.env['stock.picking.type']
        if not ptype or ptype.code != 'incoming':
            return
        if vals.get('return_id'):
            return  # customer / vendor returns
        location = (self.env['stock.location'].browse(vals['location_id'])
                    if vals.get('location_id') else ptype.default_location_src_id)
        if location and location.usage != 'supplier':
            return  # inter-warehouse / production / customer return flows
        origin = vals.get('origin') or ''
        names = [n.strip() for n in re.split(r'[,;]', origin) if n.strip()]
        if names and self.env['purchase.order'].sudo().search_count([('name', 'in', names)]):
            return
        for key in ('move_ids', 'move_ids_without_package'):
            for cmd in vals.get(key) or []:
                if (isinstance(cmd, (list, tuple)) and len(cmd) > 2
                        and isinstance(cmd[2], dict) and cmd[2].get('purchase_line_id')):
                    return
        raise UserError(_(
            "You cannot create a Receipt manually. Receipts must come from a Purchase Order "
            "(confirm the Purchase Order and use its Receipt)."
        ))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.context.get('skip_receipt_po_check') and not self.env.su:
            for vals in vals_list:
                self._check_receipt_has_purchase_order(vals)
        return super().create(vals_list)