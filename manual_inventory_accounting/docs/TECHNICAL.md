# Technical documentation: `manual_inventory_accounting`

Odoo 18.0, depends on `stock_account` only. For the design rationale see [TECHNICAL_PLAN.md](TECHNICAL_PLAN.md).

## Module layout

```text
manual_inventory_accounting/
├── __manifest__.py
├── models/
│   ├── product_category.py     mia_* company-dependent defaults, _mia_is_eligible(), _mia_journal()
│   ├── consumption_purpose.py  mia.consumption.purpose (+ .account per category)
│   ├── stock_event.py          mia.stock.event: classification, default accounts, status
│   ├── stock_valuation.py      stock.valuation.layer.create() hook -> events
│   ├── stock_location.py       mia_valuation_account_id, _mia_inventory_account()
│   ├── stock_move.py           purpose per line, internal-transfer events, mia_state
│   ├── stock_picking.py        picking / scrap / picking type: status, buttons, reversal action
│   ├── account_move.py         entry flags, navigation, life-cycle audit, line duplicate guard
│   ├── audit_log.py            mia.audit.log (append only)
│   └── reconciliation.py       mia.reconciliation (+ .line): the 6 checks
├── wizard/
│   ├── inventory_accounting_wizard.py   proposal, validation, locking, entry creation
│   └── backfill_wizard.py               register historical layers
├── views/  wizard/*.xml  reports/  security/  data/
├── tests/                      38 post-install tests (tag: mia)
└── docs/
```

## Data model

### `mia.stock.event` (persistent stock↔accounting link)

| Field | Notes |
|---|---|
| `svl_id` | Unique (SQL constraint). Empty only for internal-transfer events. |
| `stock_move_id`, `picking_id`, `scrap_id`, `picking_type_id`, `warehouse_id`, `location_id`, `location_dest_id`, `partner_id` | Captured at creation. |
| `product_id`, `categ_id`, `product_uom_id`, `cost_method` | `cost_method` is a snapshot. |
| `operation_type` | See the classification below. |
| `direction` | `in` / `out` / `none` |
| `quantity`, `value`, `unit_cost` | Absolute values. `signed_value` = layer value. |
| `purpose_id` | From the move line, else the picking, else the operation type default, else the original event (returns). |
| `origin_event_id` | Event of `origin_returned_move_id` (returns). |
| `account_move_id` | Current entry. `ondelete=set null`, so deleting a draft re-opens the event. |
| `account_move_ids` | History: every entry and reversal. |
| `state` (stored compute) | `excluded` → not_required; no entry or entry cancelled → not_accounted; posted reversal exists → reversed; draft → draft; else posted. |
| `debit_account_id`, `credit_account_id`, `expense_account_id`, `accounted_amount`, `amount_difference` | Stored computes read from the event's journal items in the current entry, so edits on a draft entry are reflected. |
| `qty_received/consumed/scrapped/delivered/adjusted` | Stored measures for the pivot. |

### Classification (`mia.stock.event._classify`)

```
no move or layer quantity 0       -> revaluation
scrap_id / scrap location          -> scrap | scrap_return
move.is_inventory                  -> adjustment_in | adjustment_out
in:  supplier -> receipt; customer -> customer_return;
     inventory/production + origin_returned_move_id -> consumption_return; else other_in
out: supplier -> supplier_return; customer -> delivery;
     inventory/production -> consumption; else other_out
```

The sign comes from the layer value (or quantity when the value is 0). For dropshipping, Odoo creates two layers (+ and −), which become a receipt event and a delivery event.

### Default accounts (`_get_default_accounts(purpose=None)`)

Resolution happens in the event's company (`with_company`) and uses `product_tmpl._get_product_accounts()` (product-level overrides first, then category). Returns try `_get_original_accounts()` first: the swapped debit/credit of the original posted entry. The full table is in README §4. A missing account is returned as an empty recordset, and the wizard then blocks.

## Event creation hooks

