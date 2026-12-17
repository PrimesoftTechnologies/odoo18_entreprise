from psycopg2 import IntegrityError

from odoo import Command, fields
from odoo.exceptions import ValidationError
from odoo.tests import Form, TransactionCase, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestCustomerPricing(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.groups_id += (
            cls.env.ref('product.group_product_pricelist')
            + cls.env.ref('sales_team.group_sale_manager')
        )
        cls.company = cls.env.company
        cls.currency = cls.company.currency_id
        cls.product_a = cls.env['product.product'].create({'name': 'HG Product A', 'list_price': 100.0})
        cls.product_b = cls.env['product.product'].create({'name': 'HG Product B', 'list_price': 50.0})
        # Customer pricelist: 10% off everything.
        cls.pricelist = cls.env['product.pricelist'].create({
            'name': 'HG 10% off',
            'currency_id': cls.currency.id,
            'company_id': cls.company.id,
            'item_ids': [Command.create({
                'applied_on': '3_global', 'compute_price': 'percentage', 'percent_price': 10.0,
            })],
        })
        cls.customer = cls.env['res.partner'].create({
            'name': 'HG Customer',
            'is_company': True,
            'property_product_pricelist': cls.pricelist.id,
            'customer_product_price_ids': [Command.create({
                'product_id': cls.product_a.id, 'price': 70.0, 'company_id': cls.company.id,
            })],
        })

    def _order(self, partner=None, products=None, **vals):
        partner = partner or self.customer
        products = products or (self.product_a + self.product_b)
        return self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': [Command.create({'product_id': p.id, 'product_uom_qty': 1}) for p in products],
            **vals,
        })

    def _line(self, order, product):
        return order.order_line.filtered(lambda l: l.product_id == product)

    def test_disabled_uses_standard_pricelist(self):
        order = self._order()
        self.assertEqual(self._line(order, self.product_a).price_unit, 90.0)
        self.assertEqual(self._line(order, self.product_b).price_unit, 45.0)

    def test_enabled_uses_customer_price_and_falls_back(self):
        self.customer.customer_specific_pricing = True
        order = self._order()
        line_a, line_b = self._line(order, self.product_a), self._line(order, self.product_b)
        self.assertEqual(line_a.price_unit, 70.0)
        self.assertEqual(line_a.discount, 0.0)
        self.assertFalse(line_a.pricelist_item_id)
        self.assertEqual(line_b.price_unit, 45.0, "Product without custom price uses the pricelist")
        self.assertEqual(order.amount_untaxed, 115.0)

    def test_pricelist_discount_not_applied_on_customer_price(self):
        """With 'discount shown' pricelists, the custom price must not get the pricelist discount."""
        self.env.user.groups_id += self.env.ref('sale.group_discount_per_so_line')
        self.customer.customer_specific_pricing = True
        order = self._order()
        line_a, line_b = self._line(order, self.product_a), self._line(order, self.product_b)
        self.assertEqual((line_a.price_unit, line_a.discount), (70.0, 0.0))
        self.assertEqual((line_b.price_unit, line_b.discount), (50.0, 10.0))

    def test_no_pricelist_falls_back_to_sales_price(self):
        self.customer.customer_specific_pricing = True
        order = self._order()
        order.pricelist_id = False
        order.action_update_prices()
        self.assertEqual(self._line(order, self.product_a).price_unit, 70.0)
        self.assertEqual(self._line(order, self.product_b).price_unit, 50.0)

    def test_contact_uses_parent_customer_prices(self):
        self.customer.customer_specific_pricing = True
        contact = self.env['res.partner'].create({'name': 'HG Buyer', 'parent_id': self.customer.id})
        order = self._order(partner=contact)
        self.assertEqual(self._line(order, self.product_a).price_unit, 70.0)

    def test_quotation_form_onchange(self):
        """Interactive flow: pick the customer, then add the product on the quotation form."""
        if 'business_model_id' in self.env['sale.order']._fields:
            self.skipTest('helper_sales adds required fields that this generic form test does not fill')
        self.customer.customer_specific_pricing = True
        with Form(self.env['sale.order']) as so:
            so.partner_id = self.customer
            with so.order_line.new() as line:
                line.product_id = self.product_a
                self.assertEqual(line.price_unit, 70.0)
                line.product_uom_qty = 5
                self.assertEqual(line.price_unit, 70.0)
            with so.order_line.new() as line:
                line.product_id = self.product_b
                self.assertEqual(line.price_unit, 45.0)
        order = so.save()
        self.assertEqual(order.amount_untaxed, 5 * 70.0 + 45.0)
        order.action_confirm()
        self.assertEqual(order.state, 'sale')
        self.assertEqual(self._line(order, self.product_a).price_unit, 70.0)

    def test_manual_price_kept_and_update_prices(self):
        self.customer.customer_specific_pricing = True
        order = self._order(products=self.product_a)
        line = order.order_line
        line.price_unit = 65.0
        line.product_uom_qty = 3
        self.assertEqual(line.price_unit, 65.0, "Manually edited price is preserved")
        self.customer.customer_product_price_ids.price = 60.0
        order.action_update_prices()
        self.assertEqual(line.price_unit, 60.0)
        # Switching the feature off and updating prices goes back to the pricelist.
        self.customer.customer_specific_pricing = False
        order.action_update_prices()
        self.assertEqual(line.price_unit, 90.0)

    def test_uom_conversion(self):
        self.customer.customer_specific_pricing = True
        dozen = self.env.ref('uom.product_uom_dozen')
        order = self._order(products=self.product_a)
        order.order_line.product_uom = dozen
        self.assertAlmostEqual(order.order_line.price_unit, 70.0 * 12)

    def test_currency_conversion(self):
        self.customer.customer_specific_pricing = True
        other_currency = self.env['res.currency'].create({
            'name': 'HGX', 'symbol': 'X', 'rounding': 0.01,
            'rate_ids': [Command.create({
                'name': fields.Date.to_date('2000-01-01'), 'rate': 2.0, 'company_id': self.company.id,
            })],
        })
        pricelist_other = self.env['product.pricelist'].create({
            'name': 'HG HGX', 'currency_id': other_currency.id, 'company_id': self.company.id,
        })
        order = self._order(pricelist_id=pricelist_other.id)
        self.assertEqual(order.currency_id, other_currency)
        self.assertAlmostEqual(self._line(order, self.product_a).price_unit, 140.0)
        # A price defined directly in the order currency is used as is.
        self.customer.customer_product_price_ids.write({'price': 150.0, 'currency_id': other_currency.id})
        order.action_update_prices()
        self.assertAlmostEqual(self._line(order, self.product_a).price_unit, 150.0)

    def test_multi_company(self):
        self.customer.customer_specific_pricing = True
        company_b = self.env['res.company'].create({'name': 'HG Company B'})
        self.env.user.company_ids += company_b
        self.customer.customer_product_price_ids.company_id = company_b
        order = self._order(products=self.product_a)
        self.assertEqual(order.company_id, self.company)
        self.assertEqual(order.order_line.price_unit, 90.0, "Price of another company is ignored")
        order_b = self.env['sale.order'].with_company(company_b).create({
            'partner_id': self.customer.id,
            'pricelist_id': False,
            'order_line': [Command.create({'product_id': self.product_a.id})],
        })
        self.assertEqual(order_b.company_id, company_b)
        self.assertEqual(order_b.order_line.price_unit, 70.0)
        # Users only see the prices of their allowed companies.
        salesman = self.env['res.users'].create({
            'name': 'HG Salesman A', 'login': 'hg_salesman_a',
            'company_id': self.company.id, 'company_ids': [Command.set(self.company.ids)],
            'groups_id': [Command.set([self.env.ref('sales_team.group_sale_salesman').id])],
        })
        self.assertFalse(self.customer.with_user(salesman).customer_product_price_ids)
        # ...and a salesman of company A still gets company A's pricing on their orders.
        order_a = self.env['sale.order'].with_user(salesman).create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({'product_id': self.product_a.id})],
        })
        self.assertEqual(order_a.order_line.price_unit, 90.0)

    def test_no_duplicate_product(self):
        with mute_logger('odoo.sql_db'), self.assertRaises(IntegrityError), self.cr.savepoint():
            self.customer.write({'customer_product_price_ids': [Command.create({
                'product_id': self.product_a.id, 'price': 10.0, 'company_id': self.company.id,
            })]})
        # Same product for another company is allowed.
        company_b = self.env['res.company'].create({'name': 'HG Company B2'})
        self.customer.write({'customer_product_price_ids': [Command.create({
            'product_id': self.product_a.id, 'price': 10.0, 'company_id': company_b.id,
        })]})
        self.assertEqual(len(self.customer.customer_product_price_ids), 2)

    def test_negative_price_rejected(self):
        with self.assertRaises(ValidationError):
            self.customer.customer_product_price_ids.price = -1.0

    def test_salesman_can_manage_and_sell(self):
        salesman = self.env['res.users'].create({
            'name': 'HG Salesman', 'login': 'hg_salesman',
            'groups_id': [Command.set([
                self.env.ref('sales_team.group_sale_salesman').id,
                self.env.ref('base.group_partner_manager').id,
            ])],
        })
        customer = self.customer.with_user(salesman)
        customer.write({
            'customer_specific_pricing': True,
            'customer_product_price_ids': [Command.create({'product_id': self.product_b.id, 'price': 40.0})],
        })
        order = self.env['sale.order'].with_user(salesman).create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({'product_id': p.id}) for p in self.product_a + self.product_b],
        })
        self.assertEqual(self._line(order, self.product_a).price_unit, 70.0)
        self.assertEqual(self._line(order, self.product_b).price_unit, 40.0)
