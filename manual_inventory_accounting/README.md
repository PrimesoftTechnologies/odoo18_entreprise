# Manual Inventory Valuation Accounting (Odoo 18 Enterprise)

`manual_inventory_accounting` prepares, reviews and posts journal entries for stock movements of product categories whose **Inventory Valuation is _Manual_**. Odoo keeps valuing that stock (Standard, AVCO or FIFO), but it never posts the accounting entry. This module turns every such valuation into an *accounting event*. From the event it proposes a balanced entry with default accounts. The user can change every account before choosing **Create Draft** or **Create and Post**.

Automated-valuation categories are never touched, because Odoo already posts their entries.

Contents:
1. [Installation](#1-installation)
2. [Configuration guide](#2-configuration-guide)
3. [User manual](#3-user-manual)
4. [Accounting treatment per operation](#4-accounting-treatment-per-operation)
5. [Reports and reconciliation](#5-reports-and-reconciliation)
6. [Security](#6-security)
7. [How the module interacts with Odoo's valuation and accounting engines](#7-how-the-module-interacts-with-odoos-valuation-and-accounting-engines)
8. [Limitations and design decisions](#8-limitations-and-design-decisions)

Technical documentation: [`docs/TECHNICAL.md`](docs/TECHNICAL.md). Implementation plan: [`docs/TECHNICAL_PLAN.md`](docs/TECHNICAL_PLAN.md). Test results: [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md).

---

## 1. Installation

**Requirements:** Odoo 18.0 (Community or Enterprise). The only dependency is `stock_account` (Inventory + Invoicing/Accounting). No Python libraries are needed.

1. Copy the `manual_inventory_accounting` folder into an addons path (here: `/home/odoo/odoo18/addons`, mounted in the container as `/mnt/extra-addons`).
2. Restart the Odoo service so the new Python code is loaded.
3. *Apps → Update Apps List*, search **Manual Inventory Valuation Accounting**, then **Activate**.
   Command line: `odoo -d <db> -i manual_inventory_accounting --stop-after-init`.
4. Upgrade after code changes: `odoo -d <db> -u manual_inventory_accounting --stop-after-init`.

**What installation does:**

* Creates the models and the security groups (see §6). All users with *Invoicing / Billing* rights automatically get **User** rights; all *Accounting Administrators* get **Manager** rights.
* Leaves all existing data alone. Only stock movements validated **after** installation create accounting events. To bring older movements into the module, use *Accounting → Accounting → Manual Inventory → Register Historical Movements* (§2.6).

**Uninstall:** the module's tables and fields are dropped. Journal entries that were already created stay in the ledger as ordinary entries.

## 2. Configuration guide

### 2.1 Product categories (*Inventory → Configuration → Product Categories*)

For each category with **Inventory Valuation = Manual**, the Accounting section shows two groups.

*Account Stock Properties* (standard Odoo fields, reused):

| Field | Used as |
|---|---|
| Stock Valuation Account | Inventory Valuation Account (asset) |
| Stock Input Account | Stock Interim (Received). Credited on goods receipts. |
| Stock Output Account | Stock Interim (Delivered). Default for "other outgoing" moves. |
| Stock Journal | Fallback journal |
| Expense Account (Account Properties) | Cost of Goods Sold on customer deliveries, and the last-resort expense account |

*Manual Inventory Accounting* (new, company specific):

| Field | Purpose |
|---|---|
| Manual Inventory Accounting | Turn the module on or off for this category (default on). |
| Inventory Accounting Journal | Journal proposed in the wizard. Falls back to the Stock Journal, then any general journal. |
| Default Consumption Expense Account | Debited on internal consumption when no consumption-purpose account applies. |
| Default Scrap Expense Account | Debited on scrap. |
| Inventory Adjustment Gain / Loss Account | Used on inventory count increases / decreases. |

Every one of these is a **default suggestion**. If one is empty, the wizard asks the user to select the account.

The *Costing Method* (Standard / AVCO / FIFO) keeps working exactly as in standard Odoo.

### 2.2 Consumption purposes (*Accounting → Configuration → Consumption Purposes*, also under *Inventory → Configuration*)

Example:

| Purpose | Default Expense Account |
|---|---|
| Generator | Generator Fuel Expense |
| Vehicle | Vehicle Fuel Expense |
| Production | Production Fuel Expense |
| Other Operations | Other Operating Expense |

* The account is company specific (switch company to set it for each company).
* **Category Specific Accounts** let one purpose map to different accounts per product category. For example, *Generator* + *Lubricants* → *Generator Maintenance*. The closest parent category wins.
* One product (e.g. Diesel) serves every purpose. There is no need to create one product per purpose.

### 2.3 Operation types (*Inventory → Configuration → Operation Types*)

* **Default Consumption Purpose**: pre-fills the purpose on new transfers of this type.
* **Require Consumption Purpose**: consumption transfers of this type cannot be validated without a purpose. Use this only where the accounting depends on it.

Recommended set-up for consumption: create a virtual location of type *Inventory Loss* (for example *Virtual Locations / Fuel Consumption*). Then create an operation type (Internal, or Delivery) with *Stock* as source and that location as destination. Any move from stock into an inventory-loss or production location that is not a scrap or an inventory count is treated as **consumption**.

### 2.4 Locations (optional)

* **Manual Valuation Account** (internal/transit locations): holds the value of manually valued stock kept in that location and its sub-locations, for example consignment or another accounting owner. Internal transfers between locations that resolve to **different** accounts produce an accounting event. Transfers between locations sharing an account never do.
* The standard **Stock Valuation Account (Incoming/Outgoing)** on virtual locations (scrap, inventory loss, production, consumption) is also used as a default, after the category/purpose accounts.

### 2.5 Users

*Settings → Users → Manual Inventory Accounting*: **User** or **Manager** (§6).

### 2.6 History

*Register Historical Movements* (Manager) creates events for valuation layers dated in a chosen period. Tick *Mark as already accounted outside the module* when that history was already journalised by hand. The events are then kept for traceability with the status **No Accounting Required**. Running it twice never creates duplicates.

## 3. User manual

### 3.1 The daily flow

1. Validate the stock operation as usual (receipt, delivery, consumption, return, scrap, inventory count).
2. On a validated operation that contains manually valued products, the header shows **Create Journal Entry** and the form shows the **Inventory Accounting** status.
3. Click it. The wizard opens with the proposed entry:
   * header: **Accounting Date** (validation date), **Journal**, **Reference** (operation, plus the original entry for returns), **Partner**, **Consumption Purpose** (only when the operation contains consumption);
   * one line per product movement: product, operation, quantity, unit, **unit cost**, **amount** (Odoo's valuation), **purpose**, **Debit Account**, **Credit Account**, **analytic distribution**, partner, label;
   * totals (Debit = Credit), and a warning listing products with a missing account;
   * an **Excluded Items** tab listing the moves of the operation that are not in the entry, with the reason (automated valuation, consumable product, category disabled, already accounted, no value change).
4. Review and adjust. Every account, the purpose, the analytic distribution, the partner and the label are editable. Accounts you changed are highlighted.
   *Changing the header purpose re-proposes accounts only where you have not chosen one yourself. Your choices are never overwritten.*
5. Click **Create Draft** (review in Accounting later) or **Create and Post**. Posting uses your own accounting rights.
6. The button becomes a **Journal Entry** smart button, and the status becomes *Draft* or *Posted*.

### 3.2 Where else entries can be created

* **Scrap orders**: the same buttons on the scrap form.
* **Inventory adjustments** (and any other movement): *Accounting → Accounting → Manual Inventory → Movements to Account*. Select one or more lines, then **Create Journal Entry** (list header or *Actions*). Several movements of the same company give one entry.
* **Stock moves list** (*Inventory → Reporting → Moves Analysis*): *Actions → Create Inventory Journal Entry*.

### 3.3 Consumption with a purpose (diesel example)

1. Create a *Consumption* transfer: Diesel, 50 L, **Consumption Purpose = Generator**. For mixed usage, set a purpose per line in *Operations* (optional column).
2. Validate, then **Create Journal Entry**: Dr *Generator Fuel Expense* 150,000 / Cr *Inventory* 150,000.
3. If the diesel actually went to vehicles, either change the purpose to *Vehicle* (the debit becomes *Vehicle Fuel Expense*) or pick the account directly. The product and category configuration are not modified.

### 3.4 Returns

Validate the return as usual (*Return* button). The return gets its own event. **Create Journal Entry** proposes the **mirror of the accounts actually used on the original entry**, at the valuation of the returned goods, and the reference names the original entry. The original entry is never modified.

### 3.5 Correcting or cancelling

* **Draft entry wrong?** Edit it in Accounting (every change to account, amount or analytic is logged), or cancel or delete it. The operation goes back to *Not Accounted*, and *Create Journal Entry* is available again.
* **Posted entry wrong?** Click **Reverse Inventory Entry** on the operation (Manager), or *Reverse* on the entry. Once the reversal is posted the status becomes *Reversed*, and **Create Journal Entry** produces the corrected entry. Original, reversal and new entry stay linked in the event's *Entry History*.
* **Movement that must not be accounted** (e.g. booked by hand before go-live): on the event, **No Accounting Required** (Manager). This can be undone with **Restore**.

### 3.6 Statuses

| Status | Meaning |
|---|---|
| Not Accounted | Validated; no entry yet. *Create Journal Entry* is available. |
| Partially Accounted | (operation level) Some lines accounted, some not. |
| Draft | Draft entry exists; awaiting posting. |
| Posted | Posted entry exists. *View Journal Entry* only. |
| Reversed | Entry reversed; a new entry can be created. |
| No Accounting Required | Excluded on purpose (zero value, history booked by hand…). |

### 3.7 From the journal entry back to stock

The entry form shows smart buttons **Stock Operations**, **Inventory Events**, **Stock Moves** and **Valuation Layers**. It also has an **Inventory** tab listing products, quantities, unit costs, values and the audit log. Each journal item carries the product, quantity, unit and its *Inventory Event*.

## 4. Accounting treatment per operation

V = inventory valuation account (category, or location override). Every account below is a default and stays editable.

| Operation | How it is recognised | Debit | Credit |
|---|---|---|---|
| Goods receipt | supplier → stock | V | Stock Interim (Received) (or supplier location account) |
| Supplier return | stock → supplier | mirror of the GRN entry, else Stock Interim (Received) | V |
| Customer delivery | stock → customer | Cost of Goods Sold (product/category expense account) | V |
| Customer return | customer → stock | V | mirror of the delivery entry, else COGS |
| Consumption | stock → inventory-loss/production location (not scrap, not count) | purpose account → category consumption account → location account → expense | V |
| Consumption return | back from such a location | V | mirror of the consumption entry |
| Inventory decrease | inventory count (`is_inventory`) | Adjustment Loss | V |
| Inventory increase | inventory count | V | Adjustment Gain |
| Scrap | scrap order / scrap location | Scrap Expense → scrap location account → Loss → expense | V |
| Internal transfer | between internal locations | none, unless the locations map to different inventory accounts: destination account | source account |
| Other in/out | production output, inter-company transit | V / location account or Stock Output | location account or Stock Input / V |
| Revaluation | layer without quantity (cost change, landed cost, vendor-bill price difference) | by sign: V / Stock Input (or Gain/Loss for cost changes) | |

Amounts always come from Odoo's valuation layer (§7). A multi-product operation gives one entry, with one debit and one credit line per product movement.

## 5. Reports and reconciliation

### 5.1 Analysis (*Accounting → Reporting → Manual Inventory Accounting → Analysis*, also under *Inventory → Reporting*)

Pivot, graph and list views over all accounting events.

* **Filters / group-by:** date, product, product category, operation type, warehouse, company, accounting journal, accounting status, expense account, debit/credit account, consumption purpose, operation (receipts, consumption, deliveries, scrap, adjustments), amount differences.
* **Measures:** quantity received, consumed, scrapped, delivered and adjusted, valuation, signed valuation, accounted amount.
* **Columns:** journal entry reference, debit and credit accounts.
* The **To Account** filter lists outstanding accounting transactions.

### 5.2 Reconciliation (*… → Reconciliation*)

Choose a company and a period, then **Run Reconciliation** (and **Print PDF**). Each line is classified as **Genuine Outstanding** (normal pending work), **Accounting Error**, **To Review** or **Reconciled**.

| # | Check | Classification |
|---|---|---|
| 1 | Validated stock movements without journal entry (including reversed and not re-booked) | Outstanding |
| 2 | Inventory entries with journal items lacking a stock reference, or referencing an undone move | Error |
| 2 | Postings on inventory valuation accounts made outside the module (opening balances, manual JEs) | To Review |
| 3 | Same movement accounted more than once (posted, net of reversal pairs) | Error |
| 4 | Draft entries awaiting posting | Outstanding |
| 5 | Stock Interim (Received/Delivered) balances awaiting clearance by vendor bills or customer invoices | Outstanding |
| 6a | Entry amount ≠ stock valuation (manager override) | Error |
| 6b | Per inventory account: stock valuation (valuation layers) vs ledger balance. The part explained by pending/draft movements is *Outstanding*; any unexplained remainder is an *Error*. | Outstanding / Error / Reconciled |

### 5.3 Audit trail

* *Manual Inventory → Audit Log* (also on each event and each entry). It records entry created (accounts and amount), default account replaced in the wizard (old → new), valuation amount overridden, account/amount/analytic edited on the draft entry, posted, reset to draft, cancelled, draft deleted, reversed, excluded and restored. Each record holds the user and timestamp. Log records cannot be modified or deleted.
* On the operation (*Inventory Accounting* tab) you can see each entry's number, accounting date, total debit and credit, status, the user who generated it and the creation time.
* *Inventory → Operations*, filter **Inventory Entry to Create**, plus the optional *Inventory Accounting* column on the transfers list. There is also a printable **Inventory Accounting Summary** per operation (*Print* menu).

## 6. Security

| Group | Rights |
|---|---|
| Manual Inventory Accounting / **User** (implied by *Invoicing / Billing*) | See accounting status and events; open the wizard; create draft entries; post if their accounting rights allow it. |
| Manual Inventory Accounting / **Manager** (implied by *Accounting Administrator*) | Everything above, plus: configure purposes, override valuation amounts, reverse from the operation, exclude/restore events, register history. |
| Inventory users | Read purposes and events (to choose a purpose on transfers); no accounting buttons. |

Multi-company record rules apply to events, purposes, purpose accounts and audit logs. The wizard only accepts accounts and journals of the operation's company, and only non-deprecated accounts and active journals.

## 7. How the module interacts with Odoo's valuation and accounting engines

1. **Valuation is Odoo's.** When a move is validated, `stock.move._action_done()` creates `stock.valuation.layer` records for every storable product, manual or automated. Standard price, the AVCO weighted average and FIFO layer consumption (including multi-layer FIFO, negative-stock vacuum, landed costs and vendor-bill price differences) are all computed there. Odoo then posts a journal entry **only** for automated categories (`_validate_accounting_entries`, gated by `valuation == 'real_time'`).
2. **The module listens to layer creation.** Right after a layer is created, the module checks the category in the layer's company. If it is *Manual* and the module is enabled, it stores an `mia.stock.event` with the layer's quantity and value, a snapshot of the cost method, the stock move, the operation, the locations, the partner and the purpose. Automated layers are ignored, so nothing is ever posted twice.
3. **Historical values.** The amount proposed is the layer value from validation time. A later cost change creates a *new* revaluation layer and event; the old one is never recalculated.
4. **Entry creation** uses the standard `account.move` ORM: `move_type = entry`, the chosen journal and date, balanced lines carrying product, quantity, unit and the event. Posting uses `action_post()`, so lock dates, journal sequences, posting rights and audit rules all apply unchanged.
5. **Reversal** uses the standard `account.move.reversal` wizard and `_reverse_moves()`. The reversal's lines keep the event link, and the event status follows the reversal's posting.
6. Odoo core files are not modified. Everything works through inheritance, so the module is upgrade safe.

## 8. Limitations and design decisions

* **FIFO detail:** Odoo 18 stores the *total* value of a FIFO out-layer, not which in-layers it consumed. The module uses that total, which is exact (e.g. 100 × 3,000 + 20 × 3,500 = 370,000). The unit cost shown is the effective average of the consumed layers.
* **Internal transfers** have no valuation layer in Odoo. When location accounts differ, the transfer is valued at the product's Odoo unit cost at the moment of the transfer, and that value is stored on the event.
* **Customer deliveries:** for manual categories Odoo does not post anglo-saxon COGS lines on invoices, so the module books COGS directly (Dr COGS / Cr Inventory). Choose the Stock Output account in the wizard if you prefer to clear COGS through the interim account.
* **Done operations cannot be cancelled in Odoo.** Corrections go through a stock return (new event) and/or an accounting reversal, as described in §3.5.
* One journal entry is created per wizard. To use separate journals for different categories, account those movements separately (select them in *Movements to Account*).
