# Manual Inventory Accounting – Technical Implementation Plan

Target: Odoo 18.0 Enterprise (verified against build 18.0-20261124).

## 1. How Odoo 18 handles manual valuation (investigation results)

| Fact (source) | Consequence for this module |
|---|---|
| `product.category.property_valuation` is company-dependent: `manual_periodic` / `real_time` (`stock_account/models/product.py`). | Eligibility is evaluated per company with `categ.with_company(company)`. |
| `stock.move._action_done()` creates `stock.valuation.layer` (SVL) records for **every** storable product whose move crosses the valued-location boundary (`_should_be_valued()`), regardless of manual/automated valuation. | The SVL already holds the correct historical value for Standard, AVCO and FIFO. The module never re-computes costs. |
| Only `_account_entry_move()` is gated by `product.valuation == 'real_time'` (in `stock.valuation.layer._validate_accounting_entries`). | Manual categories have SVLs without `account_move_id`. Those are the "accounting events" the module handles. Automated categories are never touched, so nothing is ever posted twice. |
| FIFO out-moves: `_run_fifo()` consumes the oldest layers and writes one out-SVL whose `value` is the sum of the layer slices consumed. Odoo 18 does not store the per-layer breakdown. | FIFO consumption uses that SVL value (e.g. 100×3,000 + 20×3,500 = 370,000). The wizard and event show the effective unit cost. |
| AVCO: out-SVL = qty × `standard_price` at the time of the move; in-SVL = purchase price, and `standard_price` is re-averaged. | Uses the SVL value as is. |
| Standard: in/out SVL = qty × `standard_price` at the time of the move. A later price change creates a separate revaluation SVL (quantity 0). | Uses the SVL value. The later revaluation SVL becomes its own (optional) accounting event. |
| Negative stock (FIFO/AVCO): the vacuum creates extra SVLs linked to the out-move. Landed costs and vendor-bill price differences create extra SVLs linked to the receipt move. | Events are **per SVL**, not per move, so these corrections become separate events and are never lost or double counted. |
| Internal transfers (internal→internal, internal→company transit) create **no** SVL. | Normally no accounting. A location-level *Manual Valuation Account* override creates an event only when the two locations map to different accounts (the exceptional case in requirement 3H). |
| Scrap: `stock.scrap` creates a move with `scrap_id` to a location with `scrap_location = True`. Inventory adjustments: moves with `is_inventory = True` to/from the inventory-loss location. | Used to classify the operation. |
| Returns: `stock.move.origin_returned_move_id`. | Return events default to the **swapped accounts of the original entry**, and the reference points to it. |
| `account.move.reversal_move_ids` / `reversed_entry_id`. | Event status becomes *Reversed* as soon as a posted reversal exists. |

## 2. Data model

| Model | Purpose |
|---|---|
| `mia.stock.event` (new, persistent) | One row per manual-valuation SVL (or per qualifying internal move). Stores product, qty, signed/absolute value, unit cost, cost method snapshot, operation type, purpose, picking/scrap/move/SVL, warehouse, partner, accounting status, linked journal entry and journal-entry history, debit/credit accounts actually used, and the accounted amount. This is the persistent stock↔accounting link and the basis of all reports. |
| `mia.consumption.purpose` + `mia.consumption.purpose.account` | Configurable consumption purposes with a default expense account, plus optional per-category overrides. |
| `mia.audit.log` | Immutable log: wizard defaults vs chosen accounts and amounts, edits to draft entry lines, posting, reversal, cancellation, deletion, exclusion. |
| `product.category` (inherit) | `mia_enabled`, `mia_journal_id`, `mia_consumption_account_id`, `mia_scrap_account_id`, `mia_gain_account_id`, `mia_loss_account_id` (all company-dependent). It reuses the standard `property_stock_valuation_account_id`, `property_stock_account_input_categ_id`, `property_stock_account_output_categ_id`, `property_stock_journal` and `property_account_expense_categ_id`. |
| `stock.location` (inherit) | `mia_valuation_account_id`: per-location inventory account (internal/transit only). It also reuses the standard `valuation_in_account_id`/`valuation_out_account_id` on virtual locations. |
| `stock.picking.type` (inherit) | `mia_require_purpose`, `mia_default_purpose_id`. |
| `stock.picking` / `stock.move` / `stock.scrap` (inherit) | Purpose, events, accounting status, journal entries, buttons. |
| `account.move` / `account.move.line` (inherit) | `mia_is_inventory_entry`, `mia_event_ids`, navigation to pickings/moves/SVLs; `account.move.line.mia_event_id` (copied to reversals). |
| `mia.accounting.wizard` (+ `.line`, `.excluded`) | Pre-filled, fully editable journal-entry proposal. |
| `mia.reconciliation` (+ `.line`) | Reconciliation report (six checks) with a PDF. |
| `mia.backfill.wizard` | Registers events for SVLs created before installation. |

## 3. Event creation hooks

