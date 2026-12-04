"""The vendor bill of one month's PP 55 tax."""

from odoo import fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    l10n_id_pp55_month = fields.Date(
        "PP 55 Month", readonly=True, copy=False, index="btree_not_null",
        help="Last day of the month whose PP 55 tax this bill pays.")

    def _reverse_moves(self, default_values_list=None, cancel=False):
        """A credit note of a PP 55 bill belongs to the same month, so the two cancel out in the report."""
        default_values_list = default_values_list or [{} for _move in self]
        for move, values in zip(self, default_values_list, strict=True):
            if move.l10n_id_pp55_month:
                values["l10n_id_pp55_month"] = move.l10n_id_pp55_month
        return super()._reverse_moves(default_values_list=default_values_list, cancel=cancel)