| Hook | Behaviour |
|---|---|
| `stock.valuation.layer.create` (model_create_multi) | `_create_from_layers(layers.sudo())` keeps storable products whose category is `manual_periodic` with `mia_enabled` in the layer's company. Zero-value layers are created as `not_required` ("Zero valuation"). |
| `stock.move._action_done` | After `super()`: done moves without events whose move lines go internal→internal (`_should_be_valued()` on both sides) and whose locations resolve to different `_mia_inventory_account()` get an `internal` event valued at qty × `standard_price`. |
| `mia.backfill.wizard.action_register` | `_create_from_layers()` on layers without an event in a date range. Optionally marks them `not_required`. |

Event names come from the `mia.stock.event` sequence (`MIA/<year>/000001`).

## Wizard (`mia.accounting.wizard`)

* `_action_open(events)` creates the transient record server side, including lines and excluded items, and returns a dialog action with `res_id`. Lines are therefore real records, and onchanges run against their origin.
* Each line holds `default_debit/credit_account_id` (force-saved) plus sticky `debit_user_set/credit_user_set` flags. `_apply_defaults()` (header or line purpose onchange) marks an account as user-set as soon as it differs from its default, and only replaces accounts that are not user-set. A user choice therefore survives any number of recalculations, even if a later default happens to equal it.
* `_create_entry(post)`:
  1. `_lock_events`: `pg_try_advisory_xact_lock(0x4D4941, event_id)` for every event. A busy lock gives an immediate UserError with no SQL error. This is followed by `SELECT … FOR UPDATE` on the event rows: under REPEATABLE READ, a concurrent committed entry raises a serialization failure, which Odoo retries, and the retry then fails the status check. Finally the cache is invalidated.
  2. `_check_entry`: wizard not used; events still pending; same company; journal active and in the company; stock moves done; accounts present, in the company (`_check_company_domain`), not deprecated, debit ≠ credit account; amounts > 0; amount overrides only by managers; purpose when required; debit = credit.
  3. `account.move.create()` as the current user (`move_type='entry'`, `mia_is_inventory_entry=True`). Each line creates two items carrying `mia_event_id`, product, quantity and UoM. The analytic distribution goes on the P&L side.
  4. The events get `account_move_id` and history; a purpose changed in the wizard is written back to the event.
  5. Audit records, `state='done'`, then `action_post()` when requested. Any exception rolls back the whole transaction.

## Duplicate guard on journal items

`account.move.line.create` → `_mia_check_no_duplicate()`: a line may reference an event only if the event has no other active entry (draft or posted, not reversed), or if the line belongs to the reversal of that entry. This blocks bypasses through imports, RPC or copies.

## Life-cycle hooks on `account.move`

| Method | Effect |
|---|---|
| `_post` | log `posted`; for reversals, log `reversed` on the original |
| `button_draft` / `button_cancel` | log `reset_draft` / `cancelled` |
| `unlink` | log `deleted` before `super()` (Odoo drops the journal items first) |
| `_reverse_moves` | link the reversal into the events' history (reversal lines keep `mia_event_id`, because the field is copied) |
| `account.move.line.write` | on draft inventory entries, log account, balance and analytic changes |

## Security

* Groups: `group_mia_user` (implied by `account.group_account_invoice`) and `group_mia_manager` (implied by `account.group_account_manager`; given to `base.user_admin`).
* ACL: see `security/ir.model.access.csv`. Events are read-only for stock users and read/write for module users. Creation always happens through the hooks, using sudo, like the layers themselves.
* Record rules: company rules on events, purposes, purpose accounts and audit logs.
* Reading `stock.valuation.layer` requires `stock.group_stock_manager`. Everything the wizard and reports need is copied onto the event, so accountants do not need stock-manager rights.

## Extension points

* `_classify`: add operation types (e.g. `mrp` specific).
* `_get_default_accounts`: change the account policy.
* `mia.accounting.wizard._prepare_move_vals`: add fields to the entry or its items.
* `mia.reconciliation._check_*`: add reconciliation checks.

## Running the tests

```bash
docker exec odoo18-odoo-1 odoo -c /etc/odoo/odoo.conf -d <test_db> -u manual_inventory_accounting \
  --test-tags /manual_inventory_accounting --stop-after-init --http-port=<free port>
```

Use a dedicated test database. Never run the tests on a live database (`--test-enable` binds an HTTP port: always pass a free one).
