"""e-Bukti: the tax document of one tax and object code on a bill. It has no journal entry and no payment link."""

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .account_tax import EBUKTI_TYPES
from .coretax_tools import digits, download_action, escape

# What cannot change while an e-Bukti is filed.
FILED_FIELDS = (
    "amount", "base", "coretax_number", "date", "ebukti_type", "move_id", "object_id", "partner_id", "rate",
    "reference", "tax_id",
)


class L10nIdEbukti(models.Model):
    _name = "l10n_id.ebukti"
    _description = "e-Bukti"
    _inherit = ["mail.thread"]
    _order = "date desc, id desc"
    _check_company_auto = True

    name = fields.Char("Number", required=True, readonly=True, copy=False, index=True, default="/")
    company_id = fields.Many2one("res.company", required=True, readonly=True, index=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    move_id = fields.Many2one(
        "account.move", "Bill", required=True, readonly=True, index=True, ondelete="cascade", check_company=True)
    line_ids = fields.Many2many("account.move.line", string="Bill Lines", readonly=True)
    tax_id = fields.Many2one("account.tax", required=True, readonly=True)
    ebukti_type = fields.Selection(EBUKTI_TYPES, "e-Bukti Type", required=True, readonly=True)
    partner_id = fields.Many2one("res.partner", "Payee", readonly=True, index=True)
    partner_vat = fields.Char("Payee NPWP", related="partner_id.vat", readonly=False)
    partner_nik = fields.Char("Payee NIK", related="partner_id.l10n_id_nik", readonly=False)
    object_id = fields.Many2one("l10n_id.coretax.object", "Object Code", tracking=True)
    date = fields.Date("Tax Date", required=True, readonly=True, index=True)
    reference = fields.Char("Document Number", readonly=True, help="Sent to Coretax as the document number.")
    base = fields.Monetary("DPP", readonly=True)
    rate = fields.Float("Rate %", readonly=True, aggregator=None)
    amount = fields.Monetary("PPh", readonly=True)
    coretax_number = fields.Char("Coretax ID", copy=False, tracking=True, index=True)
    state = fields.Selection(
        [("not_filed", "Not filed"), ("filed", "Filed"), ("cancelled", "Cancelled")],
        "Status", required=True, default="not_filed", copy=False, tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                vals["name"] = self.env["ir.sequence"].with_company(vals.get("company_id")).next_by_code(
                    "l10n_id.ebukti", sequence_date=vals.get("date")) or "/"
        return super().create(vals_list)

    def write(self, vals):
        filed = self.filtered(lambda doc: doc.state == "filed")
        if filed and not self.env.su:
            if "state" in vals and vals["state"] != "filed":
                self._l10n_id_check_manager()
            elif any(name in vals for name in FILED_FIELDS):
                raise UserError(self.env._("%s is filed. Reopen it before changing it.", filed[0].name))
        result = super().write(vals)
        if vals.get("object_id"):
            # Keep the bill in step, so a rebuild keeps the code; a locked bill is left as it is.
            self.filtered(lambda doc: not doc.move_id._coretax_filed_ebukti()).sudo().line_ids.write(
                {"coretax_object_id": vals["object_id"]})
        return result

    @api.constrains("state", "coretax_number")
    def _check_filed_has_coretax_number(self):
        missing = self.filtered(lambda doc: doc.state == "filed" and not doc.coretax_number)
        if missing:
            raise ValidationError(self.env._("Enter the Coretax ID first: %s", ", ".join(missing.mapped("name"))))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_filed(self):
        if self.filtered(lambda doc: doc.state == "filed"):
            raise UserError(self.env._("A filed e-Bukti cannot be deleted."))

    def _l10n_id_check_manager(self):
        if not (self.env.su or self.env.user.has_group("account.group_account_manager")):
            raise UserError(self.env._("Only an Account manager can reopen a filed e-Bukti."))

    # ------------------------------------------------------------------ status

    def action_file(self):
        docs = self.filtered(lambda doc: doc.state == "not_filed")
        missing = docs.filtered(lambda doc: not doc.coretax_number)
        if missing:
            raise UserError(self.env._("Enter the Coretax ID first: %s", ", ".join(missing.mapped("name"))))
        docs.write({"state": "filed"})

    def action_reopen(self):
        self._l10n_id_check_manager()
        filed = self.filtered(lambda doc: doc.state == "filed")
        if not filed:
            raise UserError(self.env._("None of the selected e-Bukti is filed."))
        filed.write({"state": "not_filed", "coretax_number": False})

    def action_cancel(self):
        if self.filtered(lambda doc: doc.state == "filed"):
            raise UserError(self.env._("Reopen a filed e-Bukti before cancelling it."))
        self.write({"state": "cancelled"})

    def action_reset(self):
        for doc in self.filtered(lambda doc: doc.state == "cancelled"):
            live = doc.move_id.l10n_id_ebukti_ids.filtered(
                lambda other, doc=doc: other.state != "cancelled" and other.tax_id == doc.tax_id
                and other.object_id == doc.object_id)
            if live or doc.move_id.state != "posted":
                raise UserError(self.env._(
                    "%s cannot be restored: its bill is not posted or already has a newer e-Bukti.", doc.name))
            doc.state = "not_filed"

    # ------------------------------------------------------------------ BPU XML

    def action_export_bpu(self):
        """DJP eBupot Unifikasi (BPU) XML, one slip per e-Bukti. Only those not filed are exported."""
        docs = self.filtered(lambda doc: doc.ebukti_type == "bppu" and doc.state == "not_filed")
        if not docs:
            raise UserError(self.env._("Select PPh 23 / 4(2) e-Bukti that are not filed."))
        tkus = {doc.company_id._coretax_nitku() for doc in docs}
        if "" in tkus:
            raise UserError(self.env._("Set the Tax ID (NPWP) on the company or branch of the selected e-Bukti first."))
        if len({tku[:16] for tku in tkus}) != 1:
            raise UserError(self.env._("The selected e-Bukti belong to more than one NPWP. Select one NPWP at a time."))
        problems = []
        for doc in docs:
            label = f"{doc.name} ({doc.partner_id.name or '-'})"
            if not doc._l10n_id_payee_number():
                problems.append(self.env._("%s: no valid NPWP/NIK (15 or 16 digits)", label))
            if not doc.object_id:
                problems.append(self.env._("%s: no Coretax object code", label))
            if not doc.base:
                problems.append(self.env._("%s: no tax base", label))
        if problems:
            raise UserError(self.env._("Fix these before export:\n%s", "\n".join(problems)))
        dates = docs.mapped("date")
        return download_action(self.env, f"BPU_{min(dates)}_{max(dates)}.xml", docs._l10n_id_bpu_xml(sorted(tkus)[0][:16]))

    def _l10n_id_payee_number(self):
        number = digits(self.partner_id.vat) or digits(self.partner_id.l10n_id_nik)
        return number.zfill(16) if len(number) in (15, 16) else ""

    def _l10n_id_bpu_xml(self, tin):
        xml = [
            '<?xml version="1.0" encoding="utf-8"?>',
            '<BpuBulk xsi:noNamespaceSchemaLocation="schema.xsd" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">',
            f"  <TIN>{tin}</TIN>",
            "  <ListOfBpu>",
        ]
        for doc in self.sorted(lambda doc: (doc.date, doc.name)):
            number = doc._l10n_id_payee_number()
            values = [
                ("TaxPeriodMonth", doc.date.month),
                ("TaxPeriodYear", doc.date.year),
                ("CounterpartTin", number),
                ("IDPlaceOfBusinessActivityOfIncomeRecipient", f"{number}000000"),
                ("TaxCertificate", "N/A"),
                ("TaxObjectCode", doc.object_id.code),
                ("TaxBase", round(doc.base)),
                ("Rate", f"{doc.rate:.4f}".rstrip("0").rstrip(".")),
                ("Document", "CommercialInvoice"),
                ("DocumentNumber", doc.reference),
                ("DocumentDate", doc.move_id.invoice_date or doc.date),
                ("IDPlaceOfBusinessActivity", doc.company_id._coretax_nitku()),
                ("GovTreasurerOpt", "N/A"),
                ("SP2DNumber", None),
                ("WithholdingDate", doc.date),
            ]
            xml.append("    <Bpu>")
            xml += [
                f"      <{tag} />" if value is None else f"      <{tag}>{escape(value)}</{tag}>"
                for tag, value in values
            ]
            xml.append("    </Bpu>")
        xml += ["  </ListOfBpu>", "</BpuBulk>"]
        return "\n".join(xml)
