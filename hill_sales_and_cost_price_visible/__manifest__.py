# -*- coding: utf-8 -*-
{
    'name': 'Hill Sales and Cost Price Visible',
    'version': '18.0.1.0.4',
    'summary': 'Control which users can see Sales Price and Cost on products',
    'description': """
Adds a checkbox in the user's Access Rights tab. Only users with
"Can See Sales & Cost Price" ticked will see the Sales Price and Cost
fields on the product form (and product list).
    """,
    'category': 'Sales',
    'author': 'Hill',
    'depends': ['product', 'account'],
    'data': [
        'security/security.xml',
        'views/product_views.xml',
        'views/product_pricelist_views.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
