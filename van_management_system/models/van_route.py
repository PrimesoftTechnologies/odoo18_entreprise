# -*- coding: utf-8 -*-

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class VanRoute(models.Model):
    _name = "van.route"
    _description = "Van Distribution Route"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "route_date desc, id desc"

    name = fields.Char(string="Route Reference", 
    required=True, 
    copy=False, 
    readonly=True, 
    default=lambda self: _("New"), 
    tracking=True)
    
    route_date = fields.Date(string="Route Date", required=True, default=fields.Date.context_today, tracking=True)
    company_id = fields.Many2one("res.company", string="Company", required=True, default=lambda self: self.env.company, readonly=True)

    van_id = fields.Many2one("fleet.vehicle", string="Van", required=True, tracking=True, domain=[("is_van", "=", True), ("van_active", "=", True)])
    salesman_id = fields.Many2one("res.users", string="Salesman", related="van_id.van_salesman_id", store=True, readonly=True)
    supervisor_id = fields.Many2one("res.users", string="Supervisor", related="van_id.van_supervisor_id", store=True, readonly=True)
    
    # POS Config iliyounganishwa na gari hili
    pos_config_id = fields.Many2one("pos.config", related="van_id.van_pos_config_id", string="POS Config", store=True, readonly=True)
    
    # Imewashwa ku-support Many2many pos_session_ids
    pos_session_ids = fields.Many2many("pos.session", string="POS Sessions", readonly=True, copy=False)
    # Kwa ajili ya backward compatibility kama kuna sehemu inahitaji session ya kwanza
    pos_session_id = fields.Many2one("pos.session", string="Primary POS Session", compute="_compute_primary_pos_session", store=True, readonly=True, copy=False)

    start_location = fields.Char(string="Start Location", required=True, tracking=True)
    end_location = fields.Char(string="End Location", tracking=True)

    internal_transfer_id = fields.Many2one("stock.picking", string="Internal Transfer", tracking=True)
    stock_transfer_id = fields.Many2one(
        "van.stock.transfer",
        string="Stock Transfer",
        tracking=True,
        index=True,
        ondelete="set null",
    )
    internal_transfer_state = fields.Selection(related="internal_transfer_id.state", string="Transfer Status", readonly=True)

    product_line_ids = fields.One2many("van.route.product", "route_id", string="Products", copy=False)
    product_count = fields.Integer(string="Products", compute="_compute_product_count")
    total_expected_revenue = fields.Float(string="Expected Revenue", compute="_compute_total_expected_revenue")

    state = fields.Selection([
        ("draft", "Draft"),
        ("in_progress", "In Progress"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    ], string="Status", default="draft", required=True, tracking=True)

    note = fields.Text(string="Notes")

    @api.depends("pos_session_ids")
    def _compute_primary_pos_session(self):
        for route in self:
            route.pos_session_id = route.pos_session_ids[:1] if route.pos_session_ids else False

    @api.depends("product_line_ids")
    def _compute_product_count(self):
        for route in self:
            route.product_count = len(route.product_line_ids)

    @api.depends("product_line_ids.expected_revenue")
    def _compute_total_expected_revenue(self):
        for route in self:
            route.total_expected_revenue = sum(route.product_line_ids.mapped("expected_revenue"))

    # ------------------------------------------------------------------
    # BLOCK NEW ROUTE WHILE PREVIOUS POS SESSION IS NOT CLOSED
    # ------------------------------------------------------------------
    @api.model
    def _get_van_open_pos_sessions(self, van, exclude_routes=None):
        """Return every POS session of this van that is not yet closed.

        Covers: the POS config(s) linked to the van, and the sessions
        attached to any previous route of the van.
        """
        Session = self.env["pos.session"].sudo()
        config_ids = set()
        if van.van_pos_config_id:
            config_ids.add(van.van_pos_config_id.id)
        config_ids |= set(
            self.env["pos.config"].sudo().search([
                ("is_van_pos", "=", True),
                ("van_id", "=", van.id),
            ]).ids
        )

        sessions = Session.browse()
        if config_ids:
            sessions |= Session.search([
                ("config_id", "in", list(config_ids)),
                ("state", "!=", "closed"),
            ])

        route_domain = [("van_id", "=", van.id)]
        if exclude_routes:
            route_domain.append(("id", "not in", exclude_routes.ids))
        previous_routes = self.sudo().search(route_domain)
        sessions |= previous_routes.mapped("pos_session_ids").filtered(
            lambda s: s.state != "closed"
        )
        return sessions

    @api.model
    def _check_van_can_start_new_route(self, van, exclude_routes=None):
        """Raise UserError if the van still has an unfinished route or a POS
        session that has not been closed."""
        if not van:
            return True

        domain = [
            ("van_id", "=", van.id),
            ("state", "=", "in_progress"),
        ]
        if exclude_routes:
            domain.append(("id", "not in", exclude_routes.ids))
        active_route = self.sudo().search(domain, limit=1)
        if active_route:
            raise UserError(_(
                "Van %(van)s already has an active route (%(route)s). "
                "Complete that route and close its POS session before "
                "starting another route.",
                van=van.display_name,
                route=active_route.name,
            ))

        open_sessions = self._get_van_open_pos_sessions(van, exclude_routes)
        if open_sessions:
            raise UserError(_(
                "You cannot start a new route for van %(van)s because the "
                "previous POS session is not closed yet: %(sessions)s.\n"
                "Please close the POS session first (Close Register), then "
                "try again.",
                van=van.display_name,
                sessions=", ".join(open_sessions.mapped("name")),
            ))
        return True

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("state") == "in_progress" and vals.get("van_id"):
                self._check_van_can_start_new_route(
                    self.env["fleet.vehicle"].browse(vals["van_id"])
                )
            if not vals.get("name") or vals.get("name") == _("New"):
                vals["name"] = self.env["ir.sequence"].next_by_code("van.route") or _("New")
            if not vals.get("company_id"):
                vals["company_id"] = self.env.company.id
        return super().create(vals_list)

    def action_start(self):
        for route in self:
            if route.state != "draft":
                raise UserError(_("Only Draft routes can be started."))
            self._check_van_can_start_new_route(route.van_id, exclude_routes=route)
            route.state = "in_progress"
        return True

    def action_start_pos_session(self):
        self.ensure_one()
        if not self.pos_config_id:
            raise UserError(_("No POS Configuration is linked to this Van! Please configure it in the Fleet settings."))
        
        if self.state != "in_progress":
            raise UserError(_("Start the route first before opening the POS session."))

        # Tafuta session iliyo wazi au fungua mpya kwa ajili ya salesman au config hii
        session = self.env['pos.session'].search([
            ('config_id', '=', self.pos_config_id.id),
            ('state', 'in', ('opening_control', 'opened', 'new'))
        ], limit=1)

        # Session iliyo wazi ikiwa ya route nyingine -> usiichanganye
        if session:
            other_route = self.sudo().search([
                ('id', '!=', self.id),
                ('pos_session_ids', 'in', session.id),
            ], limit=1)
            if other_route:
                raise UserError(_(
                    "POS session %(session)s is still open and belongs to route %(route)s. "
                    "Close that POS session first before using this van on another route.",
                    session=session.name,
                    route=other_route.name,
                ))

        if not session:
            session = self.env['pos.session'].create({
                'config_id': self.pos_config_id.id,
                'user_id': self.salesman_id.id if self.salesman_id else self.env.user.id,
            })
            
        # Ongeza kwenye session IDs zilizopo (Many2many) kama haipo bago
        if session.id not in self.pos_session_ids.ids:
            self.pos_session_ids = [(4, session.id)]

        # Peleka mtumiaji moja kwa moja kwenye skrini ya POS (POS UI) pamoja na session_id na config_id
        return {
            'type': 'ir.actions.act_url',
            'url': f'/pos/ui?config_id={self.pos_config_id.id}&session_id={session.id}',
            'target': 'self',
        }

    def action_complete(self):
        self.ensure_one()
        if self.state != "in_progress":
            raise UserError(_("Only routes In Progress can be completed."))
            
        return {
            "type": "ir.actions.act_window",
            "name": _("Complete Route Details"),
            "res_model": "van.route.complete.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_route_id": self.id},
        }

    def action_cancel(self):
        for route in self:
            if route.state == "completed":
                raise UserError(_("A completed route cannot be cancelled."))
            route.state = "cancelled"
        return True


