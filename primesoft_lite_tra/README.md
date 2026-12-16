# Primesoft Lite TRA EFD (Odoo 18)

Lightweight TRA receipt integration for the **TRA Simon API** (Basic Auth, JSON).
Independent of `primesoft_tra` (Zalongwa): all models use the `tra.lite.*` prefix and all
added fields `tralite_*`, so the two modules can be installed side by side, but only one
should issue receipts for a given company.

## What it does
| Area | API call | Odoo |
|---|---|---|
| Receipt from invoice | `POST /invoices` or `POST /generate-invoices` | Button on the invoice, or automatic on confirmation |
| Check a receipt | `GET /invoices/{id}`, fallback `GET /invoices` | Check Status button, hourly cron |
| Odoo vs provider | `GET /invoices` | Dashboard panel |
| Z-Reports | `GET /zreports?date=` | Wizard, dashboard button, daily cron |
| Periodic report | `GET /periodic-reports?from=&to=` | Wizard, stored with raw JSON |

Also: QR code on the invoice PDF, printable receipt, dashboard (attention cards, 14-day trend,
tax-code breakdown, latest issues, connection and last reports).

## Animated receipt after Generate
After a successful **Generate TRA Receipt** (confirm popup, or replacement) the usual green
"TRA Receipt Generated" pop-in is shown, then a "Receipt generated" card slides in on the right and
the TRA receipt (receipt number, verification code, items, VAT, QR) slides out beneath it. The card stays
until **Done**; **Print** opens the PDF receipt. Failed or unknown results only show the normal notification.
Files: `static/src/js|xml|scss/tra_lite_receipt_popup.*`, `_tralite_receipt_snapshot` in `models/account_move.py`.
Tune timing in `tra_lite_receipt_popup.js` and `--ptr-print` in the scss.

## Install
```bash
pip install qrcode[pil] requests
```
Add to the addons path, update the apps list, install **Primesoft Lite TRA EFD**.
Then: **TRA Lite → Configuration → API Settings**, enter username and password, **Test Connection**.
The module installs with placeholder credentials (`CHANGE_ME`).

## Setup
1. **Taxes**: set *TRA Tax Code* (A Standard 18%, B Special Rate, C Zero Rated, D Special Relief,
   E Exempted). 18% taxes default to A. Every 0% tax needs its code.
2. **Customers**: TIN (9 digits) on the customer form. Without a TIN the phone number is sent as ID type 6.
3. **Receipt Endpoint**: Standard (`/invoices`, sends items) or Simple (`/generate-invoices`, totals
   only; needs Company TIN).

## Safety rules built in
- A timeout, 5xx or unreadable answer creates a receipt with status **Result Unknown** and blocks a
  second send until *Check Status* resolves it (or a manager uses *Mark as Failed*).
- Auth errors and 4xx answers are recorded as **Failed** and can be retried.
- Credit notes and negative lines are refused (the API collection has no way to send them).
- Real credentials are never stored in the code or data files.

## Assumptions to confirm with the provider (the Postman collection has no sample responses)
1. **Response format** of `POST /invoices`: receipt number, verification code, link/QR and status keys
   are read tolerantly (`models/tra_lite_utils.py`, key lists at the top of `tra_lite_receipt.py`).
   The raw response is saved on every receipt. Tighten the key lists once real responses are known.
2. **Amounts** are sent tax-inclusive (`unitPrice` and `amount` are gross; discount is 0 because the
   line discount is already inside `amount`).
3. **Tax codes** are letters A to E; **custIdType** follows TRA: 1 TIN, 2 Driving Licence, 3 Voters,
   4 Passport, 5 NIDA, 6 Telephone (only 1 and 6 are used).
4. **Payment types**: CASH, CHEQUE, CCARD, EMONEY, INVOICE.
5. `GET /invoices/{id}`: `{id}` is taken as the provider id from the issue response, else the trader
   invoice number (with `/` replaced by `-`).
6. Simple endpoint: `gross_amount` is sent as amount excluding VAT, `grand_total` including VAT.
7. `GET /invoices` is assumed to return all invoices (not paginated). If it paginates, the dashboard
   comparison shows partial counts.
8. Receipts are issued in the invoice currency with `exchangeRate`; confirm the provider accepts non-TZS.

## Testing checklist
- Test Connection → Connected
- Invoice with 18% tax and a TIN customer → Generate TRA Receipt → Success, QR visible
- Wrong password → Failed with a clear message, retry possible
- Stop the network mid-request → Result Unknown, Generate button hidden, Check Status resolves
- Sync Z-Reports for yesterday and today; open the raw JSON to confirm key names
