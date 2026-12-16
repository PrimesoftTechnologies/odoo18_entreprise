{
    'name': 'Primesoft Lite TRA EFD',
    'version': '18.0.1.2.0',
    'summary': 'TRA fiscal receipts for Odoo invoices through the TRA Simon API (Basic Auth)',
    'description': """
Lightweight TRA EFD integration for Odoo 18 using the "TRA Simon" REST API:
- Generate receipts from customer invoices (POST /invoices or POST /generate-invoices)
- Check a receipt (GET /invoices/{id}) and compare Odoo with the provider (GET /invoices)
- Sync Z-Reports (GET /zreports) and Periodic Reports (GET /periodic-reports)
- QR code on the invoice, printable receipt, dashboard
    """,
    'author': 'Primesoft Technologies Limited',
    'website': 'https://www.primesoft.co.tz',
    'category': 'Accounting/Localizations',
    'depends': ['account'],
    'external_dependencies': {'python': ['qrcode', 'requests']},
    'data': [
        'security/ir.model.access.csv',
        'security/tra_lite_security.xml',
        'data/tra_lite_data.xml',
        'data/tra_lite_cron.xml',
        'wizard/tra_lite_zreport_wizard_views.xml',
        'wizard/tra_lite_periodic_wizard_views.xml',
        'wizard/tra_lite_zreport_print_wizard_views.xml',
        'wizard/tra_lite_receipt_replace_wizard_views.xml',
        'wizard/tra_lite_receipt_confirm_wizard_views.xml',
        'views/tra_lite_config_views.xml',
        'views/tra_lite_receipt_views.xml',
        'views/tra_lite_combined_views.xml',
        'views/tra_lite_zreport_views.xml',
        'views/tra_lite_periodic_views.xml',
        'views/account_move_views.xml',
        'views/res_partner_views.xml',
        'views/tra_lite_dashboard_views.xml',
        'views/tra_lite_menu.xml',
        'report/tra_lite_receipt_report.xml',
        'report/tra_lite_zreport_report.xml',
        'report/tra_lite_justification_report.xml',
        'report/invoice.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'primesoft_lite_tra/static/src/js/tra_lite_dashboard.js',
            'primesoft_lite_tra/static/src/js/tra_lite_receipt_popup.js',
            'primesoft_lite_tra/static/src/xml/tra_lite_dashboard.xml',
            'primesoft_lite_tra/static/src/xml/tra_lite_receipt_popup.xml',
            'primesoft_lite_tra/static/src/scss/tra_lite_dashboard.scss',
            'primesoft_lite_tra/static/src/scss/tra_lite_replaced.scss',
            'primesoft_lite_tra/static/src/scss/tra_lite_receipt_popup.scss',
        ],
    },
    'installable': True,
    'application': True,
    'auto_install': False,
    'license': 'LGPL-3',
}