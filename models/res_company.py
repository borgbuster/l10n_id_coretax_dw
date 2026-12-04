"""Indonesian tax settings of a company. The income tax regime is set once per NPWP, on the main company."""

from odoo import api, fields, models
from odoo.exceptions import ValidationError

INCOME_TAX_REGIMES = [
    ("pp55", "PP 55: 0.5% final tax on turnover"),
    ("pph25", "PPh Badan with PPh 25 instalments"),
]
# Accounts the Indonesian chart of accounts (l10n_id) creates.
PP55_CHART_ACCOUNTS = {
    "l10n_id_pp55_expense_account_id": ("l10n_id_61100120",),
}


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_id_income_tax_regime = fields.Selection(INCOME_TAX_REGIMES, "Income Tax Regime")
    l10n_id_pajak_bapenda = fields.Boolean("Pajak Bapenda")
    l10n_id_bapenda_line_ids = fields.One2many("l10n_id.bapenda.line", "company_id", "Bapenda Activities")
    l10n_id_pp55_expense_account_id = fields.Many2one("account.account", "PP 55 Tax Expense Account")
    l10n_id_pp55_withheld_account_id = fields.Many2one("account.account", "PP 55 Withheld by Customers Account")

    l10n_id_pp55_partner_id = fields.Many2one("res.partner", "PP 55 Bill Vendor")
    l10n_id_pp55_payable_account_id = fields.Many2one("account.account", "PP 55 Payable Account")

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
    l10n_id_bapenda_line_ids = fields.One2many(related="company_id.l10n_id_bapenda_line_ids", readonly=False)
    l10n_id_income_tax_regime = fields.Selection(related="company_id.l10n_id_income_tax_regime", readonly=False)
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
        """PP 55 needs its expense account. Checked once everything is saved, since the fields are written singly."""
        result = super().execute()
        company = self.company_id
        if company.l10n_id_income_tax_regime == "pp55" and not company.l10n_id_pp55_expense_account_id:
            raise ValidationError(self.env._("Set the PP 55 Tax Expense Account of %s.", company.name))
        return result

    @api.onchange("l10n_id_income_tax_regime")
    def _onchange_l10n_id_income_tax_regime(self):
        if self.l10n_id_income_tax_regime == "pp55":
            name = "l10n_id_pp55_expense_account_id"
            if not self[name]:
                self[name] = self.company_id._l10n_id_pp55_chart_accounts(name)
