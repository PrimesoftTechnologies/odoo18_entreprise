{
    'name': 'Manual Inventory Valuation Accounting',
    'version': '18.0.1.0.0',
    'summary': 'Prepare, review and post journal entries for stock moves of manually valued product categories',
    'description': """
Manual Inventory Valuation Accounting
=====================================
Bridges inventory and accounting for product categories configured with
*Manual* inventory valuation:

* one persistent accounting event per valuation layer (Standard / AVCO / FIFO values taken from Odoo)
* "Create Journal Entry" on receipts, deliveries, consumptions, returns, scraps and inventory adjustments
* pre-filled but fully editable accounts (consumption purposes, category and location defaults)
* server-side duplicate prevention, reversal tracking and an audit log
* analysis and reconciliation reports
""",
    'author': 'Afyacall',
    'category': 'Accounting/Accounting',
    'license': 'OPL-1',
    'depends': ['stock_account'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/sequence.xml',
        'views/product_category_views.xml',
        'views/consumption_purpose_views.xml',
        'views/stock_event_views.xml',
        'views/stock_picking_views.xml',
        'views/stock_move_views.xml',
        'views/accounting_views.xml',
        'views/reporting_views.xml',
        'wizard/inventory_accounting_wizard_views.xml',
        'wizard/backfill_wizard_views.xml',
        'reports/inventory_accounting_report.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': False,
}
