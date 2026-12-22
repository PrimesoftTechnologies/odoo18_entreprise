# -*- coding: utf-8 -*-
{
    'name': 'POS Discount Hamshire',
    'version': '18.0.1.0.1',
    'summary': 'POS discount popup: fixed amount on all order lines',
    'category': 'Point of Sale',
    'author': 'Hamshire',
    'depends': ['point_of_sale'],
    'data': [],
    'assets': {
        'point_of_sale._assets_pos': [
            'pos_discount_hamshire/static/src/app/popup/*',
            'pos_discount_hamshire/static/src/app/screens/*',
        ],
    },
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
