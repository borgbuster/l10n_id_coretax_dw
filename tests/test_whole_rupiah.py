from odoo.tests import tagged

from .common import CoretaxCommon

REPORTS = (
    "report_coretax_l1_pl", "report_coretax_l1_bs", "report_coretax_l1_fs", "report_coretax_l5",
    "report_coretax_l11b", "report_ebukti", "report_pp55", "report_pph_21_25", "report_hotel_turnover",
    "report_pajak_bapenda", "report_pajak_bapenda_booked", "report_pajak_bapenda_parking",
    "report_pajak_bapenda_parking_booked", "report_pajak_bapenda_entertainment",
    "report_pajak_bapenda_entertainment_booked",
)


@tagged("post_install", "-at_install")
class TestWholeRupiah(CoretaxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # 4002 is a turnover account of Coretax L5.
        cls._move("out_invoice", "2026-03-10", cls.partner_a, 1234567.89, cls.env["account.tax"],
                  cls._account("400200", "income"))

    def _report(self, name, **previous):
        report = self.env.ref(f"l10n_id_coretax_dw.{name}")
        options = report.get_options({
            "selected_variant_id": report.id,
            "date": {"date_from": "2026-03-01", "date_to": "2026-03-31", "mode": "range", "filter": "custom"},
            **previous,
        })
        return report, options

    def test_every_report_of_the_module_shows_whole_rupiah(self):
        ours = self.env["ir.model.data"].search(
            [("module", "=", "l10n_id_coretax_dw"), ("model", "=", "account.report")])
        self.assertEqual(sorted(ours.mapped("name")), sorted(REPORTS))
        for name in REPORTS:
            report, options = self._report(name, rounding_unit="decimals")
            self.assertEqual(options["rounding_unit"], "units", name)
            self.assertNotIn("decimals", options["rounding_unit_names"], name)
            # A section of a composite report opens through that report.
            report.browse(options["report_id"])._get_lines(options)

    def test_thousands_stay_available(self):
        self.assertEqual(self._report("report_pp55", rounding_unit="thousands")[1]["rounding_unit"], "thousands")

    def test_formula_report_amounts_are_whole(self):
        report, options = self._report("report_coretax_l5")
        amounts = [column["no_format"] for line in report._get_lines(options) for column in line["columns"]
                   if column.get("figure_type") == "monetary" and column.get("no_format")]
        self.assertIn(1234568.0, amounts)
        self.assertFalse([amount for amount in amounts if amount != int(amount)])

    def test_ratio_keeps_its_decimals(self):
        report, options = self._report("report_coretax_l11b")
        self.assertNotIn("integer_rounding", options)
        self.assertEqual(report._format_value(options, 3.456, "float"), "3.46")

    def test_other_reports_keep_decimals(self):
        report = self.env.ref("account_reports.profit_and_loss")
        options = report.get_options({"selected_variant_id": report.id})
        self.assertEqual(options["rounding_unit"], "decimals")
        self.assertIn("decimals", options["rounding_unit_names"])
