from odoo.tests import tagged

from .common import CoretaxCommon


@tagged("post_install", "-at_install")
class TestEbuktiReport(CoretaxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        payable = cls._account("219102", "liability_current", "PPh 23")
        cls.pph = cls._enable_ebukti(cls._tax("PPh 23 2% report", -2, "purchase", payable))
        code = cls.env["l10n_id.coretax.object"].search([("tax", "=", "pph23")], limit=1)
        payee = cls.env["res.partner"].create({"name": "Vendor R", "coretax_object_id": code.id})
        bills = [cls._move("in_invoice", day, payee, price, cls.pph)
                 for day, price in (("2026-10-02", 1000000), ("2026-10-09", 2000000), ("2026-10-16", 4000000),
                                    ("2026-11-03", 8000000))]
        cls.docs = [bill.l10n_id_ebukti_ids for bill in bills]
        cls.docs[1].write({"coretax_number": "CTX-9", "state": "filed"})
        cls.docs[2].action_cancel()

    def _lines(self):
        report = self.env.ref("l10n_id_coretax_dw.report_ebukti")
        options = report.get_options({"date": {"mode": "range", "filter": "custom",
                                               "date_from": "2026-10-01", "date_to": "2026-10-31"}})
        labels = [column["expression_label"] for column in options["columns"]]
        return [
            (line["name"], {label: column.get("no_format") for label, column in zip(labels, line["columns"], strict=True)})
            for line in report._get_lines(options)
        ]

    def test_lists_the_period_and_totals_by_status(self):
        lines = self._lines()
        listed = [values for name, values in lines if name.startswith("EBK/")]
        self.assertEqual([values["amount"] for values in listed], [20000.0, 40000.0, 80000.0])
        self.assertEqual([values["status"] for values in listed], ["Not filed", "Filed", "Cancelled"])
        self.assertEqual(listed[1]["coretax_id"], "CTX-9")
        totals = {name: values["amount"] for name, values in lines[-3:]}
        self.assertEqual(totals, {"Not filed": 20000.0, "Filed": 40000.0, "Total Tax Due": 60000.0})

    def test_menus(self):
        menu = self.env.ref("l10n_id_coretax_dw.menu_ebukti_entries")
        self.assertEqual(menu.parent_id, self.env.ref("account.menu_finance_entries"))
        self.assertEqual(menu.action, self.env.ref("l10n_id_coretax_dw.action_ebukti"))
        self.assertEqual(self.env.ref("l10n_id_coretax_dw.menu_ebukti_report").action,
                         self.env.ref("l10n_id_coretax_dw.action_ebukti_report"))
