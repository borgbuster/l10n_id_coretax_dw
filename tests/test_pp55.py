from lxml import etree

from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import CoretaxCommon


@tagged("post_install", "-at_install")
class TestPp55(CoretaxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.with_context(no_vat_validation=True).country_id = cls.env.ref("base.id")
        cls.sales = cls._account("PPTURN", "income")
        cls.other_income = cls._account("PPOTHER", "income_other")
        cls.expense = cls._account("PPEXP", "expense")
        cls.withheld = cls._account("PPWHT", "asset_prepayments")
        cls.clearing = cls._account("PPCASH", "asset_current")

    def _entry(self, date, debit, credit, amount):
        move = self.env["account.move"].create({
            "date": date,
            "line_ids": [
                Command.create({"account_id": debit.id, "debit": amount}),
                Command.create({"account_id": credit.id, "credit": amount}),
            ],
        })
        move.action_post()

    def _rows(self):
        report = self.env.ref("l10n_id_coretax_dw.report_pp55")
        options = report.get_options(
            {"date": {"mode": "range", "filter": "custom", "date_from": "2026-01-01", "date_to": "2026-02-28"}})
        return {
            line["name"]: {
                column["expression_label"]: column["no_format"] for column in line["columns"]
                if column.get("expression_label")
            }
            for line in report._get_lines(options)
        }

    def test_no_pp55_bill_from_the_pph25_year(self):
        self.company.l10n_id_pp55_expense_account_id = self.expense
        self._entry("2026-01-10", self.clearing, self.sales, 100000000)
        report = self.env.ref("l10n_id_coretax_dw.report_pp55")
        options = report.get_options(
            {"date": {"mode": "range", "filter": "custom", "date_from": "2026-01-01", "date_to": "2026-01-31"}})
        note = f"{self.company.name}: PPh 25 applies from {{}}, no PP 55 bills from then."

        # A later first year leaves 2026 as it was.
        self.company.write({"l10n_id_pph25": True, "l10n_id_pph25_year": "2027"})
        self.assertNotIn(note.format(2027), self._rows())
        self.assertEqual(report._get_lines(options)[0]["caret_options"], "l10n_id_pp55_create")

        self.company.l10n_id_pph25_year = "2026"
        rows = self._rows()
        self.assertIn(note.format(2026), rows)
        self.assertEqual((rows["01/2026"]["due"], rows["01/2026"]["payment"]), (500000, "PPh 25 applies"))
        line = report._get_lines(options)[0]
        self.assertFalse(line.get("caret_options"))
        for call in (("action_create_pp55_bill",), ("caret_option_create_pp55_bill", {"line_id": line["id"]})):
            with self.assertRaisesRegex(UserError, "PPh 25 applies"):
                report.dispatch_report_action(options, *call)

        self.company.l10n_id_pph25 = False
        self.assertEqual(report._get_lines(options)[0]["caret_options"], "l10n_id_pp55_create")

    def test_monthly_amounts(self):
        self.company.write({
            "l10n_id_pp55_expense_account_id": self.expense.id,
            "l10n_id_pp55_withheld_account_id": self.withheld.id,
        })
        self._entry("2026-01-10", self.clearing, self.sales, 100000000)
        self._entry("2026-01-12", self.withheld, self.clearing, 100000)
        self._entry("2026-01-31", self.expense, self.clearing, 400000)
        self._entry("2026-02-05", self.clearing, self.sales, 20000000)
        self._entry("2026-02-06", self.clearing, self.other_income, 5000000)
        rows = self._rows()
        self.assertEqual(rows["01/2026"], {
            "turnover": 100000000, "due": 500000, "withheld": 100000, "to_pay": 400000, "booked": 400000,
            "difference": 0, "bill": "", "payment": "Booked without a bill",
        })
        self.assertEqual((rows["02/2026"]["due"], rows["02/2026"]["difference"]), (100000, -100000))
        self.assertEqual(rows["Total"]["turnover"], 120000000)

    def test_settings_block_follows_the_localisation(self):
        arch = etree.fromstring(self.env["res.config.settings"].get_view(view_type="form")["arch"])
        block = arch.find(".//block[@name='l10n_id_income_tax']")
        self.assertEqual(block.getprevious().get("name"), "fiscal_localization_setting_container")
        self.assertEqual(block.get("invisible"), "country_code != 'ID'")

    def test_pph25_needs_a_year(self):
        settings = self.env["res.config.settings"].create({"l10n_id_pph25": True})
        with self.assertRaisesRegex(ValidationError, "year PPh 25 applies from"):
            settings.execute()

    def test_pph25_year_may_be_in_the_future(self):
        future = str(fields.Date.today().year + 2)
        self.env["res.config.settings"].create({"l10n_id_pph25": True, "l10n_id_pph25_year": future}).execute()
        self.assertEqual(self.company.l10n_id_pph25_year, future)

    def test_bill_from_report_and_payment_status(self):
        self.company.write({"l10n_id_pp55_expense_account_id": self.expense.id})
        self._entry("2026-01-10", self.clearing, self.sales, 100000000)
        report = self.env.ref("l10n_id_coretax_dw.report_pp55")
        previous = {"date": {"mode": "range", "filter": "custom", "date_from": "2026-01-01", "date_to": "2026-01-31"}}
        options = report.get_options(previous)
        self.assertIn("action_create_pp55_bill", [button.get("action") for button in options["buttons"]])
        line = report._get_lines(options)[0]
        self.assertEqual(line["caret_options"], "l10n_id_pp55_create")
        self.assertEqual(self._rows()["01/2026"]["payment"], "Not billed")

        action = report.dispatch_report_action(options, "caret_option_create_pp55_bill", {"line_id": line["id"]})
        bill = self.env["account.move"].browse(action["res_id"])
        self.assertRecordValues(bill, [{"state": "draft", "amount_total": 500000, "ref": "PP 55 01/2026"}])
        self.assertEqual(str(bill.date), "2026-01-31")
        self.assertEqual(str(bill.invoice_date_due), "2026-02-15")
        self.assertEqual(report.dispatch_report_action(options, "action_create_pp55_bill")["res_id"], bill.id)
        self.assertEqual(self._rows()["01/2026"]["payment"], "Draft bill")

        bill.action_post()
        row = self._rows()["01/2026"]
        self.assertEqual((row["booked"], row["difference"], row["payment"]), (500000, 0, "Not paid"))
        self.assertEqual(row["bill"], bill.name)
        with self.assertRaisesRegex(UserError, "Nothing left"):
            report.dispatch_report_action(options, "action_create_pp55_bill")

        journal = self.company_data["default_journal_bank"]
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=bill.ids).create({"journal_id": journal.id})._create_payments()
        self.assertIn(self._rows()["01/2026"]["payment"].split(" ")[0], ("Paid", "In"))
        opened = report.dispatch_report_action(options, "caret_option_open_pp55_bill", {"line_id": line["id"]})
        self.assertEqual(opened["res_id"], bill.id)

    def test_reversed_bill_frees_the_month(self):
        self.company.write({"l10n_id_pp55_expense_account_id": self.expense.id})
        self._entry("2026-01-10", self.clearing, self.sales, 100000000)
        report = self.env.ref("l10n_id_coretax_dw.report_pp55")
        options = report.get_options(
            {"date": {"mode": "range", "filter": "custom", "date_from": "2026-01-01", "date_to": "2026-01-31"}})
        bill = self.env["account.move"].browse(
            report.dispatch_report_action(options, "action_create_pp55_bill")["res_id"])
        bill.action_post()
        credit_note = bill._reverse_moves([{"date": "2026-02-02", "invoice_date": "2026-02-02"}], cancel=True)
        self.assertEqual(credit_note.l10n_id_pp55_month, bill.l10n_id_pp55_month)
        row = self._rows()["01/2026"]
        self.assertEqual((row["booked"], row["payment"]), (0, "Not billed"))
        self.assertEqual(self._rows()["02/2026"]["booked"], 0)

    def test_localisation_expense_account_is_the_default(self):
        company = self.env["res.company"].create({"name": "PT Chart", "country_id": self.env.ref("base.id").id})
        self.env.user.company_ids |= company
        self.env["account.chart.template"].try_loading("id", company, install_demo=False)
        self.assertEqual(company._l10n_id_pp55_expense_account().with_company(company).code, "61100120")
