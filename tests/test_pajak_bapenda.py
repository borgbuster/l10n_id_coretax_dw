from datetime import date

from psycopg2 import IntegrityError

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools import format_date, mute_logger

from odoo.addons.l10n_id_coretax_dw.models import pajak_bapenda_split as split

from .common import CoretaxCommon


@tagged("post_install", "-at_install")
class TestBapendaSplit(TransactionCase):
    def _sales(self, days, amount=100.0):
        return [(1, date(2026, 10, day), "food", amount, split.SALE, f"s{day}") for day in days]

    def test_refund_spread_over_previous_week(self):
        entries = self._sales(range(1, 13)) + [(1, date(2026, 10, 12), "food", -70.0, split.REFUND, "r")]
        result = split.allocate(entries)
        self.assertAlmostEqual(result[date(2026, 10, 5)]["food"], 90.0)
        self.assertAlmostEqual(result[date(2026, 10, 11)]["food"], 90.0)
        self.assertAlmostEqual(result[date(2026, 10, 4)]["food"], 100.0)
        self.assertAlmostEqual(result[date(2026, 10, 12)]["food"], 100.0)

    def test_refund_stays_in_its_month(self):
        entries = [(1, date(2026, 9, 30), "food", 100.0, split.SALE, "a"), *self._sales([1, 2, 3, 4]),
                   (1, date(2026, 10, 5), "food", -200.0, split.REFUND, "r")]
        result = split.allocate(entries)
        self.assertAlmostEqual(result[date(2026, 9, 30)]["food"], 100.0)
        self.assertAlmostEqual(result[date(2026, 10, 1)]["food"], 50.0)

    def test_refund_bigger_than_week_uses_month(self):
        entries = self._sales(range(1, 31)) + [(1, date(2026, 10, 30), "food", -1500.0, split.REFUND, "r")]
        result = split.allocate(entries)
        self.assertAlmostEqual(result[date(2026, 10, 1)]["food"], 50.0)
        self.assertGreaterEqual(min(values["food"] for values in result.values()), 0.0)

    def test_adjustment_spread_over_month(self):
        entries = self._sales(range(1, 32)) + [(1, date(2026, 10, 31), "food", -310.0, split.ADJUSTMENT, "m")]
        result = split.allocate(entries)
        self.assertTrue(all(abs(values["food"] - 90.0) < 1e-6 for values in result.values()))

    def test_without_sales_amount_stays_on_its_date(self):
        result = split.allocate([(1, date(2026, 10, 5), "food", -10.0, split.REFUND, "r")])
        self.assertEqual(result, {date(2026, 10, 5): {"food": -10.0}})

    def test_column_without_sales_follows_total_turnover(self):
        entries = self._sales([1, 2]) + [(1, date(2026, 10, 31), "sc", -50.0, split.ADJUSTMENT, "m")]
        result = split.allocate(entries)
        self.assertEqual(set(result), {date(2026, 10, 1), date(2026, 10, 2)})
        self.assertAlmostEqual(result[date(2026, 10, 1)]["sc"], -25.0)

    def test_companies_are_not_mixed(self):
        entries = self._sales([1]) + [(2, date(2026, 10, 2), "food", -10.0, split.REFUND, "r")]
        result = split.allocate(entries)
        self.assertAlmostEqual(result[date(2026, 10, 1)]["food"], 100.0)
        self.assertAlmostEqual(result[date(2026, 10, 2)]["food"], -10.0)