* `stock.valuation.layer.create()` (override, `model_create_multi`): for each new layer whose product category is manual in the layer's company and has `mia_enabled`, create an event (as sudo, like the SVL itself).
* `stock.move._action_done()` (override): after `super()`, for done internal moves of eligible products whose source and destination valued locations resolve to different inventory accounts, create an `internal` event valued at qty × `standard_price` *at that moment* (Odoo's own current unit cost; no SVL exists for internal moves).

## 4. Operation classification and default accounts

V = location override account of the internal side, or the category's stock valuation account.
IN/OUT = `_get_product_accounts()['stock_input' / 'stock_output']` (product, then category).
EXP = product/category expense account (COGS).

| Operation (detection) | Debit | Credit |
|---|---|---|
| receipt (+, from supplier) | V | source-location `valuation_out_account_id` or IN |
| supplier_return (−, to supplier) | swapped original, else IN | V |
| delivery (−, to customer) | EXP (COGS) | V |
| customer_return (+, from customer) | V | swapped original, else EXP |
| consumption (−, to inventory/production location, not scrap, not inventory adjustment) | purpose account (category override, then default), then `mia_consumption_account_id`, destination `valuation_in_account_id`, EXP | V |
| consumption_return (+, back from such a location) | V | swapped original, else as consumption |
| adjustment_out / adjustment_in (`is_inventory`) | `mia_loss_account_id` or location account / V | V / `mia_gain_account_id` or location account |
| scrap (`scrap_id` or `scrap_location`) | `mia_scrap_account_id`, scrap location `valuation_in_account_id`, `mia_loss_account_id`, EXP | V |
| other_in / other_out (production output, inter-company transit) | V / location account or OUT | location account or IN / V |
| revaluation (SVL qty 0) | with move: V/IN by sign; without move: gain/loss by sign | |
| internal (exceptional) | destination location account | source location account |

Any missing default is left empty and the wizard blocks confirmation with a list of the products concerned.

## 5. Wizard rules

* Opened from a picking, scrap, stock move list or event list. Only events with status *Not Accounted* or *Reversed* are proposed. Excluded items (automated valuation, consumables, MIA disabled, already accounted, zero value) are listed with a reason.
* Every account, purpose, label, partner and analytic distribution is editable. The amount can be edited by *Inventory Accounting Manager* users only, and any difference is audited and flagged in reconciliation.
* Recalculation (changing the purpose) only replaces an account that still equals its previous **default**. A user-chosen account is never overwritten.
* Server-side checks: wizard not yet used; events locked (advisory try-lock + `FOR UPDATE`) and re-read; status still pending; stock moves done; journal active and of the right company; accounts in the company, not deprecated, and present; amount > 0; debit = credit.
* **Create Draft** or **Create and Post** (posting runs with the user's own rights). One balanced entry per wizard, with one debit/credit pair per event. Each line carries `mia_event_id`, product, quantity and UoM.

## 6. Duplicate prevention

1. Transaction-level advisory try-lock per event (a concurrent click fails immediately with a clear message), then a row lock and a status re-check in the same transaction. Odoo's REPEATABLE READ isolation turns a later concurrent attempt into a serialization failure, and the retry then sees the event as accounted.
2. `account.move.line` create constraint: a line cannot reference an event that already has another active (draft/posted, non-reversed) entry, except for that entry's own reversal.
3. Event status is a stored compute based on the entry's state and posted reversals.

## 7. Reversal and cancellation

* Standard *Reverse* on the journal entry, or *Reverse Inventory Entries* on the picking (opens the standard `account.move.reversal` wizard). The reversal entry keeps `mia_event_id` on its lines. When the reversal is posted the event becomes *Reversed*, and the operation can be accounted again (correction = reversal + new event entry).
* Cancelling or deleting a draft entry returns the event to *Not Accounted*. Posted entries can never be deleted (Odoo core rule). Everything is audited.
* Stock returns produce new events whose defaults mirror the original entry.

## 8. Reports

* *Manual Inventory Accounting* analysis: list, pivot and graph on `mia.stock.event` with all requested filters and the measures quantity received, consumed, scrapped, delivered, adjusted, value and accounted amount.
* *Reconciliation*: (1) validated movements without an entry, (2) entries without a valid stock reference, (3) duplicate entries, (4) drafts awaiting posting, (5) stock interim balances awaiting clearance, (6) stock valuation vs GL, split into an explained part (pending events) and an unexplained part. Each line is marked *Genuine outstanding* or *Accounting error*. A PDF is available.

## 9. Conflicts with the specification and the solutions adopted

1. **FIFO layer breakdown**: Odoo 18 stores only the total value of a FIFO out-layer, not which in-layers were consumed. The module uses that total (which is exact). It does not rebuild a FIFO engine.
2. **Internal transfers** have no valuation layer. An entry is proposed only when location accounts differ, valued at Odoo's unit cost at the time of the transfer.
3. **Customer delivery**: Odoo's anglo-saxon invoice COGS lines are generated only for automated valuation. For manual categories the module therefore books COGS directly (Dr COGS / Cr Inventory), as requested, and nothing is duplicated on the invoice.
4. **Cancelled done pickings**: Odoo does not allow cancelling a done picking. The reversal path is a stock return (new event) and/or an accounting reversal of the entry.
