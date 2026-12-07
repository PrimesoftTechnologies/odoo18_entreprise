# -*- coding: utf-8 -*-

{
    "name": "Helper Sales",
    "version": "18.0.4.6.2",
    "category": "Sales",
    "sequence": -28,
    "summary": "Logistics, approvals and controls for Sales, Inventory and Accounting",
    "description": """
- Drivers, Helpers (typed or selected), Car Number and Region on Sales Orders / Invoices
- Car Number and Analytic Distribution on Internal Transfers
- Mandatory attachments for Return (delivery) and Credit Note
- Approval for Physical Inventory counting
- TIN mandatory for customers and vendors
- Receipts only from Purchase Orders
- Update Quantity restricted to one authorised group
- Automatic Product Internal Reference based on Product Categories (Short Code & Prefix)
- Configuration tool to bulk generate product references
- Manufacturing: 2-level approval (Production Manager, Cost Shared Manager)
    """,
    "author": "PrimeSoft Technologies",
    "depends": [
        "sale_management",
        "sale_stock",
        "purchase",
        "purchase_stock",
        "stock",
        "mrp",
        "hr",
        "account",
        "analytic",
        "fleet",
    ],
    "data": [
        "security/security.xml",
        "security/security_extra.xml",
        "security/security_business.xml",
        "security/security_business_company.xml",
        "security/security_fleet.xml",
        "security/ir.model.access.csv",
        "data/sequence.xml",
        "views/sale_order_views.xml",
        "views/account_move_views.xml",
        "views/account_payment_views.xml",
        "views/stock_views.xml",
        "views/partner_views.xml",
        "views/product_views.xml",
        "views/res_config_settings_views.xml",
        "views/mrp_views.xml",
        "views/account_extra_views.xml",
        "views/business_model_views.xml",
        "views/mrp_uom_views.xml",
        "views/vehicle_views.xml",
        "views/fleet_register_views.xml",
        "reports/invoice_report.xml",
        "reports/sale_report.xml",
    ],
    "installable": True,
    "application": True,
    "license": "LGPL-3",
}