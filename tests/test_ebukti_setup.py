from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from .common import CoretaxCommon


@tagged("post_install", "-at_install")
class TestEbuktiSetup(CoretaxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.payable = cls._account("219102", "liability_current", "PPh 23")
        cls.pph = cls._tax("PPh 23 2% setup", -2, "purchase", cls.payable)
        cls.codes = cls.env["l10n_id.coretax.object"].search([("tax", "=", "pph23")], limit=3)
        cls.payee = cls.env["res.partner"].create({"name": "Vendor"})

    def _draft(self, move_type="in_invoice"):
        return self.env["account.move"].create({
            "move_type": move_type, "invoice_date": "2026-10-10", "partner_id": self.payee.id,
            "invoice_line_ids": [Command.create(
                {"name": "jasa", "price_unit": 1000.0, "tax_ids": [Command.set(self.pph.ids)]})],
        })

    def test_unticked_tax_changes_nothing(self):
        self.payee.coretax_object_id = self.codes[0]
        bill = self._draft()
        self.assertFalse(bill.invoice_line_ids.coretax_needs_object)
        self.assertFalse(bill.invoice_line_ids.coretax_object_id)
        bill.action_post()

    def test_code_comes_from_tax_when_nothing_else(self):
        self._enable_ebukti(self.pph, l10n_id_ebukti_object_id=self.codes[2].id)
        self.assertEqual(self._draft().invoice_line_ids.coretax_object_id, self.codes[2])
        self.payee.coretax_object_id = self.codes[1]
        self.assertEqual(self._draft().invoice_line_ids.coretax_object_id, self.codes[1])

    def test_posting_needs_a_code(self):
        self._enable_ebukti(self.pph)
        bill = self._draft()
        self.assertTrue(bill.invoice_line_ids.coretax_needs_object)
        with self.assertRaisesRegex(UserError, "object code"):
            bill.action_post()
        bill.invoice_line_ids.coretax_object_id = self.codes[0]
        bill.action_post()
        self.assertEqual(bill.state, "posted")

    def test_vat_type_needs_no_code(self):
        self._enable_ebukti(self.pph, "vat_in")
        bill = self._draft()
        self.assertFalse(bill.invoice_line_ids.coretax_needs_object)
        bill.action_post()

    def test_enabled_tax_needs_a_type(self):
        with self.assertRaises(ValidationError):
            self.pph.l10n_id_ebukti = True

    def test_type_must_fit_sales_or_purchases(self):
        with self.assertRaisesRegex(ValidationError, "cannot have the e-Bukti type"):
            self._enable_ebukti(self.pph, "vat_out")
        sale = self._tax("PPN sale", 11, "sale", self._account("219199", "liability_current"))
        with self.assertRaisesRegex(ValidationError, "cannot have the e-Bukti type"):
            self._enable_ebukti(sale, "vat_in")
        self._enable_ebukti(sale, "vat_out")
        self._enable_ebukti(sale, "self_paid")

    def test_ticking_suggests_the_type(self):
        form = Form(self.pph)
        form.l10n_id_ebukti = True
        self.assertEqual(form.l10n_id_ebukti_type, "bppu")
        form.save()

    def test_guess_type(self):
        for name, amount, use, expected in (
            ("PPh 26 20%", -20, "purchase", "bpnr"), ("PPh 21 freelancer", -2.5, "purchase", "bp21"),
            ("PPh 4(2) rent", -10, "purchase", "bppu"), ("12%", 11, "sale", "vat_out"),
            ("PPh 23 withheld", -2, "sale", "received"),
        ):
            tax = self.env["account.tax"].new({"name": name, "amount": amount, "type_tax_use": use})
            self.assertEqual(tax._l10n_id_ebukti_guess_type(), expected, name)

    def test_menus_under_accounting_indonesia(self):
        top = self.env.ref("l10n_id_coretax_dw.menu_indonesia")
        self.assertEqual(top.parent_id, self.env.ref("accountant.menu_accounting"))
        for xmlid in ("menu_ebukti", "menu_pph_unifikasi", "menu_pph_21_25", "menu_coretax_l5", "menu_pajak_bapenda"):
            self.assertEqual(self.env.ref(f"l10n_id_coretax_dw.{xmlid}").parent_id.parent_id, top)
