import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

EBUKTI_TYPES = [
    ("bppu", "Purchases: PPh 23 / 4(2) we withhold (BPPU)"),
    ("bpnr", "Purchases: PPh 26 we withhold from a non-resident (BPNR)"),
    ("bp21", "Purchases: PPh 21 we withhold from a non-employee (BP21)"),
    ("vat_in", "Purchases: PPN Input (Faktur Pajak Masukan)"),
    ("vat_out", "Sales: PPN Output (Faktur Pajak Keluaran)"),
    ("received", "Sales: PPh the customer withholds from us"),
    ("self_paid", "Self-paid PPh (we pay it ourselves)"),
]
# The Tax Type (Sales / Purchases) each e-Bukti type belongs to; self-paid PPh fits both.
TYPE_TAX_USE = {
    "bppu": "purchase", "bpnr": "purchase", "bp21": "purchase", "vat_in": "purchase",
    "vat_out": "sale", "received": "sale",
}
# Types whose bill lines carry a Coretax object code, and those that cannot be posted without it.
OBJECT_TYPES = ("bppu", "bpnr", "bp21")
OBJECT_REQUIRED_TYPES = ("bppu",)

class AccountTax(models.Model):
    _inherit = "account.tax"

    l10n_id_ebukti = fields.Boolean(
        "Enable e-Bukti", help="Documents using this tax need a Coretax e-Bukti.")
    l10n_id_ebukti_type = fields.Selection(
        EBUKTI_TYPES, "e-Bukti Type",
        help="Taxes on purchases: PPN Input, or PPh that we withhold from the vendor.\n"
             "Taxes on sales: PPN Output, or PPh that the customer withholds from us.")
    l10n_id_ebukti_object_id = fields.Many2one(
        "l10n_id.coretax.object", "Default Object Code", ondelete="set null",
        help="Used on a bill line when neither the product nor the vendor has an object code.")

    @api.onchange("l10n_id_ebukti")
    def _onchange_l10n_id_ebukti(self):
        if self.l10n_id_ebukti and not self.l10n_id_ebukti_type:
            self.l10n_id_ebukti_type = self._l10n_id_ebukti_guess_type()

    def _l10n_id_ebukti_guess_type(self):
        """From Tax Type, the sign of the rate and the PPh article in the tax name."""
        self.ensure_one()
        name = (self.name or "").lower()
        if self.type_tax_use == "sale":
            return "received" if self.amount < 0 or "pph" in name else "vat_out"
        if self.type_tax_use != "purchase":
            return False
        if self.amount >= 0 and "pph" not in name:
            return "vat_in"
        if re.search(r"\b26\b", name):
            return "bpnr"
        return "bp21" if re.search(r"\b21\b", name) else "bppu"

    @api.constrains("l10n_id_ebukti", "l10n_id_ebukti_type", "type_tax_use")
    def _check_l10n_id_ebukti(self):
        for tax in self.filtered("l10n_id_ebukti"):
            if not tax.l10n_id_ebukti_type:
                raise ValidationError(self.env._("Choose the e-Bukti type of tax %s.", tax.name))
            expected = TYPE_TAX_USE.get(tax.l10n_id_ebukti_type)
            if expected and tax.type_tax_use in ("sale", "purchase") and tax.type_tax_use != expected:
                labels = dict(self._fields["l10n_id_ebukti_type"]._description_selection(self.env))
                uses = dict(self._fields["type_tax_use"]._description_selection(self.env))
                raise ValidationError(self.env._(
                    'Tax %(tax)s is used on %(use)s, so it cannot have the e-Bukti type "%(type)s".',
                    tax=tax.name, use=uses[tax.type_tax_use], type=labels[tax.l10n_id_ebukti_type]))