class VanRouteProduct(models.Model):
    _name = "van.route.product"
    _description = "Van Route Product"
    _order = "id"

    route_id = fields.Many2one("van.route", string="Route", required=True, ondelete="cascade", index=True)
    move_id = fields.Many2one("stock.move", string="Stock Move", readonly=True, ondelete="set null")
    product_id = fields.Many2one("product.product", string="Product", required=True, index=True)
    quantity = fields.Float(string="Quantity", readonly=True, digits="Product Unit of Measure")
    approved_quantity = fields.Float(string="Approved Quantity", readonly=True, digits="Product Unit of Measure")
    
    # Sehemu mpya ya kufuatilia mauzo ya sehemu (Partial Sales) na kilichobaki kutoka session zote
    sold_quantity = fields.Float(string="Sold Quantity", compute="_compute_sold_quantity", store=True, digits="Product Unit of Measure", help="Total quantity sold via POS for this route.")
    remaining_quantity = fields.Float(string="Remaining Quantity", compute="_compute_sold_quantity", store=True, digits="Product Unit of Measure", help="Remaining stock in van to be sold in next sessions.")

    sales_price = fields.Float(string="Sales Price", digits="Product Price")
    expected_revenue = fields.Float(string="Expected Revenue", compute="_compute_expected_revenue", store=True, readonly=True, digits="Product Price")
    product_uom_id = fields.Many2one("uom.uom", string="Unit", related="move_id.product_uom", readonly=True)

    @api.depends("approved_quantity", "sales_price")
    def _compute_expected_revenue(self):
        for line in self:
            line.expected_revenue = line.approved_quantity * line.sales_price

    @api.depends("route_id.pos_session_ids", "route_id.pos_session_ids.state", "approved_quantity")
    def _compute_sold_quantity(self):
        for line in self:
            sold = 0.0
            if line.route_id.pos_session_ids:
                # Kukusanya mauzo yote kutoka kwenye POS orders za sessions zote zilizounganishwa
                orders = self.env["pos.order"].search([
                    ("session_id", "in", line.route_id.pos_session_ids.ids),
                    ("state", "in", ("paid", "done", "invoiced"))
                ])
                for order in orders:
                    for order_line in order.lines:
                        if order_line.product_id == line.product_id:
                            sold += order_line.qty
            
            line.sold_quantity = sold
            line.remaining_quantity = max(0.0, line.approved_quantity - sold)


