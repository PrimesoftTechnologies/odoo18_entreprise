from odoo import api, fields, models, tools


class TraLiteReceiptInvoiceReport(models.Model):
    _name = 'tra.lite.receipt.invoice.report'
    _description = 'TRA Receipts and Invoices Without Receipt'
    _auto = False
    _order = 'doc_date desc, id desc'

    doc_type = fields.Selection(
        selection=[
            ('receipt', 'TRA Receipt'),
            ('invoice_no_receipt', 'Invoice Without Receipt'),
        ],
        string='Type',
        readonly=True,
    )
    status = fields.Selection(
        selection=[
            ('success', 'Receipt Generated'),
            ('pending', 'Result Unknown'),
            ('failed', 'Receipt Failed'),
            ('no_receipt', 'No Receipt'),
        ],
        string='Status',
        readonly=True,
    )
    doc_date = fields.Date(string='Date', readonly=True)
    invoice_number = fields.Char(string='Invoice #', readonly=True)
    receipt_number = fields.Char(string='TRA Receipt #', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Customer', readonly=True)
    customer_name = fields.Char(string='Customer Name', readonly=True)
    move_id = fields.Many2one('account.move', string='Invoice', readonly=True)
    receipt_id = fields.Many2one('tra.lite.receipt', string='TRA Receipt', readonly=True)
    company_id = fields.Many2one('res.company', string='Company', readonly=True)
    currency_id = fields.Many2one('res.currency', string='Currency', readonly=True)
    total_amount = fields.Monetary(string='Total Amount', currency_field='currency_id', readonly=True)
    total_vat = fields.Monetary(string='Total VAT', currency_field='currency_id', readonly=True)

    def action_open_source(self):
        self.ensure_one()
        if self.receipt_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'tra.lite.receipt',
                'res_id': self.receipt_id.id,
                'view_mode': 'form',
                'target': 'current',
            }
        if self.move_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'account.move',
                'res_id': self.move_id.id,
                'view_mode': 'form',
                'target': 'current',
            }
        return False

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                SELECT
                    ROW_NUMBER() OVER (ORDER BY combined.doc_date DESC NULLS LAST, combined.sort_key DESC) AS id,
                    combined.doc_type,
                    combined.status,
                    combined.doc_date,
                    combined.invoice_number,
                    combined.receipt_number,
                    combined.partner_id,
                    combined.customer_name,
                    combined.move_id,
                    combined.receipt_id,
                    combined.company_id,
                    combined.currency_id,
                    combined.total_amount,
                    combined.total_vat
                FROM (
                    SELECT
                        'receipt'::varchar AS doc_type,
                        r.status::varchar AS status,
                        COALESCE(r.receipt_date::date, m.invoice_date) AS doc_date,
                        COALESCE(r.trader_invoice_no, m.name) AS invoice_number,
                        r.receipt_number AS receipt_number,
                        m.partner_id AS partner_id,
                        COALESCE(r.customer_name, p.name) AS customer_name,
                        r.move_id AS move_id,
                        r.id AS receipt_id,
                        COALESCE(r.company_id, m.company_id) AS company_id,
                        COALESCE(r.currency_id, m.currency_id) AS currency_id,
                        COALESCE(r.total_amount, 0.0) AS total_amount,
                        COALESCE(r.total_vat, 0.0) AS total_vat,
                        (r.id * 10 + 1)::bigint AS sort_key
                    FROM tra_lite_receipt r
                    LEFT JOIN account_move m ON m.id = r.move_id
                    LEFT JOIN res_partner p ON p.id = m.partner_id

                    UNION ALL

                    SELECT
                        'invoice_no_receipt'::varchar AS doc_type,
                        'no_receipt'::varchar AS status,
                        m.invoice_date AS doc_date,
                        m.name AS invoice_number,
                        NULL::varchar AS receipt_number,
                        m.partner_id AS partner_id,
                        p.name AS customer_name,
                        m.id AS move_id,
                        NULL::integer AS receipt_id,
                        m.company_id AS company_id,
                        m.currency_id AS currency_id,
                        m.amount_total AS total_amount,
                        m.amount_tax AS total_vat,
                        (m.id * 10 + 2)::bigint AS sort_key
                    FROM account_move m
                    LEFT JOIN res_partner p ON p.id = m.partner_id
                    WHERE m.move_type = 'out_invoice'
                      AND m.state = 'posted'
                      AND NOT EXISTS (
                          SELECT 1
                          FROM tra_lite_receipt r2
                          WHERE r2.move_id = m.id
                      )
                ) AS combined
            )
        """)