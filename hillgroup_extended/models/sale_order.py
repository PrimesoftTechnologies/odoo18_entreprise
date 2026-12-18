from odoo import models

# Many2many fields of the ``helper_sales`` module exported as one comma-separated cell per order.
SINGLE_CELL_FIELDS = ('sale_helper_ids', 'driver_ids')


def _single_cell_field(path):
    """Field name if ``path`` is an export column showing the people's names, e.g. "Helpers",
    "Helpers/Display Name" or "Helpers/Helper Name" (same for Drivers); otherwise None."""
    if path and path[0] in SINGLE_CELL_FIELDS and path[1:] in ([], ['display_name'], ['name']):
        return path[0]
    return None


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _export_rows(self, fields, *, _is_toplevel_call=True):
        """Export the helpers and drivers of an order in one comma-separated cell instead of one
        row each.

        Both fields come from the ``helper_sales`` module; without it nothing changes.
        Import-compatible exports already use a single cell in standard Odoo.
        """
        columns = {
            i: fname for i, path in enumerate(fields)
            if (fname := _single_cell_field(path)) and fname in self._fields
        }
        if not columns or self.env.context.get('import_compat', True):
            return super()._export_rows(fields, _is_toplevel_call=_is_toplevel_call)

        # The extra leading database ID is only filled on the first row of each order, which
        # tells where to write the names when other columns (e.g. order lines) add rows.
        other_fields = [path for i, path in enumerate(fields) if i not in columns]
        rows = super()._export_rows([['.id']] + other_fields, _is_toplevel_call=_is_toplevel_call)
        names = {
            (str(order.id), fname): ','.join(order[fname].mapped('display_name'))
            for order in self for fname in set(columns.values())
        }
        result = []
        for order_id, *row in rows:
            for i, fname in sorted(columns.items()):
                row.insert(i, names.get((order_id, fname), ''))
            result.append(row)
        return result