@tagged("post_install", "-at_install")
class TestBapendaReport(CoretaxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.restaurant = cls.env.ref("l10n_id_coretax_dw.bapenda_tax_restaurant")
        cls.hotel = cls.env.ref("l10n_id_coretax_dw.bapenda_tax_hotel")
        cls.company.l10n_id_pajak_bapenda = True
        cls.food = cls._account("400201", "income")
        cls.service = cls._account("419901", "income")
        cls.payable = cls._account("219106", "liability_current")
        cls.pb1 = cls._tax("PB1 10% test", 10, "sale", cls.payable)
        cls.line = cls._activity(cls.restaurant, cls.pb1)
        for day in (1, 2, 3, 4):
            cls._move("out_invoice", f"2026-10-0{day}", cls.partner_a, 1000.0, cls.pb1, cls.food)
        cls._move("out_refund", "2026-10-05", cls.partner_a, 2000.0, cls.pb1, cls.food)

    @classmethod
    def _activity(cls, activity, tax=None):
        return cls.env["l10n_id.bapenda.line"].create(
            {"company_id": cls.company.id, "bapenda_tax_id": activity.id, "tax_id": tax.id if tax else False})

    def _report(self, xmlid, date_from="2026-10-01", date_to="2026-10-31"):
        report = self.env.ref(f"l10n_id_coretax_dw.{xmlid}")
        options = report.get_options({"date": {"mode": "range", "filter": "custom", "date_from": date_from, "date_to": date_to}})
        return report, options, report._get_lines(options)

    def _lines(self, xmlid, date_from="2026-10-01", date_to="2026-10-31"):
        """``{line name: {column name: amount}}``"""
        _report, options, lines = self._report(xmlid, date_from, date_to)
        names = [column["name"] for column in options["columns"]]
        return {
            line["name"]: dict(zip(names, (column.get("no_format") for column in line["columns"]), strict=True))
            for line in lines
        }

    def _days(self, lines):
        return {name: values for name, values in lines.items() if name[:1].isdigit()}

    def _columns(self, xmlid="report_pajak_bapenda"):
        _report, options, _lines = self._report(xmlid)
        return [column["name"] for column in options["columns"]]

    def test_split_report_moves_refund_and_keeps_totals(self):
        split_days = self._days(self._lines("report_pajak_bapenda"))
        booked_days = self._days(self._lines("report_pajak_bapenda_booked"))
        self.assertEqual(len(split_days), 4)
        self.assertEqual(len(booked_days), 5)
        for values in split_days.values():
            self.assertAlmostEqual(values["400201 400201"], 500.0)
            self.assertAlmostEqual(values["Total Turnover"], 500.0)
            self.assertAlmostEqual(values["PB1"], 50.0)
        self.assertAlmostEqual(min(v["Total Turnover"] for v in booked_days.values()), -2000.0)
        for column in ("400201 400201", "Total Turnover", "PB1"):
            self.assertAlmostEqual(
                sum(v[column] for v in split_days.values()), sum(v[column] for v in booked_days.values()))

    def test_shorter_period_still_sees_later_refund(self):
        days = self._days(self._lines("report_pajak_bapenda", "2026-10-01", "2026-10-02"))
        self.assertEqual(len(days), 2)
        self.assertTrue(all(abs(values["Total Turnover"] - 500.0) < 1e-6 for values in days.values()))

    def test_month_end_entry_is_spread(self):
        general = self.company_data["default_journal_misc"]
        move = self.env["account.move"].create({
            "move_type": "entry", "date": "2026-10-31", "journal_id": general.id,
            "line_ids": [
                Command.create({"account_id": self.service.id, "debit": 400.0, "tax_ids": [Command.set(self.pb1.ids)]}),
                Command.create({"account_id": self.service.id, "credit": 440.0}),
            ],
        })
        move.action_post()
        days = self._days(self._lines("report_pajak_bapenda"))
        self.assertTrue(all(values["Total Turnover"] > 0 for values in days.values()), days)
        self.assertAlmostEqual(sum(values["Total Turnover"] for values in days.values()), 1600.0)

    def test_company_name_heads_the_report(self):
        for xmlid in ("report_pajak_bapenda", "report_pajak_bapenda_booked"):
            self.assertIn(f"{self.company.name}: turnover by date", self._lines(xmlid))

    def test_company_without_the_activity_is_not_reported(self):
        self.line.unlink()
        self._activity(self.hotel)
        self.assertFalse(self._days(self._lines("report_pajak_bapenda")))

    def test_only_ticked_companies_are_reported(self):
        self.company.l10n_id_pajak_bapenda = False
        for xmlid in ("report_pajak_bapenda", "report_pajak_bapenda_booked"):
            lines = self._lines(xmlid)
            self.assertFalse(self._days(lines), xmlid)
            self.assertTrue(any("choose it" in name for name in lines), xmlid)

    def _total(self, xmlid="report_pajak_bapenda"):
        return sum(values["Total Turnover"] for values in self._days(self._lines(xmlid)).values())

    def _service_charge(self, rate, name):
        """A service charge included in the PB1 base, split over two accounts like a staff fund."""
        group = self.env["account.tax.group"].search(
            [("name", "=", "Service Charge"), ("company_id", "=", self.company.id)], limit=1)
        group = group or self.env["account.tax.group"].create({"name": "Service Charge"})
        staff = self._account("219502", "liability_current")
        house = self._account("419901", "income")

        def repartition():
            return [Command.create({"repartition_type": "base"}),
                    Command.create({"repartition_type": "tax", "factor_percent": 70, "account_id": staff.id}),
                    Command.create({"repartition_type": "tax", "factor_percent": 30, "account_id": house.id})]

        return self.env["account.tax"].create({
            "name": name, "amount": rate, "type_tax_use": "sale", "tax_group_id": group.id, "sequence": 0,
            "include_base_amount": True,
            "invoice_repartition_line_ids": repartition(), "refund_repartition_line_ids": repartition(),
        })

    def _sell(self, day, account, price, taxes):
        move = self.env["account.move"].create({
            "move_type": "out_invoice", "invoice_date": day, "date": day, "partner_id": self.partner_a.id,
            "invoice_line_ids": [Command.create({
                "name": "sale", "account_id": account.id, "quantity": 1, "price_unit": price,
                "tax_ids": [Command.set(taxes.ids)]})],
        })
        move.action_post()
        return move

    def test_sale_accounts_get_a_column_each_and_service_charges_are_combined(self):
        beverage = self._account("400202", "income", "Beverage")
        old = self._service_charge(9, "Service Charge 9%")
        new = self._service_charge(5, "Service Charge 5%")
        self.pb1.sequence = 5
        self.pb1.is_base_affected = True
        self._sell("2026-10-10", self.food, 1000.0, old | self.pb1)
        self._sell("2026-10-10", beverage, 200.0, new | self.pb1)
        # A surcharge worked out after PB1 is not part of its base, so it never shows.
        surcharge = self._tax("Surcharge after PB1", 25, "sale", self._account("400204", "income"))
        surcharge.write({"sequence": 9, "is_base_affected": True})
        self._sell("2026-10-10", self.food, 100.0, self.pb1 | surcharge)
        for xmlid in ("report_pajak_bapenda", "report_pajak_bapenda_booked"):
            self.assertEqual(self._columns(xmlid), [
                f"400201 {self.food.name}", f"400202 {beverage.name}", "Service Charge", "Total Turnover", "PB1"])
        day = self._lines("report_pajak_bapenda_booked")[format_date(self.env, date(2026, 10, 10))]
        self.assertEqual([round(amount, 2) for amount in day.values()], [1100.0, 200.0, 100.0, 1400.0, 140.0])

    def test_several_invoices_of_a_day_are_one_row(self):
        for price in (10.0, 20.0, 30.0):
            self._sell("2026-10-10", self.food, price, self.pb1)
        days = self._days(self._lines("report_pajak_bapenda_booked"))
        name = format_date(self.env, date(2026, 10, 10))
        self.assertEqual(sum(line == name for line in days), 1)
        self.assertAlmostEqual(days[name]["Total Turnover"], 60.0)

    def test_day_opens_its_journal_items(self):
        report, options, lines = self._report("report_pajak_bapenda")
        line = next(line for line in lines if line.get("caret_options") == "l10n_id_bapenda_day")
        action = report.dispatch_report_action(options, "caret_option_open_bapenda_day", {"line_id": line["id"]})
        items = self.env["account.move.line"].search(action["domain"])
        self.assertEqual(set(items.mapped("date")), {date(2026, 10, 1)})
        self.assertEqual(len(items), 2)

    def test_one_tax_per_activity_and_one_activity_per_tax(self):
        second = self._tax("PB1 second", 10, "sale", self.payable)
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.cr.savepoint():
            self._activity(self.restaurant, second)
        with self.assertRaisesRegex(ValidationError, "its own tax"), self.cr.savepoint():
            self._activity(self.hotel, self.pb1)
        self.assertFalse(second.l10n_id_bapenda_tax_id)

    def test_replaced_tax_with_sales_stays_in_the_report(self):
        second = self._tax("PB1 new rate", 11, "sale", self.payable)
        self.line.tax_id = second
        self.assertEqual(self.line.old_tax_ids, self.pb1)
        self.assertEqual(self.pb1.l10n_id_bapenda_tax_id, self.restaurant)
        self.assertEqual(second.l10n_id_bapenda_tax_id, self.restaurant)
        self.assertAlmostEqual(self._total(), 2000.0)
        # Chosen by mistake: removing it takes its sales out.
        self.line.old_tax_ids = [Command.clear()]
        self.assertFalse(self.pb1.l10n_id_bapenda_tax_id)
        self.assertAlmostEqual(self._total("report_pajak_bapenda_booked"), 0.0)

    def test_replaced_tax_without_sales_is_dropped(self):
        unused = self._tax("PB1 unused", 10, "sale", self.payable)
        hotel = self._activity(self.hotel, unused)
        hotel.tax_id = False
        self.assertFalse(hotel.old_tax_ids)
        self.assertFalse(unused.l10n_id_bapenda_tax_id)

    def test_activities_are_chosen_in_the_settings(self):
        hotel_tax = self._tax("PBJT hotel test", 10, "sale", self.payable)
        self.env["res.config.settings"].create({
            "company_id": self.company.id,
            "l10n_id_bapenda_line_ids": [
                Command.link(self.line.id),
                Command.create({"bapenda_tax_id": self.hotel.id, "tax_id": hotel_tax.id}),
            ],
        }).execute()
        self.assertEqual(self.company.l10n_id_bapenda_line_ids.bapenda_tax_id, self.restaurant | self.hotel)
        self.assertEqual(hotel_tax.l10n_id_bapenda_tax_id, self.hotel)
        self.assertEqual(self.pb1.l10n_id_bapenda_tax_id, self.restaurant)

    def test_hotel_report_covers_its_own_tax_only(self):
        hotel_tax = self._tax("PBJT hotel test", 10, "sale", self.payable)
        self._activity(self.hotel, hotel_tax)
        room = self._account("400301", "income", "Rooms")
        self._move("out_invoice", "2026-10-10", self.partner_a, 700.0, hotel_tax, room)
        for xmlid in ("report_pajak_bapenda_hotel", "report_pajak_bapenda_hotel_booked"):
            self.assertEqual(self._columns(xmlid), [f"400301 {room.name}", "Total Turnover", "PBJT"])
            days = self._days(self._lines(xmlid))
            self.assertEqual([list(values.values()) for values in days.values()], [[700.0, 700.0, 70.0]])
        self.assertAlmostEqual(self._total("report_pajak_bapenda_booked"), 2000.0)

    def test_every_activity_has_reports_and_menus(self):
        activities = self.env["l10n_id.bapenda.tax"].search([])
        self.assertEqual(activities.mapped("code"), ["restaurant", "hotel", "parking", "entertainment"])
        for activity in activities:
            self.assertEqual(len(activity.report_ids), 2)
            self.assertEqual(len(activity.with_context(active_test=False).menu_ids), 2)
            for report in activity.report_ids:
                report.get_report_information(report.get_options({}))

    def test_menus_show_for_the_chosen_activities_only(self):
        self.env["l10n_id.bapenda.line"].search([]).unlink()
        menus = (self.restaurant | self.hotel).with_context(active_test=False).menu_ids
        self.assertFalse(any(menus.mapped("active")))
        # As in a new request: nothing about the hidden menus is cached.
        self.env.invalidate_all()
        self._activity(self.hotel)
        self.assertTrue(all(self.hotel.with_context(active_test=False).menu_ids.mapped("active")))
        self.assertFalse(any(self.restaurant.with_context(active_test=False).menu_ids.mapped("active")))
        self.company.l10n_id_pajak_bapenda = False
        self.assertFalse(any(menus.mapped("active")))

    def test_other_reports_open(self):
        for xmlid in ("report_coretax_l1_fs", "report_coretax_l1_pl", "report_coretax_l1_bs", "report_coretax_l5",
                      "report_coretax_l11b", "report_pph_21_25"):
            report = self.env.ref(f"l10n_id_coretax_dw.{xmlid}")
            options = report.get_options({"unfold_all": True})
            self.env["account.report"].browse(options["report_id"]).get_report_information(options)
