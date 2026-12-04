"""XLSX export of accounting reports follows the rounding unit chosen in the report.

Odoo writes report amounts to XLSX with 2 decimals whatever the unit; Coretax works in whole rupiah.
"""

from odoo import models
from odoo.tools.float_utils import float_round

ROUNDING_FACTORS = {"units": 1, "thousands": 1_000, "lakhs": 100_000, "millions": 1_000_000}
DECIMAL_FORMAT = "#,##0.00"
WHOLE_FORMAT = "#,##0"


class AccountReport(models.Model):
    _inherit = "account.report"

    def _inject_report_into_xlsx_sheet(self, options, workbook, sheet):
        factor = ROUNDING_FACTORS.get(options.get("rounding_unit"))
        if not factor:
            return super()._inject_report_into_xlsx_sheet(options, workbook, sheet)

        add_format = workbook.add_format

        def add_whole_format(properties=None):
            if properties and properties.get("num_format") == DECIMAL_FORMAT:
                properties = {**properties, "num_format": WHOLE_FORMAT}
            return add_format(properties)

        # The formats are created inside super(), so the number format is swapped while this sheet is written.
        workbook.add_format = add_whole_format
        try:
            report = self.with_context(l10n_id_xlsx_rounding_factor=factor)
            return super(AccountReport, report)._inject_report_into_xlsx_sheet(options, workbook, sheet)
        finally:
            del workbook.add_format

    def _get_cell_type_value(self, cell):
        cell_type, value = super()._get_cell_type_value(cell)
        factor = self.env.context.get("l10n_id_xlsx_rounding_factor")
        if (factor and cell_type == "text" and cell.get("figure_type") == "monetary"
                and isinstance(value, (int, float)) and not isinstance(value, bool)):
            value = float_round(value / factor, precision_digits=0, rounding_method="HALF-UP")
        return cell_type, value
