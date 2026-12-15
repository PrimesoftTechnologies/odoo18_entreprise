from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from .common import MiaCommon


@tagged('post_install', '-at_install', 'mia')
class TestManualInventoryAccounting(MiaCommon):

    # ---------------------------------------------------------------- GRN
    def test_01_manual_grn_button_and_defaults(self):
        picking = self._receipt([(self.diesel, 100, 3000)])
        self.assertTrue(picking.mia_can_create_entry, "Button must be shown for an eligible validated GRN")
        self.assertEqual(picking.mia_accounting_status, 'not_accounted')
        arch = self.env['stock.picking'].get_views([(False, 'form')])['views']['form']['arch']
        self.assertIn('action_mia_create_journal_entry', arch)

        wizard = self._open_wizard(picking)
        line = wizard.line_ids
        self.assertEqual(len(line), 1)
        self.assertEqual(line.operation_type, 'receipt')
        self.assertEqual(line.amount, 300000)
        self.assertEqual(line.debit_account_id, self.accounts['valuation'])
        self.assertEqual(line.credit_account_id, self.accounts['stock_in'])
        self.assertEqual(wizard.journal_id, self.journal)
        self.assertEqual(wizard.partner_id, self.partner)
        self.assertEqual(wizard.total_debit, wizard.total_credit)

        move = self.env['account.move'].browse(wizard.action_create_post()['res_id'])
        self.assertEqual(move.state, 'posted')
        self.assertTrue(move.mia_is_inventory_entry)
        self.assertEntry(move, [(self.accounts['valuation'], 300000, 0), (self.accounts['stock_in'], 0, 300000)])
        self.assertEqual(move.mia_picking_ids, picking)
        self.assertEqual(move.mia_svl_ids, picking.move_ids.stock_valuation_layer_ids)
        self.assertEqual(picking.mia_accounting_status, 'posted')
        self.assertFalse(picking.mia_can_create_entry, "Create button replaced by View Journal Entry")
        self.assertEqual(picking.mia_account_move_count, 1)
        self.assertEqual(picking.action_mia_view_journal_entries()['res_id'], move.id)
        event = picking.mia_event_ids
        self.assertEqual(event.state, 'posted')
        self.assertEqual(event.debit_account_id, self.accounts['valuation'])
        self.assertEqual(event.accounted_amount, 300000)

    def test_02_automated_grn_no_button(self):
        picking = self._receipt([(self.auto_product, 10, 100)])
        self.assertFalse(picking.mia_event_ids)
        self.assertFalse(picking.mia_can_create_entry)
        self.assertEqual(picking.mia_accounting_status, 'not_applicable')
        # Odoo itself posted the automated entry
        self.assertTrue(picking.move_ids.stock_valuation_layer_ids.account_move_id)

    def test_03_unvalidated_operation_no_button(self):
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.in_type.id, 'location_id': self.supplier_loc.id,
            'location_dest_id': self.stock_loc.id,
            'move_ids': [Command.create({'name': 'x', 'product_id': self.diesel.id, 'product_uom_qty': 5,
                                         'location_id': self.supplier_loc.id, 'location_dest_id': self.stock_loc.id})],
        })
        picking.action_confirm()
        self.assertFalse(picking.mia_can_create_entry)
        with self.assertRaises(UserError):
            picking.action_mia_create_journal_entry()

    # ---------------------------------------------------------------- consumption
    def test_04_generator_consumption(self):
        self._receipt([(self.diesel, 100, 3000)])
        picking = self._consume([(self.diesel, 50)], purpose=self.purpose_generator)
        self.assertTrue(picking.mia_can_create_entry)
        wizard = self._open_wizard(picking)
        self.assertEqual(wizard.purpose_id, self.purpose_generator)
        self.assertEqual(wizard.line_ids.operation_type, 'consumption')
        self.assertEqual(wizard.line_ids.debit_account_id, self.accounts['gen_fuel'])
        self.assertEqual(wizard.line_ids.credit_account_id, self.accounts['valuation'])
        move = self.env['account.move'].browse(wizard.action_create_post()['res_id'])
        self.assertEntry(move, [(self.accounts['gen_fuel'], 150000, 0), (self.accounts['valuation'], 0, 150000)])

    def test_05_vehicle_consumption(self):
        self._receipt([(self.diesel, 100, 3000)])
        picking = self._consume([(self.diesel, 30)], purpose=self.purpose_vehicle)
        move = self._post_entry(picking)
        self.assertEntry(move, [(self.accounts['veh_fuel'], 90000, 0), (self.accounts['valuation'], 0, 90000)])

    def test_06_consumption_without_purpose_uses_category_default(self):
        self._receipt([(self.diesel, 10, 3000)])
        picking = self._consume([(self.diesel, 10)])
        wizard = self._open_wizard(picking)
        self.assertEqual(wizard.line_ids.debit_account_id, self.accounts['consumption'])

    def test_07_purpose_category_override(self):
        self.purpose_generator.account_line_ids = [Command.create({
            'categ_id': self.categ_avco.id, 'account_id': self.accounts['other_exp'].id,
            'company_id': self.company.id})]
        self._receipt([(self.diesel, 10, 3000)])
        wizard = self._open_wizard(self._consume([(self.diesel, 10)], purpose=self.purpose_generator))
        self.assertEqual(wizard.line_ids.debit_account_id, self.accounts['other_exp'])

    def test_08_change_debit_account_preserved(self):
        self._receipt([(self.diesel, 100, 3000)])
        picking = self._consume([(self.diesel, 50)], purpose=self.purpose_generator)
        wizard = self._open_wizard(picking)
        with Form(wizard) as form:
            with form.line_ids.edit(0) as line:
                line.debit_account_id = self.accounts['veh_fuel']
            # recalculation: changing the purpose must not overwrite the user's choice
            form.purpose_id = self.purpose_vehicle
            form.purpose_id = self.purpose_generator
            self.assertEqual(form.line_ids.edit(0).debit_account_id, self.accounts['veh_fuel'])
        move = self.env['account.move'].browse(wizard.action_create_draft()['res_id'])
        self.assertEqual(move.state, 'draft')
        self.assertEntry(move, [(self.accounts['veh_fuel'], 150000, 0), (self.accounts['valuation'], 0, 150000)])
        log = self.env['mia.audit.log'].search([('account_move_id', '=', move.id), ('action', '=', 'account_change')])
        self.assertEqual(len(log), 1)
        self.assertIn('Generator Fuel', log.old_value)
        self.assertIn('Vehicle Fuel', log.new_value)

    def test_09_change_credit_account_preserved(self):
        self._receipt([(self.diesel, 10, 3000)])
        wizard = self._open_wizard(self._consume([(self.diesel, 10)], purpose=self.purpose_generator))
        with Form(wizard) as form:
            with form.line_ids.edit(0) as line:
                line.credit_account_id = self.accounts['shelf_val']
            form.purpose_id = self.purpose_vehicle
        line = wizard.line_ids
        self.assertEqual(line.credit_account_id, self.accounts['shelf_val'], "user credit choice kept")
        self.assertEqual(line.debit_account_id, self.accounts['veh_fuel'], "untouched default follows the purpose")
        move = self.env['account.move'].browse(wizard.action_create_post()['res_id'])
        self.assertEntry(move, [(self.accounts['veh_fuel'], 30000, 0), (self.accounts['shelf_val'], 0, 30000)])
        self.assertEqual(picking_event := line.event_id, move.line_ids.mia_event_id)
        self.assertEqual(picking_event.purpose_id, self.purpose_vehicle)

    # ---------------------------------------------------------------- costing methods
    def test_10_standard_cost_consumption(self):
        self._receipt([(self.paper, 10, 3500)])  # standard: valued at 3,000 regardless of price
        picking = self._consume([(self.paper, 4)])
        self.paper.standard_price = 3200  # later change must not alter the historical valuation
        wizard = self._open_wizard(picking)
        self.assertEqual(wizard.line_ids.amount, 12000)
        self.assertEqual(wizard.line_ids.cost_method, 'standard')
        picking2 = self._consume([(self.paper, 1)])
        self.assertEqual(self._open_wizard(picking2).line_ids.amount, 3200)
        reval = self.env['mia.stock.event'].search([('product_id', '=', self.paper.id),
                                                     ('operation_type', '=', 'revaluation')])
        self.assertEqual(reval.signed_value, 6 * 200, "revaluation of the 6 units left")

    def test_11_avco_consumption(self):
        self._receipt([(self.diesel, 100, 3000)])
        self._receipt([(self.diesel, 100, 3500)])
        picking = self._consume([(self.diesel, 50)])
        wizard = self._open_wizard(picking)
        self.assertEqual(wizard.line_ids.amount, 162500)
        self.assertEqual(wizard.line_ids.unit_cost, 3250)

    def test_12_fifo_consumption_multiple_layers(self):
        self._receipt([(self.spare, 100, 3000)])
        self._receipt([(self.spare, 50, 3500)])
        picking = self._consume([(self.spare, 120)])
        svl = picking.move_ids.stock_valuation_layer_ids
        self.assertEqual(svl.value, -370000)
        wizard = self._open_wizard(picking)
        self.assertEqual(wizard.line_ids.amount, 370000)
        move = self.env['account.move'].browse(wizard.action_create_post()['res_id'])
        self.assertEntry(move, [(self.accounts['consumption'], 370000, 0), (self.accounts['valuation'], 0, 370000)])

    # ---------------------------------------------------------------- adjustments & scrap
    def _apply_inventory(self, product, qty):
        quant = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': product.id, 'location_id': self.stock_loc.id, 'inventory_quantity': qty})
        quant.action_apply_inventory()
        return self.env['stock.move'].search([('product_id', '=', product.id), ('is_inventory', '=', True)],
                                             order='id desc', limit=1)

    def test_13_inventory_adjustments(self):
        self._receipt([(self.diesel, 100, 1000)])
        dec = self._apply_inventory(self.diesel, 50)
        move_dec = self._post_entry(dec.mia_event_ids)
        self.assertEqual(dec.mia_event_ids.operation_type, 'adjustment_out')
        self.assertEntry(move_dec, [(self.accounts['loss'], 50000, 0), (self.accounts['valuation'], 0, 50000)])
        inc = self._apply_inventory(self.diesel, 100)
        self.assertEqual(inc.mia_event_ids.operation_type, 'adjustment_in')
        move_inc = self._post_entry(inc.mia_event_ids)
        self.assertEntry(move_inc, [(self.accounts['valuation'], 50000, 0), (self.accounts['gain'], 0, 50000)])

    def test_14_scrap(self):
        self._receipt([(self.spare, 10, 2000)])
        scrap = self.env['stock.scrap'].create({
            'product_id': self.spare.id, 'scrap_qty': 3, 'location_id': self.stock_loc.id,
            'company_id': self.company.id})
        scrap.action_validate()
        self.assertTrue(scrap.mia_can_create_entry)
        self.assertEqual(scrap.mia_event_ids.operation_type, 'scrap')
        move = self._post_entry(scrap)
        self.assertEntry(move, [(self.accounts['scrap'], 6000, 0), (self.accounts['valuation'], 0, 6000)])
        self.assertEqual(scrap.mia_accounting_status, 'posted')

    # ---------------------------------------------------------------- returns & deliveries
    def test_15_supplier_return(self):
        grn = self._receipt([(self.spare, 100, 3000)])
        grn_move = self._post_entry(grn)
        ret = self._return(grn, {self.spare: 20})
        event = ret.mia_event_ids
        self.assertEqual(event.operation_type, 'supplier_return')
        self.assertEqual(event.origin_event_id, grn.mia_event_ids)
        wizard = self._open_wizard(ret)
        self.assertIn(grn_move.name, wizard.ref)
        line = wizard.line_ids
        self.assertEqual((line.debit_account_id, line.credit_account_id),
                         (self.accounts['stock_in'], self.accounts['valuation']))
        move = self.env['account.move'].browse(wizard.action_create_post()['res_id'])
        self.assertEntry(move, [(self.accounts['stock_in'], 60000, 0), (self.accounts['valuation'], 0, 60000)])
        self.assertEqual(grn_move.state, 'posted', "original entry preserved")

    def test_16_customer_delivery_and_return(self):
        self._receipt([(self.diesel, 10, 3000)])
        delivery = self._deliver([(self.diesel, 4)])
        wizard = self._open_wizard(delivery)
        self.assertEqual(wizard.line_ids.operation_type, 'delivery')
        self.assertEqual(wizard.line_ids.debit_account_id, self.accounts['cogs'])
        wizard.line_ids.debit_account_id = self.accounts['stock_out']  # user prefers the interim account
        wizard.action_create_post()
        ret = self._return(delivery, {self.diesel: 1})
        wizard = self._open_wizard(ret)
        self.assertEqual(wizard.line_ids.operation_type, 'customer_return')
        self.assertEqual(wizard.line_ids.debit_account_id, self.accounts['valuation'])
        self.assertEqual(wizard.line_ids.credit_account_id, self.accounts['stock_out'],
                         "return mirrors the accounts actually used on the original delivery")
        self.assertEqual(wizard.line_ids.amount, 3000)

    def test_17_consumption_return(self):
        self._receipt([(self.diesel, 10, 3000)])
        cons = self._consume([(self.diesel, 5)], purpose=self.purpose_generator)
        self._post_entry(cons)
        ret = self._return(cons, {self.diesel: 2})
        self.assertEqual(ret.mia_event_ids.operation_type, 'consumption_return')
        wizard = self._open_wizard(ret)
        self.assertEqual((wizard.line_ids.debit_account_id, wizard.line_ids.credit_account_id),
                         (self.accounts['valuation'], self.accounts['gen_fuel']))

    # ---------------------------------------------------------------- internal transfers
    def test_18_internal_transfer_no_entry(self):
        self._receipt([(self.diesel, 10, 3000)])
        picking = self._transfer(self.int_type, self.stock_loc, self.shelf_loc, [(self.diesel, 5, 0)])
        self.assertFalse(picking.mia_event_ids)
        self.assertFalse(picking.mia_can_create_entry)
        self.assertEqual(picking.mia_accounting_status, 'not_applicable')

    def test_19_internal_transfer_with_location_account(self):
        self.shelf_loc.mia_valuation_account_id = self.accounts['shelf_val']
        self._receipt([(self.diesel, 10, 3000)])
        picking = self._transfer(self.int_type, self.stock_loc, self.shelf_loc, [(self.diesel, 5, 0)])
        event = picking.mia_event_ids
        self.assertEqual(event.operation_type, 'internal')
        self.assertEqual(event.value, 15000)
        move = self._post_entry(picking)
        self.assertEntry(move, [(self.accounts['shelf_val'], 15000, 0), (self.accounts['valuation'], 0, 15000)])
        # consumption from the shelf credits the shelf account
        cons = self._transfer(self.consume_type, self.shelf_loc, self.consume_loc, [(self.diesel, 1, 0)])
        self.assertEqual(self._open_wizard(cons).line_ids.credit_account_id, self.accounts['shelf_val'])

    # ---------------------------------------------------------------- mixed / multiple
    def test_20_mixed_manual_and_automated(self):
        picking = self._receipt([(self.diesel, 10, 3000), (self.auto_product, 5, 100)])
        auto_entries = picking.move_ids.stock_valuation_layer_ids.account_move_id
        self.assertEqual(len(auto_entries), 1, "Odoo posted the automated product itself")
        wizard = self._open_wizard(picking)
        self.assertEqual(wizard.line_ids.product_id, self.diesel)
        self.assertEqual(wizard.excluded_line_ids.product_id, self.auto_product)
        self.assertIn('Automated', wizard.excluded_line_ids.reason)
        move = self.env['account.move'].browse(wizard.action_create_post()['res_id'])
        self.assertNotIn(self.auto_product, move.line_ids.product_id)
        self.assertEqual(picking.move_ids.stock_valuation_layer_ids.account_move_id, auto_entries,
                         "automated entry untouched, nothing duplicated")

    def test_21_multiple_products_one_picking(self):
        picking = self._receipt([(self.diesel, 100, 3000), (self.petrol, 50, 2800), (self.spare, 10, 500)])
        wizard = self._open_wizard(picking)
        self.assertEqual(len(wizard.line_ids), 3)
        move = self.env['account.move'].browse(wizard.action_create_post()['res_id'])
        self.assertEqual(len(move.line_ids), 6)
        by_product = {p: sum(move.line_ids.filtered(lambda l: l.product_id == p).mapped('debit'))
                      for p in (self.diesel, self.petrol, self.spare)}
        self.assertEqual(by_product, {self.diesel: 300000, self.petrol: 140000, self.spare: 5000})
        self.assertEqual(move.mia_total_debit, move.mia_total_credit)
        self.assertEqual(move.mia_total_debit, 445000)

    def test_22_partial_receipt_backorder(self):
        picking = self._receipt([(self.diesel, 100, 3000)], done_qty={self.diesel: 60})
        backorder = self.env['stock.picking'].search([('backorder_id', '=', picking.id)])
        self.assertEqual(self._open_wizard(picking).line_ids.amount, 180000)
        backorder.move_ids.quantity = 40
        backorder.move_ids.picked = True
        backorder.button_validate()
        self.assertEqual(self._open_wizard(backorder).line_ids.amount, 120000)

    # ---------------------------------------------------------------- controls
    def test_23_duplicate_click(self):
        picking = self._receipt([(self.diesel, 10, 3000)])
        wizard_1 = self._open_wizard(picking)
        wizard_2 = self._open_wizard(picking)  # second tab / double click
        wizard_1.action_create_post()
        with self.assertRaisesRegex(UserError, 'already'):
            wizard_2.action_create_post()
        with self.assertRaisesRegex(UserError, 'already been used'):
            wizard_1.action_create_draft()
        self.assertEqual(picking.mia_account_move_count, 1)
        with self.assertRaises(UserError):
            picking.mia_event_ids.action_create_journal_entry()
        # bypassing the wizard is refused too
        event = picking.mia_event_ids
        with self.assertRaises(ValidationError):
            self.env['account.move'].create({
                'move_type': 'entry', 'journal_id': self.journal.id,
                'line_ids': [
                    Command.create({'account_id': self.accounts['valuation'].id, 'debit': 1, 'mia_event_id': event.id}),
                    Command.create({'account_id': self.accounts['stock_in'].id, 'credit': 1, 'mia_event_id': event.id}),
                ]})

    def test_24_missing_accounts(self):
        categ = self.env['product.category'].create({
            'name': 'No accounts', 'property_valuation': 'manual_periodic', 'property_cost_method': 'average'})
        categ.with_company(self.company).write({
            'property_stock_valuation_account_id': False, 'property_stock_account_input_categ_id': False,
            'property_stock_account_output_categ_id': False, 'property_account_expense_categ_id': False})
        product = self._create_mia_product('Unconfigured', categ, 10)
        picking = self._receipt([(product, 5, 10)])
        wizard = self._open_wizard(picking)
        self.assertFalse(wizard.line_ids.debit_account_id)
        self.assertEqual(wizard.missing_account_count, 1)
        self.assertIn('Unconfigured', wizard.warning_message)
        with self.assertRaisesRegex(UserError, 'Missing debit or credit account for: Unconfigured'):
            wizard.action_create_post()
        # user selects the accounts -> succeeds
        wizard.line_ids.write({'debit_account_id': self.accounts['valuation'].id,
                               'credit_account_id': self.accounts['stock_in'].id})
        wizard.action_create_post()
        self.assertEqual(picking.mia_accounting_status, 'posted')

    def test_25_validation_rules(self):
        picking = self._receipt([(self.diesel, 10, 3000)])
        wizard = self._open_wizard(picking)
        wizard.line_ids.credit_account_id = wizard.line_ids.debit_account_id
        with self.assertRaisesRegex(UserError, 'identical'):
            wizard.action_create_draft()
        wizard.line_ids.credit_account_id = self.accounts['stock_in']
        self.accounts['stock_in'].deprecated = True
        with self.assertRaisesRegex(UserError, 'Deprecated'):
            wizard.action_create_draft()
        self.accounts['stock_in'].deprecated = False
        self.journal.active = False
        with self.assertRaisesRegex(UserError, 'archived'):
            wizard.action_create_draft()

    def test_26_amount_override_manager_only(self):
        picking = self._receipt([(self.diesel, 10, 3000)])
        accountant = self.env['res.users'].create({
            'name': 'Billing Accountant', 'login': 'mia_billing', 'company_id': self.company.id,
            'company_ids': [Command.set(self.company.ids)],
            'groups_id': [Command.set((self.env.ref('base.group_user') | self.env.ref('account.group_account_invoice')
                                       | self.env.ref('stock.group_stock_user')).ids)],
        })
        self.assertTrue(accountant.has_group('manual_inventory_accounting.group_mia_user'))
        self.assertFalse(accountant.has_group('manual_inventory_accounting.group_mia_manager'))
        wizard = self._open_wizard(picking.with_user(accountant)).with_user(accountant)
        self.assertFalse(wizard.can_edit_amount)
        wizard.line_ids.amount = 29000
        with self.assertRaisesRegex(UserError, 'Only Inventory Accounting Managers'):
            wizard.action_create_draft()
        wizard.line_ids.amount = 30000
        move = wizard.action_create_post()
        self.assertEqual(self.env['account.move'].browse(move['res_id']).state, 'posted')
        with self.assertRaisesRegex(UserError, 'Only Inventory Accounting Managers'):
            picking.mia_event_ids.with_user(accountant).action_mark_not_required()

    def test_27_amount_override_flagged(self):
        picking = self._receipt([(self.diesel, 10, 3000)])
        wizard = self._open_wizard(picking)
        wizard.line_ids.amount = 29000
        move = self.env['account.move'].browse(wizard.action_create_post()['res_id'])
        event = picking.mia_event_ids
        self.assertEqual(event.amount_difference, 1000)
        self.assertTrue(move.mia_audit_log_ids.filtered(lambda l: l.action == 'amount_change'))
        rec = self.env['mia.reconciliation'].create({'date_from': '2000-01-01'})
        rec.action_compute()
        self.assertTrue(rec.line_ids.filtered(lambda l: l.section == 'amount_diff' and l.severity == 'error'))

    # ---------------------------------------------------------------- multi-company
    def test_28_multi_company(self):
        company_2 = self.setup_other_company(name='Company Two')['company']
        self.env.user.company_ids |= company_2
        acc2 = self._create_accounts(company_2, suffix='2')
        journal_2 = self.env['account.journal'].create({
            'name': 'Inventory 2', 'code': 'INV2', 'type': 'general', 'company_id': company_2.id})
        self.categ_avco.with_company(company_2).write(
            dict(self._category_accounts(acc2, journal_2), property_valuation='manual_periodic',
                 property_cost_method='average'))
        env2 = self.env(context=dict(self.env.context, allowed_company_ids=[company_2.id, self.company.id]))
        wh2 = env2['stock.warehouse'].search([('company_id', '=', company_2.id)], limit=1)
        picking = env2['stock.picking'].create({
            'picking_type_id': wh2.in_type_id.id, 'location_id': self.supplier_loc.id,
            'location_dest_id': wh2.lot_stock_id.id,
            'move_ids': [Command.create({'name': 'd', 'product_id': self.diesel.id, 'product_uom_qty': 10,
                                         'price_unit': 2000, 'location_id': self.supplier_loc.id,
                                         'location_dest_id': wh2.lot_stock_id.id})],
        })
        picking.action_confirm()
        picking.move_ids.quantity = 10
        picking.move_ids.picked = True
        picking.button_validate()
        self.assertEqual(picking.mia_event_ids.company_id, company_2)
        wizard = env2['mia.accounting.wizard'].browse(picking.action_mia_create_journal_entry()['res_id'])
        self.assertEqual(wizard.company_id, company_2)
        self.assertEqual(wizard.journal_id, journal_2)
        self.assertEqual(wizard.line_ids.debit_account_id, acc2['valuation'])
        self.assertEqual(wizard.line_ids.credit_account_id, acc2['stock_in'])
        # an account of company 1 is refused
        wizard.line_ids.credit_account_id = self.accounts['stock_in']
        with self.assertRaisesRegex(UserError, 'not available in'):
            wizard.action_create_post()
        wizard.line_ids.credit_account_id = acc2['stock_in']
        move = env2['account.move'].browse(wizard.action_create_post()['res_id'])
        self.assertEqual(move.company_id, company_2)

    # ---------------------------------------------------------------- reversal / cancellation
    def test_29_reversal(self):
        picking = self._receipt([(self.diesel, 10, 3000)])
        move = self._post_entry(picking)
        reversal_wizard = self.env['account.move.reversal'].with_context(
            **picking.action_mia_reverse_journal_entries()['context']).create({
                'journal_id': move.journal_id.id, 'date': fields.Date.today()})
        reversal_wizard.reverse_moves()
        reversal = move.reversal_move_ids
        self.assertTrue(reversal)
        if reversal.state == 'draft':
            reversal.action_post()
        self.assertEqual(move.state, 'posted', "original entry preserved")
        event = picking.mia_event_ids
        self.assertEqual(event.state, 'reversed')
        self.assertIn(reversal, event.account_move_ids)
        self.assertEqual(reversal.line_ids.mia_event_id, event)
        self.assertEqual(picking.mia_accounting_status, 'reversed')
        self.assertTrue(picking.mia_can_create_entry, "corrected entry can now be created")
        new_move = self._post_entry(picking)
        self.assertEqual(event.account_move_id, new_move)
        self.assertEqual(event.state, 'posted')
        self.assertEqual(len(event.account_move_ids), 3)
        actions = set(self.env['mia.audit.log'].search([('event_id', '=', event.id)]).mapped('action'))
        self.assertTrue({'created', 'posted', 'reversed'} <= actions)
        rec = self.env['mia.reconciliation'].create({'date_from': '2000-01-01'})
        rec.action_compute()
        self.assertFalse(rec.line_ids.filtered(lambda l: l.section == 'duplicate'))

    def test_30_cancel_and_delete_draft(self):
        picking = self._receipt([(self.diesel, 10, 3000)])
        wizard = self._open_wizard(picking)
        move = self.env['account.move'].browse(wizard.action_create_draft()['res_id'])
        self.assertEqual(picking.mia_accounting_status, 'draft')
        move.button_cancel()
        self.assertEqual(picking.mia_event_ids.state, 'not_accounted')
        self.assertTrue(picking.mia_can_create_entry)
        move2 = self.env['account.move'].browse(self._open_wizard(picking).action_create_draft()['res_id'])
        move2.unlink()
        self.assertEqual(picking.mia_event_ids.state, 'not_accounted')
        actions = self.env['mia.audit.log'].search([('picking_id', '=', picking.id)]).mapped('action')
        self.assertIn('cancelled', actions)
        self.assertIn('deleted', actions)

    def test_31_draft_line_edit_audited(self):
        picking = self._receipt([(self.diesel, 10, 3000)])
        move = self.env['account.move'].browse(self._open_wizard(picking).action_create_draft()['res_id'])
        line = move.line_ids.filtered(lambda l: l.credit)
        line.account_id = self.accounts['other_exp']
        self.assertEqual(picking.mia_event_ids.credit_account_id, self.accounts['other_exp'])
        log = move.mia_audit_log_ids.filtered(lambda l: l.action == 'account_change')
        self.assertTrue(log)
        move.action_post()
        self.assertEqual(picking.mia_event_ids.state, 'posted')

    # ---------------------------------------------------------------- configuration features
    def test_32_require_purpose(self):
        self.consume_type.mia_require_purpose = True
        self._receipt([(self.diesel, 10, 3000)])
        with self.assertRaisesRegex(UserError, 'requires a Consumption Purpose'):
            self._consume([(self.diesel, 1)])
        picking = self._consume([(self.diesel, 1)], purpose=self.purpose_vehicle)
        self.assertEqual(picking.mia_event_ids.purpose_id, self.purpose_vehicle)

    def test_33_category_disabled(self):
        self.categ_fifo.mia_enabled = False
        picking = self._receipt([(self.spare, 5, 100), (self.diesel, 1, 3000)])
        self.assertEqual(picking.mia_event_ids.product_id, self.diesel)
        wizard = self._open_wizard(picking)
        self.assertIn('disabled', wizard.excluded_line_ids.reason)

    def test_34_event_list_and_exclusion(self):
        self._receipt([(self.diesel, 10, 3000)])
        self._receipt([(self.petrol, 10, 2000)])
        events = self.env['mia.stock.event'].search([('state', '=', 'not_accounted')])
        self.assertEqual(len(events), 2)
        wizard = self._open_wizard(events)
        self.assertEqual(len(wizard.line_ids), 2)
        events[0].with_context(mia_exclusion_reason='Booked by hand').action_mark_not_required()
        self.assertEqual(events[0].state, 'not_required')
        events[0].action_restore()
        self.assertEqual(events[0].state, 'not_accounted')

    def test_35_backfill(self):
        self.categ_fifo.mia_enabled = False
        self._receipt([(self.spare, 5, 100)])
        self.categ_fifo.mia_enabled = True
        wiz = self.env['mia.backfill.wizard'].create({'date_from': '2000-01-01', 'mark_not_required': True})
        wiz.action_register()
        event = self.env['mia.stock.event'].search([('product_id', '=', self.spare.id)])
        self.assertEqual(event.state, 'not_required')
        self.env['mia.backfill.wizard'].create({'date_from': '2000-01-01'}).action_register()
        self.assertEqual(self.env['mia.stock.event'].search_count([('product_id', '=', self.spare.id)]), 1,
                         "no duplicate event")

    # ---------------------------------------------------------------- reporting
    def test_36_reconciliation(self):
        grn = self._receipt([(self.diesel, 100, 3000)])
        cons = self._consume([(self.diesel, 10)], purpose=self.purpose_generator)
        self._post_entry(grn)
        self._open_wizard(cons).action_create_draft()
        self._receipt([(self.petrol, 10, 2000)])
        rec = self.env['mia.reconciliation'].create({'date_from': '2000-01-01'})
        rec.action_compute()
        sections = {(l.section, l.severity) for l in rec.line_ids}
        self.assertIn(('unaccounted', 'outstanding'), sections)
        self.assertIn(('draft', 'outstanding'), sections)
        self.assertIn(('interim', 'outstanding'), sections)
        self.assertNotIn(('valuation_gl', 'error'), sections, "difference fully explained by pending events")
        self.assertIn(('valuation_gl', 'outstanding'), sections)
        self.assertFalse(rec.line_ids.filtered(lambda l: l.section in ('duplicate', 'orphan')))
        # a manual posting on the inventory account is unexplained -> error + review
        self.env['account.move'].create({
            'move_type': 'entry', 'journal_id': self.journal.id,
            'line_ids': [Command.create({'account_id': self.accounts['valuation'].id, 'debit': 500}),
                         Command.create({'account_id': self.accounts['other_exp'].id, 'credit': 500})],
        }).action_post()
        rec.action_compute()
        self.assertTrue(rec.line_ids.filtered(lambda l: l.section == 'valuation_gl' and l.severity == 'error'))
        self.assertTrue(rec.line_ids.filtered(lambda l: l.section == 'orphan' and l.severity == 'review'))
        html = self.env['ir.actions.report']._render_qweb_html(
            'manual_inventory_accounting.report_mia_reconciliation', rec.ids)[0]
        self.assertIn(b'Inventory Accounting Reconciliation', html)
        html = self.env['ir.actions.report']._render_qweb_html(
            'manual_inventory_accounting.report_mia_picking', grn.ids)[0]
        self.assertIn(grn.name.encode(), html)

    def test_37_analysis_report_fields(self):
        self._receipt([(self.diesel, 100, 3000)])
        self._consume([(self.diesel, 30)], purpose=self.purpose_vehicle)
        scrap = self.env['stock.scrap'].create({'product_id': self.diesel.id, 'scrap_qty': 2,
                                                'location_id': self.stock_loc.id, 'company_id': self.company.id})
        scrap.action_validate()
        data = self.env['mia.stock.event']._read_group(
            [('product_id', '=', self.diesel.id)], [],
            ['qty_received:sum', 'qty_consumed:sum', 'qty_scrapped:sum', 'signed_value:sum'])[0]
        self.assertEqual(data[:3], (100, 30, 2))
        self.assertEqual(data[3], 300000 - 90000 - 6000)
        grouped = self.env['mia.stock.event']._read_group([('purpose_id', '!=', False)], ['purpose_id'], ['value:sum'])
        self.assertEqual(grouped, [(self.purpose_vehicle, 90000)])

    def test_38_views_load(self):
        for model, view_type in [('mia.stock.event', 'list'), ('mia.stock.event', 'form'), ('mia.stock.event', 'pivot'),
                                 ('mia.stock.event', 'search'), ('mia.accounting.wizard', 'form'),
                                 ('mia.reconciliation', 'form'), ('account.move', 'form'), ('stock.scrap', 'form'),
                                 ('product.category', 'form'), ('stock.location', 'form'),
                                 ('mia.consumption.purpose', 'form')]:
            self.env[model].get_views([(False, view_type)])
