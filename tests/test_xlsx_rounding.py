from io import BytesIO

from openpyxl import load_workbook

from odoo.tests import tagged

from odoo.addons.l10n_id_coretax_dw.tests.common import CoretaxCommon


@tagged("post_install_l10n", "post_install", "-at_install")
class TestXlsxRounding(CoretaxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._move("out_invoice", "2026-03-10", cls.partner_a, 1234567.89, cls.env["account.tax"])

    def _amounts(self, rounding_unit):
        """The ``(value, number format)`` of the numeric cells of the exported Profit and Loss."""
        report = self.env.ref("account_reports.profit_and_loss")
        options = report.get_options({
            # Demo data can add a country variant, which would otherwise be opened instead of this report.
            "selected_variant_id": report.id,
            "rounding_unit": rounding_unit,
            "date": {"date_from": "2026-03-01", "date_to": "2026-03-31", "mode": "range", "filter": "custom"},
        })
        sheet = load_workbook(BytesIO(report.export_to_xlsx(options)["file_content"])).worksheets[0]
        return [(cell.value, cell.number_format) for row in sheet.iter_rows() for cell in row
                if isinstance(cell.value, (int, float)) and cell.value]

    def test_default_unit_is_unchanged(self):
        amounts = self._amounts("decimals")
        self.assertIn((1234567.89, "#,##0.00"), amounts)

    def test_whole_units_thousands_and_millions(self):
        for unit, expected in (("units", 1234568), ("thousands", 1235), ("millions", 1)):
            amounts = self._amounts(unit)
            self.assertIn((expected, "#,##0"), amounts, unit)
            self.assertNotIn("#,##0.00", {number_format for _value, number_format in amounts}, unit)
