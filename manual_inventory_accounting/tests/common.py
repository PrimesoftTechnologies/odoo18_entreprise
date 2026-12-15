from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import Form


class MiaCommon(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.groups_id |= (
            cls.env.ref('stock.group_stock_manager')
            | cls.env.ref('manual_inventory_accounting.group_mia_manager')
            | cls.env.ref('stock.group_stock_multi_locations')
        )
        cls.company = cls.company_data['company']
        cls.currency = cls.company.currency_id
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1)
        cls.stock_loc = cls.warehouse.lot_stock_id
        cls.supplier_loc = cls.env.ref('stock.stock_location_suppliers')
        cls.customer_loc = cls.env.ref('stock.stock_location_customers')
        cls.consume_loc = cls.env['stock.location'].create({
            'name': 'Fuel Consumption', 'usage': 'inventory', 'company_id': cls.company.id,
        })
        cls.shelf_loc = cls.env['stock.location'].create({
            'name': 'Shelf', 'usage': 'internal', 'location_id': cls.stock_loc.id, 'company_id': cls.company.id,
        })
        cls.in_type = cls.warehouse.in_type_id
        cls.out_type = cls.warehouse.out_type_id
        cls.int_type = cls.warehouse.int_type_id
        cls.consume_type = cls.int_type.copy({
            'name': 'Consumption', 'sequence_code': 'CONS',
            'default_location_src_id': cls.stock_loc.id, 'default_location_dest_id': cls.consume_loc.id,
        })

        cls.accounts = cls._create_accounts(cls.company)
        acc = cls.accounts
        cls.journal = cls.env['account.journal'].create({
            'name': 'Inventory Valuation', 'code': 'INVM', 'type': 'general', 'company_id': cls.company.id,
        })
        cls.categ_avco = cls._create_manual_category('Fuel (AVCO)', 'average', cls.company, acc, cls.journal)
        cls.categ_fifo = cls._create_manual_category('Spares (FIFO)', 'fifo', cls.company, acc, cls.journal)
        cls.categ_std = cls._create_manual_category('Supplies (Standard)', 'standard', cls.company, acc, cls.journal)
        cls.categ_auto = cls.env['product.category'].create({
            'name': 'Automated', 'property_valuation': 'real_time', 'property_cost_method': 'fifo',
            'property_stock_valuation_account_id': acc['auto_val'].id,
            'property_stock_account_input_categ_id': acc['stock_in'].id,
            'property_stock_account_output_categ_id': acc['stock_out'].id,
            'property_stock_journal': cls.journal.id,
        })
        cls.diesel = cls._create_mia_product('Diesel', cls.categ_avco, 3000.0)
        cls.petrol = cls._create_mia_product('Petrol', cls.categ_avco, 2800.0)
        cls.spare = cls._create_mia_product('Spare Part', cls.categ_fifo, 0.0)
        cls.paper = cls._create_mia_product('Paper', cls.categ_std, 3000.0)
        cls.auto_product = cls._create_mia_product('Automated Item', cls.categ_auto, 100.0)

        cls.purpose_generator = cls.env['mia.consumption.purpose'].create({
            'name': 'Generator', 'code': 'GEN', 'account_id': acc['gen_fuel'].id})
        cls.purpose_vehicle = cls.env['mia.consumption.purpose'].create({
            'name': 'Vehicle', 'code': 'VEH', 'account_id': acc['veh_fuel'].id})
        cls.partner = cls.env['res.partner'].create({'name': 'Fuel Supplier'})
        cls.customer = cls.env['res.partner'].create({'name': 'Customer'})

    # ------------------------------------------------------------------------------------------
    @classmethod
    def _create_accounts(cls, company, suffix=''):
        Account = cls.env['account.account'].with_company(company)

        def make(code, name, account_type, reconcile=False):
            return Account.create({'code': 'MIA' + code + suffix, 'name': name + suffix, 'account_type': account_type,
                                   'reconcile': reconcile, 'company_ids': [Command.set(company.ids)]})
        return {
            'valuation': make('130100', 'Inventory Valuation', 'asset_current'),
            'auto_val': make('130200', 'Automated Inventory', 'asset_current'),
            'stock_in': make('210900', 'Stock Interim (Received)', 'liability_current', True),
            'stock_out': make('130900', 'Stock Interim (Delivered)', 'asset_current', True),
            'cogs': make('500100', 'Cost of Goods Sold', 'expense_direct_cost'),
            'consumption': make('610000', 'Consumables Expense', 'expense'),
            'gen_fuel': make('610100', 'Generator Fuel Expense', 'expense'),
            'veh_fuel': make('610200', 'Vehicle Fuel Expense', 'expense'),
            'other_exp': make('610900', 'Other Operating Expense', 'expense'),
            'scrap': make('620000', 'Scrap Expense', 'expense'),
            'loss': make('630000', 'Inventory Adjustment Loss', 'expense'),
            'gain': make('710000', 'Inventory Adjustment Gain', 'income_other'),
            'shelf_val': make('130300', 'Shelf Inventory (Consignment)', 'asset_current'),
        }

    @classmethod
    def _create_manual_category(cls, name, cost_method, company, acc, journal):
        categ = cls.env['product.category'].with_company(company).create({
            'name': name, 'property_valuation': 'manual_periodic', 'property_cost_method': cost_method,
        })
        categ.with_company(company).write(cls._category_accounts(acc, journal))
        return categ

    @classmethod
    def _category_accounts(cls, acc, journal):
        return {
            'property_stock_valuation_account_id': acc['valuation'].id,
            'property_stock_account_input_categ_id': acc['stock_in'].id,
            'property_stock_account_output_categ_id': acc['stock_out'].id,
            'property_account_expense_categ_id': acc['cogs'].id,
            'mia_journal_id': journal.id,
            'mia_consumption_account_id': acc['consumption'].id,
            'mia_scrap_account_id': acc['scrap'].id,
            'mia_gain_account_id': acc['gain'].id,
            'mia_loss_account_id': acc['loss'].id,
        }

    @classmethod
    def _create_mia_product(cls, name, categ, cost):
        return cls.env['product.product'].create({
            'name': name, 'type': 'consu', 'is_storable': True, 'categ_id': categ.id, 'standard_price': cost,
        })

    # ------------------------------------------------------------------------------------------
    def _transfer(self, ptype, src, dst, lines, purpose=None, partner=None, done_qty=None):
        """Create and validate a picking. lines = [(product, qty, price_unit)]."""
        picking = self.env['stock.picking'].create({
            'picking_type_id': ptype.id,
            'location_id': src.id,
            'location_dest_id': dst.id,
            'partner_id': partner.id if partner else False,
            'mia_purpose_id': purpose.id if purpose else False,
            'move_ids': [Command.create({
                'name': product.name, 'product_id': product.id, 'product_uom_qty': qty,
                'product_uom': product.uom_id.id, 'price_unit': price or 0.0,
                'location_id': src.id, 'location_dest_id': dst.id,
            }) for product, qty, price in lines],
        })
        picking.action_confirm()
        picking.action_assign()
        for move in picking.move_ids:
            qty = done_qty.get(move.product_id, move.product_uom_qty) if done_qty else move.product_uom_qty
            move.quantity = qty
            move.picked = True
        res = picking.button_validate()
        if isinstance(res, dict) and res.get('res_model') == 'stock.backorder.confirmation':
            Form(self.env[res['res_model']].with_context(res['context'])).save().process()
        self.assertEqual(picking.state, 'done')
        return picking

    def _receipt(self, lines, partner=None, **kw):
        return self._transfer(self.in_type, self.supplier_loc, self.stock_loc, lines, partner=partner or self.partner, **kw)

    def _consume(self, lines, purpose=None):
        return self._transfer(self.consume_type, self.stock_loc, self.consume_loc,
                              [(p, q, 0) for p, q in lines], purpose=purpose)

    def _deliver(self, lines):
        return self._transfer(self.out_type, self.stock_loc, self.customer_loc,
                              [(p, q, 0) for p, q in lines], partner=self.customer)

    def _return(self, picking, quantities):
        wizard = Form(self.env['stock.return.picking'].with_context(
            active_ids=picking.ids, active_id=picking.id, active_model='stock.picking')).save()
        for line in wizard.product_return_moves:
            line.quantity = quantities.get(line.product_id, 0.0)
        action = wizard.action_create_returns()
        ret = self.env['stock.picking'].browse(action['res_id'])
        for move in ret.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        ret.button_validate()
        self.assertEqual(ret.state, 'done')
        return ret

    def _open_wizard(self, record):
        action = record.action_mia_create_journal_entry() if record._name != 'mia.stock.event' \
            else record.action_create_journal_entry()
        self.assertEqual(action['res_model'], 'mia.accounting.wizard')
        return self.env['mia.accounting.wizard'].browse(action['res_id'])

    def _post_entry(self, record):
        wizard = self._open_wizard(record)
        action = wizard.action_create_post()
        return self.env['account.move'].browse(action['res_id'])

    def assertEntry(self, move, expected):
        """expected = [(account, debit, credit)] (order-insensitive)."""
        got = sorted((l.account_id.id, l.debit, l.credit) for l in move.line_ids)
        want = sorted((a.id, d, c) for a, d, c in expected)
        self.assertEqual(got, want)
