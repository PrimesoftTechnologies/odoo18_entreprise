from odoo import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestHelperExport(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if 'sale_helper_ids' not in cls.env['sale.order']._fields:
            cls.skipTest(cls, 'helper_sales is not installed')
        cls.helpers = cls.env['sale.helper'].create([{'name': n} for n in ('HG Ann', 'HG Ben', 'HG Cat')])
        cls.drivers = cls.env['sale.driver'].create([{'name': n} for n in ('HG Dan', 'HG Eve')])
        partner = cls.env['res.partner'].create({'name': 'HG Export Customer', 'vat': '123456789'})
        products = cls.env['product.product'].create([{'name': 'HG P1'}, {'name': 'HG P2'}])
        common = {
            'partner_id': partner.id,
            'car_id': cls.env['sale.car'].create({'name': 'HG Car'}).id,
            'region_id': cls.env['sale.region'].create({'name': 'HG Region'}).id,
            'business_model_id': cls.env['sale.business.model'].create({'name': 'HG', 'code': 'HGX'}).id,
        }
        cls.orders = cls.env['sale.order'].create([
            {**common, 'sale_helper_ids': [Command.set(cls.helpers.ids)],
             'driver_ids': [Command.set(cls.drivers[:1].ids)],
             'order_line': [Command.create({'product_id': p.id}) for p in products]},
            {**common, 'sale_helper_ids': [Command.set(cls.helpers[:1].ids)],
             'driver_ids': [Command.set(cls.drivers[1:].ids)]},
            {**common, 'sale_helper_ids': False, 'driver_ids': False},
        ])
        # helper_sales now allows one driver per order; orders saved before that rule can still
        # have several, which is what the driver export has to handle.
        cls.env.cr.execute(
            "INSERT INTO sale_order_sale_driver_rel (order_id, driver_id) VALUES (%s, %s)",
            [cls.orders[0].id, cls.drivers[1].id])
        cls.orders.invalidate_recordset(['driver_ids'])

    def _export(self, *columns):
        return self.orders.with_context(import_compat=False).export_data(list(columns))['datas']

    def test_helpers_in_one_cell(self):
        names = self.orders.mapped('name')
        for column in ('sale_helper_ids/display_name', 'sale_helper_ids/name', 'sale_helper_ids'):
            self.assertEqual(self._export('name', column, 'partner_id/name'), [
                [names[0], 'HG Ann,HG Ben,HG Cat', 'HG Export Customer'],
                [names[1], 'HG Ann', 'HG Export Customer'],
                [names[2], '', 'HG Export Customer'],
            ])

    def test_helpers_only_column(self):
        self.assertEqual(
            self._export('sale_helper_ids/display_name'),
            [['HG Ann,HG Ben,HG Cat'], ['HG Ann'], ['']])

    def test_with_order_lines(self):
        """Order lines still get their own rows; helpers stay on the order's first row."""
        names = self.orders.mapped('name')
        self.assertEqual(
            self._export('order_line/product_id/name', 'sale_helper_ids/display_name', 'name'), [
                ['HG P1', 'HG Ann,HG Ben,HG Cat', names[0]],
                ['HG P2', '', ''],
                ['', 'HG Ann', names[1]],
                ['', '', names[2]],
            ])

    def test_drivers_in_one_cell(self):
        names = self.orders.mapped('name')
        for column in ('driver_ids/display_name', 'driver_ids/name', 'driver_ids'):
            self.assertEqual(self._export('name', column), [
                [names[0], 'HG Dan,HG Eve'],
                [names[1], 'HG Eve'],
                [names[2], ''],
            ])

    def test_helpers_and_drivers_with_order_lines(self):
        """Both columns together, in any order, next to order lines and another column."""
        names = self.orders.mapped('name')
        self.assertEqual(
            self._export('driver_ids', 'name', 'order_line/product_id/name',
                         'sale_helper_ids/display_name', 'partner_id/name'), [
                ['HG Dan,HG Eve', names[0], 'HG P1', 'HG Ann,HG Ben,HG Cat', 'HG Export Customer'],
                ['', '', 'HG P2', '', ''],
                ['HG Eve', names[1], '', 'HG Ann', 'HG Export Customer'],
                ['', names[2], '', '', 'HG Export Customer'],
            ])

    def test_other_driver_columns_unchanged(self):
        """Other driver columns (e.g. Phone) keep standard Odoo behaviour."""
        self.drivers.write({'phone': '0700'})
        rows = self._export('name', 'driver_ids/phone')
        self.assertEqual(rows[:2], [[self.orders[0].name, '0700'], ['', '0700']])