# ============================================================================
# COMPLETE ROUTE WIZARD (Inachota Multiple POS Sessions za Salesman na Kujaza Actual Sales)
# ============================================================================

class VanRouteCompleteWizard(models.TransientModel):
    _name = "van.route.complete.wizard"
    _description = "Complete Route Wizard"

    route_id = fields.Many2one("van.route", string="Sales Route", required=True)
    salesman_id = fields.Many2one("res.users", related="route_id.salesman_id", readonly=True)
    end_location = fields.Char(string="End Location", required=True)
    
    # Imebadilishwa kuwa Many2many (pos_session_ids) ili kuchagua session nyingi
    pos_session_ids = fields.Many2many(
        "pos.session", 
        string="POS Sessions", 
        required=True, 
        tracking=True,
        domain="[('user_id', '=', salesman_id)]"
    )
    
    route_reference = fields.Char(string="Route Reference / ID", related="route_id.name", readonly=True)

    def action_confirm_complete_route(self):
        self.ensure_one()
        
        if self.pos_session_ids:
            session_names = []
            for session in self.pos_session_ids:
                pos_name = session.name.strip()
                session_names.append(pos_name)
                
                existing = self.env["van.retirement.route"].search([
                    ("pos_session_ref", "ilike", pos_name),
                    ("state", "in", ("submitted", "approved", "done")),
                    ("route_id", "!=", self.route_id.id)
                ], limit=1)
                
                if existing:
                    raise ValidationError(_(
                        f"POS ID / Session '{pos_name}' Sorry! This POS ID is already used in another "
                        f"Retirement record (Ref: {existing.name}). Not allowed to complete!"
                    ))
            
            combined_session_ref = ", ".join(session_names)
        else:
            combined_session_ref = ""

        route = self.route_id
        
        route.write({
            "end_location": self.end_location,
            "state": "completed",
            "pos_session_ids": [(6, 0, self.pos_session_ids.ids)],
        })

        retirement = self.env["van.retirement.route"].search([("route_id", "=", route.id)], limit=1)
        if not retirement:
            retirement = self.env["van.retirement.route"].create({
                "route_id": route.id,
                "route_date": route.route_date,
                "company_id": route.company_id.id,
                "pos_session_ref": combined_session_ref,
            })
        else:
            retirement.write({"pos_session_ref": combined_session_ref})

        if self.pos_session_ids and retirement.product_line_ids:
            sold_quantities = {}
            pos_orders = self.env["pos.order"].search([("session_id", "in", self.pos_session_ids.ids)])
            
            for order in pos_orders:
                for line in order.lines:
                    prod = line.product_id
                    if prod:
                        sold_quantities[prod.id] = sold_quantities.get(prod.id, 0.0) + line.qty

            for ret_line in retirement.product_line_ids:
                prod_id = ret_line.product_id.id
                if prod_id in sold_quantities:
                    ret_line.write({"actual_quantity": sold_quantities[prod_id]})

        return {
            "type": "ir.actions.act_window",
            "name": _("Van Route Retirement"),
            "res_model": "van.retirement.route",
            "view_mode": "form",
            "res_id": retirement.id,
            "target": "current",
        }