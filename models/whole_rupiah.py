"""The Indonesian reports of this module show whole rupiah: no decimals on screen, in PDF or in XLSX.

The reports built from formulas also use Odoo's Integer Rounding (``integer_rounding`` on the report), and the report
handlers round their rows before adding them, so that the rows give the total.
"""

from odoo import fields, models


class AccountReport(models.Model):
    _inherit = "account.report"

    l10n_id_whole_rupiah = fields.Boolean("Whole Rupiah Only")

    def _init_options_rounding_unit(self, options, previous_options):
        super()._init_options_rounding_unit(options, previous_options)
        if self.l10n_id_whole_rupiah:
            options["l10n_id_whole_rupiah"] = True
            options["rounding_unit_names"].pop("decimals", None)
            if options["rounding_unit"] == "decimals":
                options["rounding_unit"] = "units"

    def _format_value(self, options, value, figure_type, format_params=None):
        # Only amounts lose their decimals: Odoo applies the rounding unit to ratios too.
        if options.get("l10n_id_whole_rupiah") and figure_type == "float":
            options = {**options, "rounding_unit": "decimals"}
            format_params = {**(format_params or {}), "digits": 2}
        return super()._format_value(options, value, figure_type, format_params=format_params)
