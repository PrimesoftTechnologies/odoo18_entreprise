from odoo import fields, models


class ResCompanyExternalUsers(models.Model):
    _inherit = 'res.company'

    authorized_vendor_assignee_ids = fields.Many2many(
        'res.users',
        'res_company_authorized_vendor_assignee_rel',
        'company_id',
        'user_id',
        string='Authorized Vendor Assignees / Creators',
        help="Users authorized to assign or create external vendors.",
    )

    authorized_customer_assignee_ids = fields.Many2many(
        'res.users',
        'res_company_authorized_customer_assignee_rel',
        'company_id',
        'user_id',
        string='Authorized Customer Assignees / Creators',
        help="Users authorized to assign or create external customers.",
    )

    authorized_product_creator_ids = fields.Many2many(
        'res.users',
        'res_company_authorized_product_creator_rel',
        'company_id',
        'user_id',
        string='Authorized Product Creators',
        help="Users authorized to create products.",
    )