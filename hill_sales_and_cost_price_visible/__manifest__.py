# -*- coding: utf-8 -*-
{
    'name': 'Hill Sales and Cost Price Visible',
    'version': '18.0.1.0.5',
    'summary': 'Control which users can see Sales Price and Cost on products',
    'description': """
Adds a checkbox in the user's Access Rights tab. Only users with
"Can See Sales & Cost Price" ticked will see the Sales Price and Cost
fields on the product form (and product list).

Also adds a product search bar and a "Search Price Rules" button
on the pricelist form.
    """,
    'category': 'Sales',
    'author': 'Hill',
    'depends': ['product', 'account', 'sale'],
    'data': [
        'security/security.xml',
        'views/product_views.xml',
        'views/product_pricelist_views.xml',
        'views/sale_order_views.xml', 
        'views/sale_report_templates.xml',
        'views/account_move_views.xml',       
        'views/report_invoice_templates.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'hill_sales_and_cost_price_visible/static/src/scss/pricelist_search.scss',
        ],
    },
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}