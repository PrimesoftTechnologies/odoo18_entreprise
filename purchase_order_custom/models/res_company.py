from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    purchase_approval_required = fields.Boolean(
        string='Purchase Approval Required',
        default=False,
    )

    procurement_manager_ids = fields.Many2many(
        'res.users',
        'res_company_procurement_manager_rel',
        'company_id',
        'user_id',
        string='Procurement Managers',
        help="Users authorized to approve the first stage (Procurement).",
    )

    finance_manager_ids = fields.Many2many(
        'res.users',
        'res_company_finance_manager_rel',
        'company_id',
        'user_id',
        string='Finance Managers',
        help="Users authorized to approve the second and final stage (Finance).",
    )