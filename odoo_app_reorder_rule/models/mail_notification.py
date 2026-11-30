import logging

from odoo import api, models
from odoo.tools import html2plaintext

_logger = logging.getLogger(__name__)


class MailNotification(models.Model):
    _inherit = "mail.notification"

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if not self.env.context.get("reorder_alert_skip_generic"):
            try:
                with self.env.cr.savepoint():
                    records._reorder_alert_push_generic()
            except Exception:
                _logger.exception("Reorder alert: generic notification push failed")
        return records

    def _reorder_alert_push_generic(self):
        """Send a live pop-up + sound to every user that gets an Inbox notification."""
        seen = set()
        for notif in self.sudo():
            if notif.notification_type != "inbox" or not notif.res_partner_id:
                continue
            message = notif.mail_message_id
            if not message:
                continue
            partner = notif.res_partner_id
            if message.author_id and message.author_id == partner:
                continue
            key = (message.id, partner.id)
            if key in seen:
                continue
            seen.add(key)
            author = message.author_id.name or message.email_from or ""
            title = message.record_name or message.subject or author or "New notification"
            if author and title != author:
                title = "%s - %s" % (author, title)
            body = html2plaintext(message.body or "").strip()
            payload = {
                "title": title,
                "message": body[:200],
                "res_model": message.model or False,
                "res_id": message.res_id or False,
            }
            self.env["bus.bus"]._sendone(partner, "reorder_alert_generic", payload)
