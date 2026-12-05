"""Indonesian tax settings of a company. Income tax settings are set once per NPWP, on the main company."""

from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Accounts the Indonesian chart of accounts (l10n_id) creates.
PP55_CHART_ACCOUNTS = {
    "l10n_id_pp55_expense_account_id": ("l10n_id_61100120",),
}


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_id_pph25 = fields.Boolean("PPh 25")
    l10n_id_pph25_year = fields.Selection("_selection_l10n_id_pph25_year", "PPh 25 From Year")
    l10n_id_pajak_bapenda = fields.Boolean("Pajak Bapenda")
    l10n_id_npwpd = fields.Char("NPWPD", help="Regional taxpayer number, printed on the regional returns.")
    l10n_id_bapenda_line_ids = fields.One2many("l10n_id.bapenda.line", "company_id", "Bapenda Activities")
    l10n_id_pp55_expense_account_id = fields.Many2one("account.account", "PP 55 Tax Expense Account")
    l10n_id_pp55_withheld_account_id = fields.Many2one("account.account", "PP 55 Withheld by Customers Account")

    l10n_id_pp55_partner_id = fields.Many2one("res.partner", "PP 55 Bill Vendor")
    l10n_id_pp55_payable_account_id = fields.Many2one("account.account", "PP 55 Payable Account")

    @api.model
    def _selection_l10n_id_pph25_year(self):
        last = fields.Date.context_today(self).year + 5
        return [(str(year), str(year)) for year in range(2020, last + 1)]

    def _l10n_id_pph25_applies(self, day):
        """Whether PPh 25 has replaced PP 55 on ``day``."""
        self.ensure_one()
        return bool(self.l10n_id_pph25 and self.l10n_id_pph25_year and day.year >= int(self.l10n_id_pph25_year))

    def _l10n_id_pp55_expense_account(self):
        """The account set for PP 55, else the one of the localisation chart."""
        self.ensure_one()
        return (self.l10n_id_pp55_expense_account_id
                or self._l10n_id_pp55_chart_accounts("l10n_id_pp55_expense_account_id")[:1])

    def write(self, vals):
        result = super().write(vals)
        if "l10n_id_pajak_bapenda" in vals:
            self.env["l10n_id.bapenda.tax"]._sync_menus()
        return result

    def _l10n_id_pp55_chart_accounts(self, field_name):
        """The accounts of ``field_name`` that exist in this company's localisation chart."""
        self.ensure_one()
        template = self.env["account.chart.template"].with_company(self)
        accounts = self.env["account.account"]
        for xmlid in PP55_CHART_ACCOUNTS.get(field_name, ()):
            accounts |= template.ref(xmlid, raise_if_not_found=False) or accounts.browse()
        return accounts

    def _l10n_id_pp55_vendor(self):
        """The payee of PP 55 bills; created the first time when none is set."""
        self.ensure_one()
        if not self.l10n_id_pp55_partner_id:
            self.sudo().l10n_id_pp55_partner_id = self.env["res.partner"].sudo().create(
                {"name": "Kas Negara (PP 55)", "country_id": self.env.ref("base.id").id})
        return self.l10n_id_pp55_partner_id


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    l10n_id_is_branch = fields.Boolean(compute="_compute_l10n_id_is_branch")
    l10n_id_pajak_bapenda = fields.Boolean(related="company_id.l10n_id_pajak_bapenda", readonly=False)
    l10n_id_npwpd = fields.Char(related="company_id.l10n_id_npwpd", readonly=False)
    l10n_id_bapenda_line_ids = fields.One2many(related="company_id.l10n_id_bapenda_line_ids", readonly=False)
    l10n_id_pph25 = fields.Boolean(related="company_id.l10n_id_pph25", readonly=False)
    l10n_id_pph25_year = fields.Selection(related="company_id.l10n_id_pph25_year", readonly=False)
    l10n_id_pp55_expense_account_id = fields.Many2one(
        related="company_id.l10n_id_pp55_expense_account_id", readonly=False)
    l10n_id_pp55_withheld_account_id = fields.Many2one(
        related="company_id.l10n_id_pp55_withheld_account_id", readonly=False)
    l10n_id_pp55_partner_id = fields.Many2one(related="company_id.l10n_id_pp55_partner_id", readonly=False)
    l10n_id_pp55_payable_account_id = fields.Many2one(
        related="company_id.l10n_id_pp55_payable_account_id", readonly=False)

    @api.depends("company_id")
    def _compute_l10n_id_is_branch(self):
        for settings in self:
            settings.l10n_id_is_branch = bool(settings.company_id.parent_id)

    def execute(self):
        """PPh 25 needs its first year. Checked once everything is saved, since the fields are written singly."""
        result = super().execute()
        company = self.company_id
        if company.l10n_id_pph25 and not company.l10n_id_pph25_year:
            raise ValidationError(self.env._("Set the year PPh 25 applies from for %s.", company.name))
        return result
