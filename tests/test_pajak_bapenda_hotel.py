from datetime import date
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import CoretaxCommon


@tagged("post_install", "-at_install")
class TestHotelTurnoverReport(CoretaxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.l10n_id_pajak_bapenda = True
        cls.company.l10n_id_npwpd = "P2.TEST"
        cls.room = cls._account("400301", "income", "Rooms")
        cls.tax = cls._tax("PBJT hotel test", 10, "sale", cls._account("219107", "liability_current"))
        cls.journal = cls.company_data["default_journal_sale"]
        cls.activity = cls.env["l10n_id.bapenda.line"].create({
            "company_id": cls.company.id, "bapenda_tax_id": cls.env.ref("l10n_id_coretax_dw.bapenda_tax_hotel").id,
            "tax_id": cls.tax.id, "journal_id": cls.journal.id,
        })

    def _invoice(self, day, price, move_type="out_invoice"):
        return self._move(move_type, day, self.partner_a, price, self.tax, self.room)

    def _report(self):
        report = self.env.ref("l10n_id_coretax_dw.report_hotel_turnover")
        options = report.get_options(
            {"date": {"mode": "range", "filter": "custom", "date_from": "2026-10-01", "date_to": "2026-10-31"}})
        return report, options, report._get_lines(options)

    def _lines(self):
        return {
            line["name"]: {column["expression_label"]: column.get("no_format")
                           for column in line["columns"] if column.get("expression_label")}
            for line in self._report()[2]
        }

    def test_one_row_per_invoice_with_shared_commission(self):
        first = self._invoice("2026-10-02", 1000.0)
        self._invoice("2026-10-05", 3000.0)
        commission = self._invoice("2026-10-30", 600.0, "out_refund")
        self.assertHeadings(*self._report()[:2])
        lines = self._lines()
        self.assertEqual(
            [lines["1"][name] for name in ("invoice", "turnover", "commission", "net", "tax")],
            [first.name, 1000.0, 300.0, 700.0, 70.0])
        self.assertEqual([lines["2"][name] for name in ("net", "tax")], [2700.0, 270.0])
        self.assertEqual(
            [lines["Total"][name] for name in ("turnover", "commission", "net", "tax")], [4000.0, 600.0, 3400.0, 340.0])
        note = f"Credit note {commission.name}, {self.partner_a.name}"
        self.assertEqual(lines[note]["commission"], 600.0)
        self.assertNotIn("Check: booked minus reported tax", lines)
        self.assertIn(f"Tax Object: {self.company.name}", lines)
        self.assertIn("NPWPD: P2.TEST", lines)
        self.assertIn("2 invoices have no check-in / check-out dates: contact the developer for a hotel module for Odoo",
                      lines)

    def test_figures_are_those_of_the_invoice_and_checked_against_the_books(self):
        """A service charge in the tax base is booked as tax base but is not part of the invoice's untaxed amount."""
        service = self._tax("Service 10% hotel test", 10, "sale", self._account("219502", "liability_current"))
        service.write({"price_include_override": "tax_included", "include_base_amount": True, "sequence": 1})
        self.tax.write({"price_include_override": "tax_included", "sequence": 2})
        move = self._move("out_invoice", "2026-10-02", self.partner_a, 1210.0, service + self.tax, self.room)
        self.assertEqual(move.amount_untaxed, 1000.0)
        lines = self._lines()
        self.assertEqual((lines["1"]["turnover"], lines["1"]["tax"]), (1000.0, 100.0))
        self.assertEqual(lines["Check: tax booked on these invoices and credit notes"]["tax"], 110.0)
        self.assertEqual(lines["Check: booked minus reported tax"]["tax"], 10.0)

    def test_checks_stay_out_of_the_exported_file(self):
        self._invoice("2026-10-02", 1000.0)
        self._invoice("2026-10-30", 100.0, "out_refund")
        report, options, _lines = self._report()
        names = [line["name"] for line in report._get_lines({**options, "export_mode": "file"})]
        self.assertEqual(names[-1], "Total")
        self.assertTrue([name for name in self._lines() if name.startswith("Credit note ")])

    def test_credit_note_of_a_listed_invoice_lowers_its_row(self):
        invoice = self._invoice("2026-10-02", 1000.0)
        refund = invoice._reverse_moves([{"date": "2026-10-03", "invoice_date": "2026-10-03"}])
        refund.invoice_line_ids.price_unit = 400.0
        refund.action_post()
        row = self._lines()["1"]
        self.assertEqual((row["turnover"], row["commission"], row["tax"]), (600.0, 0.0, 60.0))

    def test_one_row_per_room_of_an_invoice(self):
        invoice = self._invoice("2026-10-02", 900.0)
        self._invoice("2026-10-30", 300.0, "out_refund")
        stays = [
            {"room": "Double", "check_in": date(2026, 10, 1), "check_out": date(2026, 10, 2), "guests": 2, "amount": 600},
            {"room": "Twin", "check_in": date(2026, 10, 2), "check_out": date(2026, 10, 4), "guests": 1, "amount": 300},
        ]
        with patch.object(type(invoice), "_l10n_id_hotel_stays", return_value=stays, autospec=False):
            lines = self._lines()
            self.activity.invalidate_recordset(["stay_dates_status"])
            self.assertEqual(self.activity.stay_dates_status, "1 of the last 1 invoices have check-in and check-out dates")
        first, second = lines["1"], lines["2"]
        self.assertEqual((first["room"], first["guests"], first["turnover"], first["net"]), ("Double", 2, 600.0, 450.0))
        self.assertEqual((second["room"], second["invoice"], second["turnover"], second["tax"]),
                         ("Twin", invoice.name, 300.0, 15.0))
        self.assertEqual((str(second["check_in"]), str(second["check_out"])), ("2026-10-02", "2026-10-04"))
        self.assertEqual((lines["Total"]["guests"], lines["Total"]["turnover"]), (3, 900.0))
        self.assertFalse([name for name in lines if "no check-in" in name])

    def test_hint_without_stay_dates(self):
        self.assertEqual(self.activity.stay_dates_status, "No posted invoice in this journal yet")
        self._invoice("2026-10-02", 1000.0)
        self.activity.invalidate_recordset(["stay_dates_status"])
        self.assertIn("contact the developer", self.activity.stay_dates_status)

    def test_tax_booked_outside_the_journal_is_shown(self):
        self._invoice("2026-10-02", 1000.0)
        other = self.journal.copy({"code": "HOT2"})
        move = self.env["account.move"].create({
            "move_type": "out_invoice", "invoice_date": "2026-10-04", "date": "2026-10-04",
            "journal_id": other.id, "partner_id": self.partner_a.id,
            "invoice_line_ids": [Command.create(
                {"name": "walk in", "price_unit": 500.0, "account_id": self.room.id,
                 "tax_ids": [Command.set(self.tax.ids)]})],
        })
        move.action_post()
        lines = self._lines()
        self.assertEqual(lines["Total"]["tax"], 100.0)
        self.assertEqual(lines["Not in this report: tax booked outside the invoice journal"]["tax"], 50.0)

    def test_open_invoice_from_a_row(self):
        invoice = self._invoice("2026-10-02", 1000.0)
        report, options, lines = self._report()
        line = next(line for line in lines if line.get("caret_options") == "l10n_id_hotel_invoice")
        action = report.dispatch_report_action(options, "caret_option_open_invoice", {"line_id": line["id"]})
        self.assertEqual(action["res_id"], invoice.id)

    def test_setup_needed(self):
        self.activity.journal_id = False
        self.assertTrue([name for name in self._lines() if name.startswith("Select the sales tax")])
        with self.assertRaisesRegex(ValidationError, "not a sales journal"):
            self.activity.journal_id = self.company_data["default_journal_misc"]
