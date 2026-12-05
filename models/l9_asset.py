"""SPT Tahunan Badan, Lampiran 9: fiscal depreciation of the assets, as the XML Coretax imports."""

from datetime import date

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .coretax_tools import digits, download_action, escape

# Value in the XML, label, fiscal useful life in years (straight line, PMK 72/2023).
FISCAL_GROUPS = [
    ("Group 1", "Group 1 (4 years)", 4),
    ("Group 2", "Group 2 (8 years)", 8),
    ("Group 3", "Group 3 (16 years)", 16),
    ("Group 4", "Group 4 (20 years)", 20),
    ("Permanent", "Permanent Building (20 years)", 20),
    ("Non-permanent", "Non-permanent Building (10 years)", 10),
]
FISCAL_LIFE = {value: years for value, _label, years in FISCAL_GROUPS}
# Reference list of DJP's L9 template (djp_templates/spt_badan).
ASSET_CODES = [
    ("0401", "0401 Bicycle"),
    ("0402", "0402 Motorcycle"),
    ("0403", "0403 Passenger Car"),
    ("0404", "0404 Bus"),
    ("0405", "0405 Road Freight Vehicle"),
    ("0406", "0406 Special Purpose Vehicle"),
    ("0407", "0407 Train"),
    ("0408", "0408 Aeroplane"),
    ("0409", "0409 Ship"),
    ("0410", "0410 Machine"),
    ("0411", "0411 Cart or Trolley"),
    ("0412", "0412 Cruise Ship"),
    ("0413", "0413 Equipment"),
    ("0499", "0499 Other Movable Assets"),
    ("0707", "0707 Special Sports Equipment"),
    ("0708", "0708 Electronic Devices"),
    ("0709", "0709 Household Goods and Furniture"),
    ("0710", "0710 Office Equipment"),
    ("0711", "0711 Jet Ski"),
    ("0799", "0799 Other Assets"),
    ("0502", "0502 Residential Building"),
    ("0503", "0503 Business Building"),
    ("0504", "0504 Building for Lease"),
    ("0505", "0505 Apartment"),
    ("0599", "0599 Other Immovable Assets"),
]
# DJP: these codes are buildings, so their group is one of the building groups.
BUILDING_CODES = ("0502", "0503", "0504", "0505", "0599")
BUILDING_GROUPS = ("Permanent", "Non-permanent")
EXPORT_STATES = ("open", "paused", "close")


def fiscal_depreciation(cost, acquired, years, tax_year):
    """``(book value on 1 January, depreciation)`` of ``tax_year``; the month of acquisition counts in full."""
    annual = cost / years
    done = 0.0
    for year in range(acquired.year, tax_year + 1):
        months = 13 - acquired.month if year == acquired.year else 12
        amount = min(annual * months / 12, cost - done)
        if year == tax_year:
            return cost - done, amount
        done += amount
    return 0.0, 0.0


def _rupiah(value):
    return int(value + 0.5 + 1e-6)


class AccountAsset(models.Model):
    _inherit = "account.asset"

    l10n_id_fiscal_group = fields.Selection(
        [(value, label) for value, label, _years in FISCAL_GROUPS], "Fiscal Group",
        compute="_compute_l10n_id_fiscal_group", store=True, readonly=False, recursive=True, tracking=True,
        help="Fiscal depreciation group for the annual return (Lampiran 9). Taken from the asset model.")
    l10n_id_coretax_asset_code = fields.Selection(
        ASSET_CODES, "Coretax Asset Code",
        compute="_compute_l10n_id_coretax_asset_code", store=True, readonly=False, recursive=True, tracking=True,
        help="Asset code of Coretax Lampiran 9. Taken from the asset model.")

    # One compute per field: with a shared one, giving either value on create would stop the other being filled.
    @api.depends("model_id", "model_id.l10n_id_fiscal_group")
    def _compute_l10n_id_fiscal_group(self):
        """An empty value is filled from the model; a value already on the asset is kept."""
        for asset in self:
            asset.l10n_id_fiscal_group = asset.l10n_id_fiscal_group or asset.model_id.l10n_id_fiscal_group

    @api.depends("model_id", "model_id.l10n_id_coretax_asset_code")
    def _compute_l10n_id_coretax_asset_code(self):
        for asset in self:
            asset.l10n_id_coretax_asset_code = (
                asset.l10n_id_coretax_asset_code or asset.model_id.l10n_id_coretax_asset_code)

    @api.constrains("l10n_id_coretax_asset_code", "l10n_id_fiscal_group")
    def _check_l10n_id_building_group(self):
        for asset in self:
            if (asset.l10n_id_coretax_asset_code in BUILDING_CODES and asset.l10n_id_fiscal_group
                    and asset.l10n_id_fiscal_group not in BUILDING_GROUPS):
                raise ValidationError(self.env._(
                    "%s has a building asset code, so its Fiscal Group must be Permanent or Non-permanent Building.",
                    asset.name))


