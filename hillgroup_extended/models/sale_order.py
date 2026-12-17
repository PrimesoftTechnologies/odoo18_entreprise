from odoo import models

# Export columns that show the helpers' names: "Helpers", "Helpers/Display Name", "Helpers/Helper Name".
HELPER_NAME_PATHS = (
    ['sale_helper_ids'],
    ['sale_helper_ids', 'display_name'],
    ['sale_helper_ids', 'name'],
)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _export_rows(self, fields, *, _is_toplevel_call=True):
        """Export the helpers of an order in one comma-separated cell instead of one row each.

        ``sale_helper_ids`` comes from the ``helper_sales`` module; without it nothing changes.
        Import-compatible exports already use a single cell in standard Odoo.
        """
        helper_columns = [i for i, path in enumerate(fields) if path in HELPER_NAME_PATHS]
        if (
            not helper_columns
            or 'sale_helper_ids' not in self._fields
            or self.env.context.get('import_compat', True)
        ):
            return super()._export_rows(fields, _is_toplevel_call=_is_toplevel_call)

        # The extra leading database ID is only filled on the first row of each order, which
        # tells where to write the helpers when other columns (e.g. order lines) add rows.
        other_fields = [path for path in fields if path not in HELPER_NAME_PATHS]
        rows = super()._export_rows([['.id']] + other_fields, _is_toplevel_call=_is_toplevel_call)
        helpers = {
            str(order.id): ','.join(order.sale_helper_ids.mapped('display_name'))
            for order in self
        }
        result = []
        for order_id, *row in rows:
            for column in helper_columns:
                row.insert(column, helpers.get(order_id, ''))
            result.append(row)
        return result
