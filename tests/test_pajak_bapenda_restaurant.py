from datetime import date

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import format_date

from .common import CoretaxCommon


@tagged("post_install", "-at_install")
class TestRestaurantRevenueReport(CoretaxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.l10n_id_pajak_bapenda = True
        cls.food = cls._account("400201", "income", "Food Sales")
        cls.other = cls._account("400203", "income", "Merchandise")
        cls.discount = cls._account("401201", "income", "Discounts")
        cls.interest = cls._account("451101", "income_other", "Interest")
        cls.clearing = cls._account("219999", "liability_current", "Clearing")
        cls.tax = cls._tax("PB1 10% restaurant test", 10, "sale", cls._account("219106", "liability_current"))
        cls.activity = cls.env["l10n_id.bapenda.line"].create({
            "company_id": cls.company.id,
            "bapenda_tax_id": cls.env.ref("l10n_id_coretax_dw.bapenda_tax_restaurant").id, "tax_id": cls.tax.id,
        })
        cls.beverage = cls.activity.beverage_account_ids

    def _entry(self, day, debit, credit, amount):
        self.env["account.move"].create({
            "move_type": "entry", "date": day, "journal_id": self.company_data["default_journal_misc"].id,
            "line_ids": [Command.create({"account_id": debit.id, "debit": amount}),
                         Command.create({"account_id": credit.id, "credit": amount})],
        }).action_post()

    def _sell(self, day, account, price, tax=None):
        self._move("out_invoice", day, self.partner_a, price, tax or self.env["account.tax"], account)

    def _rows(self, xmlid="report_pajak_bapenda_booked"):
        """``{line name: [food, beverage, total, tax]}``"""
        report = self.env.ref(f"l10n_id_coretax_dw.{xmlid}")
        options = report.get_options(
            {"date": {"mode": "range", "filter": "custom", "date_from": "2026-10-01", "date_to": "2026-10-31"}})
        self.assertEqual([column["expression_label"] for column in options["columns"]],
                         ["food", "beverage", "total", "pb1"])
        return {
            line["name"]: [value if value is None else round(value, 2)
                           for value in (column.get("no_format") for column in line["columns"])]
            for line in report._get_lines(options)
        }

    def _day(self, day):
        return format_date(self.env, date(2026, 10, day))

    def test_accounts_are_picked_or_created(self):
        self.assertEqual(self.activity.food_account_ids, self.food)
        self.assertEqual((self.beverage.name, self.beverage.account_type), ("Beverage Sales", "income"))
        self.activity.unlink()
        again = self.env["l10n_id.bapenda.line"].create(
            {"company_id": self.company.id, "bapenda_tax_id": self.env.ref("l10n_id_coretax_dw.bapenda_tax_restaurant").id})
        self.assertEqual(again.beverage_account_ids, self.beverage)
        with self.assertRaisesRegex(ValidationError, "either food or beverage"):
            again.beverage_account_ids = self.food

    def test_other_activities_create_no_accounts(self):
        line = self.env["l10n_id.bapenda.line"].create(
            {"company_id": self.company.id, "bapenda_tax_id": self.env.ref("l10n_id_coretax_dw.bapenda_tax_parking").id})
        self.assertFalse(line.food_account_ids | line.beverage_account_ids)

    def test_revenue_of_the_profit_and_loss_with_the_tax_on_top(self):
        self._sell("2026-10-10", self.food, 1000.0, self.tax)
        self._sell("2026-10-10", self.beverage, 200.0)
        self._sell("2026-10-10", self.other, 50.0)
        self._entry("2026-10-10", self.discount, self.clearing, 30.0)
        self._entry("2026-10-10", self.clearing, self.interest, 999.0)
        self._sell("2026-10-11", self.food, 100.0)
        for xmlid in ("report_pajak_bapenda", "report_pajak_bapenda_booked"):
            rows = self._rows(xmlid)
            self.assertEqual(rows["Total"], [1116.67, 203.33, 1320.0, 132.0], xmlid)
            self.assertEqual(list(rows)[-1], "Also in Food and Beverage, shared by their sales: Merchandise, Discounts", xmlid)
        # 20 of other revenue, shared 1000 to 200.
        self.assertEqual(self._rows()[self._day(10)], [1016.67, 203.33, 1220.0, 122.0])
        report = self.env.ref("l10n_id_coretax_dw.report_pajak_bapenda")
        options = report.get_options(
            {"date": {"mode": "range", "filter": "custom", "date_from": "2026-10-01", "date_to": "2026-10-31"}})
        self.assertEqual(report._get_lines({**options, "export_mode": "file"})[-1]["name"], "Total")

    def test_reclass_between_revenue_accounts_is_spread(self):
        self._sell("2026-10-05", self.food, 300.0)
        self._sell("2026-10-06", self.other, 700.0)
        self._entry("2026-10-31", self.other, self.food, 100.0)
        self.assertEqual(self._rows()[self._day(31)], [0.0, 0.0, 0.0, 0.0])
        rows = self._rows("report_pajak_bapenda")
        self.assertNotIn(self._day(31), rows)
        self.assertEqual(rows[self._day(5)], [400.0, 0.0, 400.0, 40.0])
        # No food or beverage that day: shared as over the whole period.
        self.assertEqual(rows[self._day(6)], [600.0, 0.0, 600.0, 60.0])

    def test_hotel_invoices_stay_out(self):
        self._sell("2026-10-05", self.food, 300.0)
        hotel_tax = self._tax("PBJT hotel in restaurant test", 10, "sale", self.clearing)
        journal = self.company_data["default_journal_sale"].copy({"code": "ROOM"})
        self.env["l10n_id.bapenda.line"].create({
            "company_id": self.company.id, "bapenda_tax_id": self.env.ref("l10n_id_coretax_dw.bapenda_tax_hotel").id,
            "tax_id": hotel_tax.id, "journal_id": journal.id})
        self.env["account.move"].create({
            "move_type": "out_invoice", "invoice_date": "2026-10-05", "date": "2026-10-05", "journal_id": journal.id,
            "partner_id": self.partner_a.id,
            "invoice_line_ids": [Command.create(
                {"name": "room", "price_unit": 500.0, "account_id": self.other.id, "tax_ids": [Command.clear()]})],
        }).action_post()
        self.assertEqual(self._rows()["Total"][2], 300.0)

    def test_sales_tax_needed(self):
        self.activity.tax_id = False
        self.activity.old_tax_ids = [Command.clear()]
        self.assertTrue([name for name in self._rows() if name.startswith("Select the sales tax")])
