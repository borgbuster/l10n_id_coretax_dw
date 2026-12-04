"""Object code on bill lines, and what happens to a bill's e-Bukti when it is posted, reset or locked."""

from odoo import Command, api, fields, models
from odoo.exceptions import UserError

from .account_tax import OBJECT_REQUIRED_TYPES, OBJECT_TYPES
from .coretax_tools import digits

# A change to any of these on a bill with a filed e-Bukti is refused.
LOCKED_LINE_FIELDS = (
    "account_id", "amount_currency", "balance", "credit", "debit", "discount", "partner_id", "price_unit",
    "product_id", "quantity", "tax_base_amount", "tax_ids", "tax_line_id", "coretax_object_id",
)
LOCKED_MOVE_FIELDS = ("currency_id", "date", "invoice_date", "partner_id", "state")
# Documents that get their e-Bukti when posted. Credit notes are not handled yet.
EBUKTI_MOVE_TYPES = ("in_invoice", "in_receipt")


def _snapshot(records, field_names):
    return {record.id: [record[name] for name in field_names] for record in records}


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    coretax_needs_object = fields.Boolean("Needs an object code", compute="_compute_coretax_needs_object")
    coretax_object_id = fields.Many2one(
        "l10n_id.coretax.object",
        "Coretax Object Code",
        compute="_compute_coretax_object_id",
        store=True,
        readonly=False,
        ondelete="set null",
    )

    @api.depends("tax_ids")
    def _compute_coretax_needs_object(self):
        for line in self:
            line.coretax_needs_object = bool(line._coretax_object_taxes(OBJECT_TYPES))

    def _coretax_object_taxes(self, types):
        self.ensure_one()
        return self.tax_ids.flatten_taxes_hierarchy().filtered(
            lambda tax: tax.l10n_id_ebukti and tax.l10n_id_ebukti_type in types)

    @api.depends("product_id", "partner_id", "tax_ids")
    def _compute_coretax_object_id(self):
        """A bill line takes the product's code, else the payee's, else the tax's; a code already there is kept."""
        for line in self:
            taxes = line._coretax_object_taxes(OBJECT_TYPES) if line.display_type == "product" else False
            if taxes:
                line.coretax_object_id = (
                    line.coretax_object_id
                    or line.product_id.product_tmpl_id.coretax_object_id
                    or line.partner_id.coretax_object_id
                    or taxes.l10n_id_ebukti_object_id[:1]
                )
            else:
                line.coretax_object_id = line.coretax_object_id

    # ------------------------------------------------------------------ lock on filed e-Bukti

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.move_id._coretax_check_unlocked()
        return lines

    def write(self, vals):
        watched = [name for name in LOCKED_LINE_FIELDS if name in vals]
        locked = self.filtered(lambda line: line.move_id._coretax_filed_ebukti()) if watched else self.browse()
        before = _snapshot(locked, watched)
        result = super().write(vals)
        if before != _snapshot(locked, watched):
            locked.move_id._coretax_raise_locked()
        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_except_coretax_filed(self):
        self.move_id._coretax_check_unlocked()


