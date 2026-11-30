from odoo import api, models
from odoo.exceptions import UserError


class ResPartnerExternalControl(models.Model):
    _inherit = 'res.partner'

    def _is_customer_creation(self, vals):
        ctx = self.env.context
        return bool(
            vals.get('customer_rank', 0) > 0
            or ctx.get('res_partner_search_mode') == 'customer'
            or ctx.get('default_customer_rank', 0) > 0
        )

    def _is_vendor_creation(self, vals):
        ctx = self.env.context
        return bool(
            vals.get('supplier_rank', 0) > 0
            or ctx.get('res_partner_search_mode') == 'supplier'
            or ctx.get('default_supplier_rank', 0) > 0
        )

    @api.model_create_multi
    def create(self, vals_list):
        current_user = self.env.user
        default_company = self.env.company

        for vals in vals_list:
            company_id = vals.get('company_id') or default_company.id
            company = self.env['res.company'].browse(company_id)

            if self._is_customer_creation(vals):
                assigned_customers = company.authorized_customer_assignee_ids
                if assigned_customers and current_user not in assigned_customers:
                    raise UserError(
                        "You are not assigned to create customers. "
                        "Only assigned customer users can create customers."
                    )

            if self._is_vendor_creation(vals):
                assigned_vendors = company.authorized_vendor_assignee_ids
                if assigned_vendors and current_user not in assigned_vendors:
                    raise UserError(
                        "You are not assigned to create vendors. "
                        "Only assigned vendor users can create vendors."
                    )

        return super().create(vals_list)