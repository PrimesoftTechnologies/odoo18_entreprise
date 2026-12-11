# Test results

Environment: Odoo 18.0-20261124 Enterprise (Docker `odoo18-odoo-1`), dedicated test database `mia_test` (module + `account_accountant`, no demo data). The live database was not used.

Command:

```bash
odoo -d mia_test -u manual_inventory_accounting --test-tags /manual_inventory_accounting --stop-after-init --http-port=8391
```

**Result: 38 tests, 0 failed, 0 errors** (2026-12-11).

## Requirement scenarios (spec §13)

| Spec scenario | Test | Result |
|---|---|---|
| Manual valuation GRN: button appears, accounts pre-populated | `test_01_manual_grn_button_and_defaults` (Dr Inventory 300,000 / Cr Stock Interim Received 300,000; journal, partner, status, View Journal Entry) | ✅ |
| Automated valuation GRN: button does not appear | `test_02_automated_grn_no_button` | ✅ |
| Unvalidated operation: hidden, and refused server side | `test_03_unvalidated_operation_no_button` | ✅ |
| Manual valuation consumption: expense account populated | `test_04`, `test_06` (category default), `test_07` (per-category purpose override) | ✅ |
| Generator consumption | `test_04_generator_consumption` (Dr Generator Fuel 150,000 / Cr Inventory) | ✅ |
| Vehicle consumption | `test_05_vehicle_consumption` (Dr Vehicle Fuel 90,000 / Cr Inventory) | ✅ |
| Change default debit account: preserved | `test_08` (user choice survives two purpose recalculations; audit log old → new) | ✅ |
| Change default credit account: preserved | `test_09` (user credit kept; untouched debit follows the new purpose) | ✅ |
| Standard cost consumption | `test_10` (receipt at 3,500 valued at standard 3,000; later cost change does not alter history; revaluation event) | ✅ |
| AVCO consumption | `test_11` (100 @ 3,000 + 100 @ 3,500 → 50 consumed = 162,500, unit cost 3,250) | ✅ |
| FIFO consumption, multiple layers | `test_12` (100 @ 3,000 + 20 @ 3,500 = 370,000) | ✅ |
| Inventory adjustment (gain / loss) | `test_13` (Dr Loss / Cr Inventory 50,000; Dr Inventory / Cr Gain 50,000) | ✅ |
| Scrap | `test_14` (Dr Scrap Expense / Cr Inventory 6,000; buttons on scrap form) | ✅ |
| Supplier return | `test_15` (mirror of the GRN entry, 60,000; reference names the original; original untouched) | ✅ |
| Customer return | `test_16` (delivery Dr COGS; return mirrors the accounts actually used on the delivery) | ✅ |
| Consumption return | `test_17` | ✅ |
| Internal transfer: no entry | `test_18` | ✅ |
| Internal transfer, exceptional (different location accounts) | `test_19` | ✅ |
| Mixed manual and automated products | `test_20` (only manual lines; automated product listed as excluded with reason; Odoo's own entry untouched) | ✅ |
| Multiple products in one picking | `test_21` (3 products → 6 balanced lines, 445,000) | ✅ |
| Partial receipt / backorder | `test_22` | ✅ |
| Duplicate button click | `test_23` (two wizards; second refused; same wizard reused refused; direct journal-item bypass refused) | ✅ |
| Missing accounts | `test_24` (warning lists the product; confirmation blocked with a clear message; succeeds once selected) | ✅ |
| Validation rules | `test_25` (identical accounts, deprecated account, archived journal) | ✅ |
| Permissions | `test_26` (billing user: can create and post, cannot override amounts or exclude events) | ✅ |
| Amount override flagged | `test_27` (audit + reconciliation error) | ✅ |
| Multi-company | `test_28` (company-2 accounts and journal; company-1 account refused) | ✅ |
| Reversal | `test_29` (original preserved; status Reversed; re-accounting allowed; history of 3 entries; no duplicate reported) | ✅ |
| Cancel / delete draft | `test_30` (event back to Not Accounted; audited) | ✅ |
| Draft edits audited | `test_31` | ✅ |
| Require consumption purpose | `test_32` | ✅ |
| Category disabled | `test_33` | ✅ |
| Events list, exclusion and restore | `test_34` | ✅ |
| Historical backfill (idempotent) | `test_35` | ✅ |
| Reconciliation (6 checks, genuine vs error) and QWeb reports | `test_36` | ✅ |
| Analysis measures (received / consumed / scrapped, purpose) | `test_37` | ✅ |
| All views load | `test_38` | ✅ |

## Real concurrency check (outside the unit tests)

Two separate database transactions confirmed proposals for the same receipt (`mia_demo`, threads with a barrier):

| Scenario | Result |
|---|---|
| Simultaneous clicks | One entry created; the other got *"being accounted by another user right now"*. |
| Late click (snapshot taken before the first commit) | One entry created; the other got a serialization failure, which Odoo retries and then refuses as already accounted. |

In both cases there was exactly **one** journal entry linked to the event.

## Browser check

Private server on `mia_demo`, driven with headless Chromium. Checked: the picking button and status badge, the wizard (multi-product GRN; the purpose switch updated the debit account to *Vehicle Fuel Expense*), Create and Post / Create Draft, entry smart buttons and Inventory tab, the picking's Inventory Accounting tab, Movements to Account, the analysis pivot, and the reconciliation. **No JavaScript errors.**

## Regression: Odoo's own valuation suites with the module installed

Database `mia_regress` = module + `purchase_stock`, `sale_stock`, `stock_landed_costs`, `account_accountant`. Ran the post-install suites of `stock_account`, `purchase_stock`, `sale_stock`, `stock_landed_costs` and this module: **626 tests, 0 failures, 9 errors**.

The 9 errors are all in `stock_account` multi-company tests (`test_value_multicompanies`, `test_forecast_report_value`, `test_change_quantity_from_other_company`, …). They fail while creating a second company's warehouse, with `NOT NULL` on `stock_picking_type.restrict_put_in_pack`, a field of Enterprise `stock_barcode`. The same 9 tests fail identically on a baseline database **without** this module (`9 error(s) of 9 tests`), so they are pre-existing in this environment and unrelated to the module. All other standard valuation tests (FIFO/AVCO/standard, landed costs, purchase/sale valuation, returns, dropship) pass with the module's hooks active.
