{
    'name': 'Hillgroup Extended',
    'version': '18.0.1.2.0',
    'summary': 'Customer-specific product prices on quotations and sales orders',
    'description': """
Hillgroup Extended
==================
* Customer form, Sales & Purchase tab: a "Customer-Specific Pricing" toggle.
* When enabled, an editable list of products with their selling price for that customer
  (one line per product and company, in the currency of your choice).
* Quotations / sales orders use the customer's price for those products and fall back
  to the customer's pricelist for every other product.
* Sales order export (Excel / CSV): all helpers and all drivers of an order (``helper_sales``
  module) are written in one comma-separated cell each, instead of one row per person.
""",
    'category': 'Sales/Sales',
    'license': 'LGPL-3',
    'depends': ['sale'],
    'data': [
        'security/ir.model.access.csv',
        'security/security.xml',
        'views/res_partner_views.xml',
    ],
    'installable': True,
    'application': False,
}
