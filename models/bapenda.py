"""The regional (Bapenda) activities of a company.

In the settings a company picks its activities and the sales tax of each. That tax decides which report a sale
belongs to; the report's columns follow the accounts booked with it.
"""

from odoo import Command, api, fields, models
from odoo.exceptions import ValidationError

class BapendaTax(models.Model):
    _name = "l10n_id.bapenda.tax"
    _description = "Bapenda Return"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    report_ids = fields.Many2many("account.report", string="Reports")
    menu_ids = fields.Many2many("ir.ui.menu", string="Report Menus")

    _code_unique = models.Constraint("UNIQUE(code)", "A Bapenda return code can only be used once.")

    @api.model
    def _sync_menus(self):
        """Show the report menus of the returns that at least one company files."""
        used = self.env["l10n_id.bapenda.line"].sudo().search(
            [("company_id.l10n_id_pajak_bapenda", "=", True)]).bapenda_tax_id
        # Without active_test=False the hidden menus are left out and can never be shown again.
        for bapenda_tax in self.sudo().with_context(active_test=False).search([]):
            bapenda_tax.menu_ids.active = bapenda_tax in used


class BapendaLine(models.Model):
    _name = "l10n_id.bapenda.line"
    _description = "Bapenda Activity of a Company"
    _order = "bapenda_tax_id"

    company_id = fields.Many2one(
        "res.company", required=True, ondelete="cascade", default=lambda self: self.env.company)
    bapenda_tax_id = fields.Many2one("l10n_id.bapenda.tax", "Activity", required=True, ondelete="restrict")
    tax_id = fields.Many2one("account.tax", "Sales Tax", ondelete="restrict", context={"active_test": False})
    old_tax_ids = fields.Many2many(
        "account.tax", "l10n_id_bapenda_line_old_tax_rel", "line_id", "tax_id", string="Earlier Taxes",
        context={"active_test": False},
        help="Taxes used before, for example at an older rate. Their sales stay in the report. "
             "Remove one that was chosen by mistake.")

    _activity_unique = models.Constraint(
        "UNIQUE(company_id, bapenda_tax_id)", "Each activity is listed once per company, with one tax.")

    @api.constrains("company_id", "bapenda_tax_id", "tax_id", "old_tax_ids")
    def _check_taxes(self):
        for line in self:
            taxes = line.tax_id | line.old_tax_ids
            for tax in taxes:
                if tax.type_tax_use != "sale":
                    raise ValidationError(self.env._("Tax %s is not a sales tax.", tax.name))
                if tax.company_id not in line.company_id.sudo().parent_ids:
                    raise ValidationError(self.env._(
                        "Tax %(tax)s does not belong to %(company)s.", tax=tax.name, company=line.company_id.name))
            other = self.sudo().search([
                ("bapenda_tax_id", "!=", line.bapenda_tax_id.id),
                "|", ("tax_id", "in", taxes.ids), ("old_tax_ids", "in", taxes.ids)], limit=1)
            if other:
                shared = taxes & (other.tax_id | other.old_tax_ids)
                raise ValidationError(self.env._(
                    "Tax %(tax)s is already used for %(activity)s. Each activity needs its own tax.",
                    tax=shared[:1].name, activity=other.bapenda_tax_id.name))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        self.env["l10n_id.bapenda.tax"]._sync_menus()
        return lines

    def write(self, vals):
        previous = {line: line.tax_id for line in self} if "tax_id" in vals else {}
        result = super().write(vals)
        for line, tax in previous.items():
            if tax == line.tax_id:
                continue
            if line.tax_id in line.old_tax_ids:
                line.old_tax_ids = [Command.unlink(line.tax_id.id)]
            # A replaced tax that already has sales stays in the report.
            if tax and self.env["account.move.line"].sudo().search_count([("tax_ids", "in", tax.ids)], limit=1):
                line.old_tax_ids = [Command.link(tax.id)]
        self.env["l10n_id.bapenda.tax"]._sync_menus()
        return result

    def unlink(self):
        result = super().unlink()
        self.env["l10n_id.bapenda.tax"]._sync_menus()
        return result


class AccountTax(models.Model):
    _inherit = "account.tax"

    l10n_id_bapenda_line_ids = fields.One2many("l10n_id.bapenda.line", "tax_id")
    l10n_id_bapenda_old_line_ids = fields.Many2many(
        "l10n_id.bapenda.line", "l10n_id_bapenda_line_old_tax_rel", "tax_id", "line_id")
    l10n_id_bapenda_tax_id = fields.Many2one(
        "l10n_id.bapenda.tax", "Bapenda Return", compute="_compute_l10n_id_bapenda_tax_id", store=True,
        help="Set from the Pajak Bapenda activities in the Accounting settings.")

    @api.depends("l10n_id_bapenda_line_ids.bapenda_tax_id", "l10n_id_bapenda_old_line_ids.bapenda_tax_id")
    def _compute_l10n_id_bapenda_tax_id(self):
        for tax in self:
            lines = tax.sudo().l10n_id_bapenda_line_ids | tax.sudo().l10n_id_bapenda_old_line_ids
            tax.l10n_id_bapenda_tax_id = lines.bapenda_tax_id[:1]
