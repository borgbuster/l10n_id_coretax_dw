from base64 import b64decode, b64encode

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import new_test_user, tagged

from .common import CoretaxCommon


@tagged("post_install", "-at_install")
class TestEbukti(CoretaxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.payable = cls._account("219102", "liability_current", "PPh 23")
        cls.pph = cls._enable_ebukti(cls._tax("PPh 23 2% test", -2, "purchase", cls.payable))
        cls.rent = cls._enable_ebukti(cls._tax("PPh 4(2) 10% test", -10, "purchase", cls.payable))
        cls.code, cls.other = cls.env["l10n_id.coretax.object"].search([("tax", "=", "pph23")], limit=2)
        cls.payee = cls.env["res.partner"].create(
            {"name": "Gili Indah Services", "vat": "1234567890123456", "coretax_object_id": cls.code.id})

    def _bill(self, day="2026-10-10", price=1000000.0, partner=None):
        return self._move("in_invoice", day, partner or self.payee, price, self.pph)

    def _lines(self, *specs):
        """A posted bill from ``(price, taxes, object code)``."""
        bill = self.env["account.move"].create({
            "move_type": "in_invoice", "invoice_date": "2026-10-12", "partner_id": self.payee.id,
            "invoice_line_ids": [
                Command.create({"name": f"line {price}", "price_unit": price, "tax_ids": [Command.set(taxes.ids)],
                                **({"coretax_object_id": code.id} if code else {})})
                for price, taxes, code in specs
            ],
        })
        bill.action_post()
        return bill

    def _csv(self, number, doc, status="Terbit"):
        return b64encode((
            "Masa Pajak;Nomor Pemotongan;Status;Nomor Identitas WP;Nama;Kode Objek Pajak;"
            "Dasar Pengenaan Pajak (Rp);Pajak Penghasilan (Rp)\n"
            f"Oktober 2026;{number};{status};1234567890123456;GILI INDAH;{doc.object_id.code};"
            f"{doc.base:.0f};{doc.amount:.0f}\n"
        ).encode())

    def test_codes_loaded(self):
        self.assertEqual(self.env["l10n_id.coretax.object"].search_count([]), 155)

    def test_posting_creates_one_per_tax_and_code(self):
        none = self.env["account.tax"]
        bill = self._lines(
            (3000000, none, False), (6000000, self.pph, self.code), (4000000, self.pph, self.code),
            (1000000, self.pph, self.other), (5000000, self.rent, self.code))
        documents = bill.l10n_id_ebukti_ids
        self.assertEqual(
            sorted((doc.tax_id.id, doc.object_id.id, doc.base, doc.amount) for doc in documents),
            sorted([(self.pph.id, self.code.id, 10000000.0, 200000.0), (self.pph.id, self.other.id, 1000000.0, 20000.0),
                    (self.rent.id, self.code.id, 5000000.0, 500000.0)]))
        self.assertEqual(bill.l10n_id_ebukti_count, 3)
        self.assertEqual(sorted(documents.mapped("reference")), [f"{bill.name}/{n}" for n in (1, 2, 3)])
        self.assertTrue(all(documents.mapped("name")))
        payable = bill.line_ids.filtered(lambda line: line.account_id == self.payable)
        self.assertEqual(sum(payable.mapped("credit")), 720000.0)

    def test_single_document_uses_the_bill_number(self):
        bill = self._bill()
        self.assertEqual(bill.l10n_id_ebukti_ids.reference, bill.name)
        self.assertEqual(bill.l10n_id_ebukti_ids.state, "not_filed")

    def test_reset_to_draft_rebuilds(self):
        bill = self._bill()
        bill.button_draft()
        self.assertFalse(bill.l10n_id_ebukti_ids)
        bill.invoice_line_ids.price_unit = 2000000
        bill.action_post()
        self.assertEqual(bill.l10n_id_ebukti_ids.mapped("base"), [2000000.0])

    def test_export_bpu_keeps_status(self):
        doc = self._bill().l10n_id_ebukti_ids
        action = doc.action_export_bpu()
        attachment = self.env["ir.attachment"].browse(int(action["url"].split("/")[3].split("?")[0]))
        xml = b64decode(attachment.datas).decode()
        for expected in ("<TIN>0012345678901234</TIN>", "<CounterpartTin>1234567890123456</CounterpartTin>",
                         f"<TaxObjectCode>{self.code.code}</TaxObjectCode>", "<TaxBase>1000000</TaxBase>",
                         "<Rate>2</Rate>", f"<DocumentNumber>{doc.reference}</DocumentNumber>",
                         "<IDPlaceOfBusinessActivity>0012345678901234000000<"):
            self.assertIn(expected, xml)
        self.assertEqual(doc.state, "not_filed")

    def test_export_needs_payee_number(self):
        partner = self.env["res.partner"].create({"name": "No Number", "coretax_object_id": self.code.id})
        with self.assertRaisesRegex(UserError, "no valid NPWP/NIK"):
            self._bill(partner=partner).l10n_id_ebukti_ids.action_export_bpu()

    def test_filing_locks_the_bill(self):
        bill = self._bill()
        doc = bill.l10n_id_ebukti_ids
        with self.assertRaisesRegex(UserError, "Coretax ID"):
            doc.action_file()
        doc.coretax_number = "SLIP1"
        doc.action_file()
        with self.assertRaisesRegex(UserError, "SLIP1"):
            bill.button_draft()
        with self.assertRaisesRegex(UserError, "locked"):
            bill.invoice_line_ids.coretax_object_id = self.other
        with self.assertRaisesRegex(UserError, "filed"):
            doc.unlink()

    def test_filed_needs_a_coretax_id(self):
        doc = self._bill().l10n_id_ebukti_ids
        # assertRaises, unlike assertRaisesRegex, rolls the refused write back.
        with self.assertRaises(ValidationError):
            doc.write({"state": "filed"})
        self.assertEqual(doc.state, "not_filed")
        doc.write({"coretax_number": "SLIP9", "state": "filed"})
        with self.assertRaises(ValidationError):
            doc.sudo().coretax_number = False
        self.assertEqual((doc.state, doc.coretax_number), ("filed", "SLIP9"))

    def test_only_manager_reopens(self):
        bill = self._bill()
        doc = bill.l10n_id_ebukti_ids
        doc.write({"coretax_number": "SLIP2", "state": "filed"})
        user = new_test_user(self.env, "ebukti_accountant", groups="account.group_account_user")
        with self.assertRaisesRegex(UserError, "Account manager"):
            doc.with_user(user).write({"state": "not_filed"})
        with self.assertRaisesRegex(UserError, "Reopen it"):
            doc.with_user(user).write({"coretax_number": "OTHER"})
        doc.action_reopen()
        self.assertEqual(doc.state, "not_filed")
        self.assertFalse(doc.coretax_number)
        bill.button_draft()

    def test_billing_user_can_post(self):
        user = new_test_user(self.env, "ebukti_billing", groups="account.group_account_invoice")
        bill = self.env["account.move"].create({
            "move_type": "in_invoice", "invoice_date": "2026-10-13", "partner_id": self.payee.id,
            "invoice_line_ids": [Command.create({"name": "x", "price_unit": 100, "tax_ids": [Command.set(self.pph.ids)]})],
        })
        bill.with_user(user).action_post()
        self.assertEqual(len(bill.l10n_id_ebukti_ids), 1)

    def test_cancel_and_reset(self):
        doc = self._bill().l10n_id_ebukti_ids
        doc.action_cancel()
        self.assertEqual(doc.state, "cancelled")
        doc.action_reset()
        self.assertEqual(doc.state, "not_filed")

    def test_generate_for_bills_posted_before_the_tick(self):
        self.pph.l10n_id_ebukti = False
        bill = self._bill()
        self.assertFalse(bill.l10n_id_ebukti_ids)
        with self.assertRaisesRegex(UserError, "Nothing to create"):
            bill.action_l10n_id_generate_ebukti()
        self.pph.l10n_id_ebukti = True
        bill.action_l10n_id_generate_ebukti()
        self.assertEqual(bill.l10n_id_ebukti_ids.amount, 20000.0)
        with self.assertRaisesRegex(UserError, "Nothing to create"):
            bill.action_l10n_id_generate_ebukti()
        bill.l10n_id_ebukti_ids.object_id = self.other
        self.assertEqual(bill.invoice_line_ids.coretax_object_id, self.other)

    def test_import_coretax_csv(self):
        doc = self._bill().l10n_id_ebukti_ids
        wizard = self.env["l10n_id.coretax.import"].create({"file": self._csv("BPU-77", doc)})
        wizard.action_preview()
        self.assertIn("1 matched", wizard.result)
        self.assertEqual(doc.state, "not_filed")
        wizard.action_import()
        self.assertEqual((doc.state, doc.coretax_number), ("filed", "BPU-77"))
        self.env["l10n_id.coretax.import"].create({"file": self._csv("BPU-77", doc, "Batal")}).action_import()
        self.assertEqual((doc.state, doc.coretax_number), ("not_filed", False))

    def test_import_second_code_on_a_filed_bill(self):
        bill = self._lines((6000000, self.pph, self.code), (1000000, self.pph, self.other))
        first, second = bill.l10n_id_ebukti_ids.sorted("base", reverse=True)
        first.write({"coretax_number": "A", "state": "filed"})
        third = self.env["l10n_id.coretax.object"].search([("tax", "=", "pph23")], limit=3)[2]
        wizard = self.env["l10n_id.coretax.import"].create(
            {"file": b64encode(b64decode(self._csv("B", second)).replace(second.object_id.code.encode(), third.code.encode()))})
        wizard.action_import()
        self.assertEqual((second.state, second.object_id), ("filed", third))