class AccountMove(models.Model):
    _inherit = "account.move"

    l10n_id_ebukti_ids = fields.One2many("l10n_id.ebukti", "move_id", "e-Bukti", copy=False)
    l10n_id_ebukti_count = fields.Integer("e-Bukti Count", compute="_compute_l10n_id_ebukti_count")

    @api.depends("l10n_id_ebukti_ids")
    def _compute_l10n_id_ebukti_count(self):
        for move in self:
            move.l10n_id_ebukti_count = len(move.sudo().l10n_id_ebukti_ids)

    def action_l10n_id_open_ebukti(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("l10n_id_coretax_dw.action_ebukti")
        action["domain"] = [("move_id", "=", self.id)]
        action["context"] = {}
        return action

    # ------------------------------------------------------------------ creating e-Bukti

    def _l10n_id_ebukti_values(self):
        """One e-Bukti per tax and object code of this document."""
        self.ensure_one()
        base_lines = self.line_ids.filtered(lambda line: not line.tax_line_id)
        taxes = self.env["account.tax"]
        for line in base_lines:
            taxes |= line._coretax_object_taxes(OBJECT_TYPES)
        values = []
        for tax in taxes:
            lines = base_lines.filtered(lambda line, tax=tax: tax in line._coretax_object_taxes(OBJECT_TYPES))
            tax_lines = self.line_ids.filtered(lambda line, tax=tax: line.tax_line_id == tax)
            line_total = sum(lines.mapped("balance"))
            base = abs(sum(tax_lines.mapped("tax_base_amount")) if tax_lines else line_total)
            amount = abs(sum(tax_lines.mapped("balance")))
            codes = {}
            for line in lines:
                code = line.coretax_object_id or line.partner_id.coretax_object_id
                codes[code] = codes.get(code, lines.browse()) | line
            left_base, left_amount = base, amount
            for index, (code, group) in enumerate(codes.items(), start=1):
                share = sum(group.mapped("balance")) / line_total if line_total else 0.0
                last = index == len(codes)
                part_base = left_base if last else self.company_currency_id.round(base * share)
                part_amount = left_amount if last else self.company_currency_id.round(amount * share)
                left_base, left_amount = left_base - part_base, left_amount - part_amount
                values.append({
                    "move_id": self.id, "company_id": self.company_id.id, "tax_id": tax.id,
                    "ebukti_type": tax.l10n_id_ebukti_type, "object_id": code.id, "date": self.date,
                    "partner_id": (tax_lines[:1].partner_id or group[:1].partner_id or self.commercial_partner_id).id,
                    "line_ids": [Command.set(group.ids)], "base": part_base, "amount": part_amount,
                    "rate": abs(tax.amount),
                })
        for index, vals in enumerate(values, start=1):
            vals["reference"] = f"{self.name}/{index}" if len(values) > 1 else self.name
        return values

    def _l10n_id_ebukti_generate(self):
        """Create the missing e-Bukti of posted documents; a document that already has live ones is left alone."""
        values = []
        for move in self.sudo():
            if move.state == "posted" and not move.l10n_id_ebukti_ids.filtered(lambda doc: doc.state != "cancelled"):
                values += move._l10n_id_ebukti_values()
        return self.env["l10n_id.ebukti"].sudo().create(values)

    def action_l10n_id_generate_ebukti(self):
        """For bills posted before their tax was ticked."""
        created = self.filtered(lambda move: move.move_type in EBUKTI_MOVE_TYPES)._l10n_id_ebukti_generate()
        if not created:
            raise UserError(self.env._(
                "Nothing to create: select posted vendor bills that use a tax with e-Bukti enabled "
                "and have no e-Bukti yet."))
        action = self.env["ir.actions.act_window"]._for_xml_id("l10n_id_coretax_dw.action_ebukti")
        action["domain"] = [("id", "in", created.ids)]
        action["context"] = {}
        return action

    def _post(self, soft=True):
        self._coretax_check_object_codes()
        posted = super()._post(soft)
        posted.filtered(lambda move: move.move_type in EBUKTI_MOVE_TYPES)._l10n_id_ebukti_generate()
        return posted

    def button_draft(self):
        result = super().button_draft()
        # Rebuilt on the next posting; cancelled ones are kept as history.
        self.sudo().l10n_id_ebukti_ids.filtered(lambda doc: doc.state == "not_filed").unlink()
        return result

    def _coretax_check_object_codes(self):
        missing = []
        for move in self.filtered(lambda move: move.is_purchase_document(include_receipts=True)):
            missing += [
                f"{move.ref or move.name or move.partner_id.name or ''}: {line.name or line.product_id.display_name or '-'}"
                for line in move.invoice_line_ids
                if line.display_type == "product" and not line.coretax_object_id
                and line._coretax_object_taxes(OBJECT_REQUIRED_TYPES)
            ]
        if missing:
            raise UserError(self.env._("Set the Coretax object code on these lines first:\n%s", "\n".join(missing)))

    # ------------------------------------------------------------------ lock on filed e-Bukti

    def _coretax_filed_ebukti(self):
        return self.sudo().l10n_id_ebukti_ids.filtered(lambda doc: doc.state == "filed")

    def _coretax_check_unlocked(self):
        self.filtered(lambda move: move._coretax_filed_ebukti())._coretax_raise_locked()

    def _coretax_raise_locked(self):
        for move in self:
            numbers = ", ".join(doc.coretax_number or doc.name for doc in move._coretax_filed_ebukti()) or "-"
            raise UserError(self.env._(
                "Bill %(bill)s is locked: its e-Bukti is filed in Coretax (%(numbers)s). An Account manager must "
                "reopen the e-Bukti (after cancelling it in Coretax) before the bill can change.",
                bill=move.name or "", numbers=numbers))

    def write(self, vals):
        watched = [name for name in LOCKED_MOVE_FIELDS if name in vals]
        locked = self.filtered(lambda move: move._coretax_filed_ebukti()) if watched else self.browse()
        before = _snapshot(locked, watched)
        result = super().write(vals)
        if before != _snapshot(locked, watched):
            locked._coretax_raise_locked()
        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_except_coretax_filed(self):
        self._coretax_check_unlocked()


class ResCompany(models.Model):
    _inherit = "res.company"

    def _coretax_nitku(self):
        """22-digit place of business: the company's Tax ID, or its parent's when a branch has none."""
        self.ensure_one()
        company = self
        number = digits(company.vat)
        while not number and company.parent_id:
            company = company.parent_id
            number = digits(company.vat)
        if len(number) in (15, 16):
            number = number.zfill(16) + "000000"
        return number if len(number) == 22 else ""