class L10nIdL9Export(models.TransientModel):
    _name = "l10n_id.l9.export"
    _description = "Coretax L9 Export"

    year = fields.Selection(
        "_selection_year", "Tax Year", required=True,
        default=lambda self: str(fields.Date.context_today(self).year - 1))
    asset_ids = fields.Many2many("account.asset", string="Assets", default=lambda self: self._default_asset_ids())

    @api.model
    def _selection_year(self):
        """From the year of the oldest asset to next year, newest first."""
        current = fields.Date.context_today(self).year
        oldest = self.env["account.asset"].search(
            [("acquisition_date", "!=", False)], order="acquisition_date", limit=1).acquisition_date
        first = min(oldest.year, current - 1) if oldest else current - 1
        return [(str(year), str(year)) for year in range(current + 1, first - 1, -1)]

    @api.model
    def _default_asset_ids(self):
        if self.env.context.get("active_model") != "account.asset":
            return False
        return self.env["account.asset"].browse(self.env.context.get("active_ids"))

    def _l9_assets(self):
        """The selected assets, else all of the selected companies, that were owned during the tax year."""
        assets = self.asset_ids or self.env["account.asset"].search([("company_id", "in", self.env.companies.ids)])
        year = int(self.year)
        first, last = date(year, 1, 1), date(year, 12, 31)
        return assets.filtered(
            lambda asset: asset.state in EXPORT_STATES
            and asset.acquisition_date and asset.acquisition_date <= last
            # Disposed of on 1 January: nothing left to depreciate this year (for example a transfer to a branch).
            and not (asset.disposal_date and asset.disposal_date <= first),
        ).sorted(lambda asset: (asset.acquisition_date, asset.id))

    def action_export(self):
        self.ensure_one()
        assets = self._l9_assets()
        if not assets:
            raise UserError(self.env._("No assets to export for tax year %s.", self.year))
        npwps = {digits(asset.company_id._coretax_nitku())[:16] for asset in assets} - {""}
        if len(npwps) > 1:
            raise UserError(self.env._("The assets belong to more than one NPWP. Select one NPWP at a time."))
        missing = assets.filtered(
            lambda asset: not (asset.l10n_id_fiscal_group and asset.l10n_id_coretax_asset_code))
        if missing:
            raise UserError(self.env._(
                "Set the Fiscal Group and Coretax Asset Code on these assets or their asset models:\n%s",
                "\n".join(f"{asset.name} ({asset.company_id.name})" for asset in missing)))
        return download_action(self.env, f"L9_PenyusutanAmortisasi_{self.year}.xml", self._l9_xml(assets))

    def _l9_row(self, asset):
        acquired = asset.acquisition_date
        opening, depreciation = fiscal_depreciation(
            asset.original_value, acquired, FISCAL_LIFE[asset.l10n_id_fiscal_group], int(self.year))
        return [
            ("CodeOfAsset", asset.l10n_id_coretax_asset_code), ("GroupOfAsset", asset.l10n_id_fiscal_group),
            ("MonthOfAcquisition", acquired.month), ("YearOfAcquisition", acquired.year),
            ("AcquisitionPrice", _rupiah(asset.original_value)), ("RemainingValue", _rupiah(opening)),
            ("CommercialMethode", "GL" if asset.method == "linear" else "SM"), ("FiscalMethode", "GL"),
            # The misspelling is DJP's element name.
            ("FiscalDepretiationThisYear", _rupiah(depreciation)),
            ("Notes", f"{(asset.name or '').strip()} ({asset.company_id.name}, Odoo asset {asset.id})"[:200]),
        ]

    def _l9_xml(self, assets):
        xml = [
            '<?xml version="1.0" encoding="utf-8"?>',
            ('<DepreciationAmortization xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
             'xsi:noNamespaceSchemaLocation="schema.xsd">'),
            "\t<ListOfDepreciation>",
        ]
        for asset in assets:
            xml.append("\t\t<Depreciation>")
            xml += [f"\t\t\t<{tag}>{escape(value)}</{tag}>" for tag, value in self._l9_row(asset)]
            xml.append("\t\t</Depreciation>")
        xml += ["\t</ListOfDepreciation>", "\t<ListOfAmortization>", "\t</ListOfAmortization>",
                "</DepreciationAmortization>", ""]
        return "\n".join(xml)
