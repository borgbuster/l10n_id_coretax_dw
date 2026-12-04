from datetime import date

from freezegun import freeze_time

from odoo import Command
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.common import TestPoSCommon


@tagged("post_install", "-at_install")
class TestBapendaPos(TestPoSCommon):
    """A Point of Sale sale counts once, whether or not it is invoiced, and stays on the day it was made."""

    def setUp(self):
        super().setUp()
        self.config = self.basic_config
        payable = self.copy_account(self.tax_received_account, {"name": "PB1 payable"})
        repartition = [Command.create({"repartition_type": "base"}),
                       Command.create({"repartition_type": "tax", "account_id": payable.id})]
        self.pb1 = self.env["account.tax"].create({
            "name": "PB1 POS test", "amount": 10, "type_tax_use": "sale", "price_include_override": "tax_excluded",
            "invoice_repartition_line_ids": repartition,
            "refund_repartition_line_ids": [Command.create({"repartition_type": "base"}),
                                            Command.create({"repartition_type": "tax", "account_id": payable.id})],
        })
        self.company.l10n_id_pajak_bapenda = True
        self.env["l10n_id.bapenda.line"].create({
            "company_id": self.company.id,
            "bapenda_tax_id": self.env.ref("l10n_id_coretax_dw.bapenda_tax_restaurant").id,
            "tax_id": self.pb1.id,
        })
        self.product = self.create_product("Dish", self.categ_basic, 100.0, tax_ids=self.pb1.ids)

    def _days(self, xmlid):
        report = self.env.ref(f"l10n_id_coretax_dw.{xmlid}")
        options = report.get_options({
            "date": {"mode": "range", "filter": "custom", "date_from": "2026-10-01", "date_to": "2026-10-31"}})
        lines = report._get_lines(options)
        labels = [column["expression_label"] for column in options["columns"]]
        result = {}
        for line in lines:
            if line.get("caret_options"):
                values = dict(zip(labels, (column["no_format"] for column in line["columns"]), strict=True))
                day = date.fromisoformat(report._get_markup(line["id"]).removeprefix("bapenda_"))
                result[day] = (round(values["total"], 2), round(values["pb1"], 2))
        return result

    def test_invoiced_orders_count_once(self):
        with freeze_time("2026-10-05 04:00:00"):
            self.open_new_session()
            orders = self._create_orders([
                {"pos_order_lines_ui_args": [(self.product, 1)], "uuid": "00100-010-0001"},
                {"pos_order_lines_ui_args": [(self.product, 2)], "uuid": "00100-010-0002", "is_invoiced": True,
                 "customer": self.customer},
                {"pos_order_lines_ui_args": [(self.product, 4)], "uuid": "00100-010-0003", "customer": self.customer},
            ])
            paid = sum(order.amount_total for order in orders.values())
            self.pos_session.post_closing_cash_details(paid)
            self.pos_session.close_session_from_ui()
        expected = {date(2026, 10, 5): (700.0, 70.0)}
        for xmlid in ("report_pajak_bapenda", "report_pajak_bapenda_booked"):
            self.assertEqual(self._days(xmlid), expected, xmlid)

        # Invoiced days later: Odoo posts the invoice and reverses the order out of the session on that day.
        late = orders["00100-010-0003"]
        with freeze_time("2026-10-20 04:00:00"):
            late.action_pos_order_invoice()
        self.assertEqual(late.account_move.state, "posted")
        for xmlid in ("report_pajak_bapenda", "report_pajak_bapenda_booked"):
            days = self._days(xmlid)
            self.assertEqual(days.pop(date(2026, 10, 20), (0.0, 0.0)), (0.0, 0.0), xmlid)
            self.assertEqual(days, expected, xmlid)

        # The invoice carries an earlier date than its reversal: still one sale, on the day it was made.
        late.account_move.button_draft()
        late.account_move.date = "2026-10-08"
        late.account_move.action_post()
        for xmlid in ("report_pajak_bapenda", "report_pajak_bapenda_booked"):
            self.assertEqual(self._days(xmlid), expected, xmlid)
