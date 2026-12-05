"""The daily restaurant reports for the regional revenue office: food and beverage revenue of each day, their total
and the restaurant tax on it.

The turnover is the Revenue of the Profit and Loss, every account of type Income, whatever tax the entries carry. The
regional office takes no further column, so the accounts chosen neither as food nor as beverage (discounts, refunds,
other sales) are shared between the two in proportion to the food and beverage sales of the day. The tax is the rate
of the activity's sales tax on the total of the day.
"""

from collections import defaultdict

from odoo import Command, api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain

from . import pajak_bapenda_split as split

RESTAURANT = "restaurant"
COLUMNS = ("food", "beverage")


class BapendaLine(models.Model):
    _inherit = "l10n_id.bapenda.line"

    food_account_ids = fields.Many2many(
        "account.account", "l10n_id_bapenda_line_food_account_rel", "line_id", "account_id", string="Food Accounts",
        help="Restaurant only: revenue accounts shown as food.")
    beverage_account_ids = fields.Many2many(
        "account.account", "l10n_id_bapenda_line_beverage_account_rel", "line_id", "account_id",
        string="Beverage Accounts", help="Restaurant only: revenue accounts shown as beverage.")

    @api.constrains("food_account_ids", "beverage_account_ids")
    def _check_revenue_accounts(self):
        for line in self:
            accounts = line.food_account_ids | line.beverage_account_ids
            if line.food_account_ids & line.beverage_account_ids:
                raise ValidationError(self.env._("An account is either food or beverage."))
            if any(account.account_type != "income" for account in accounts):
                raise ValidationError(self.env._("Food and beverage accounts must be of type Income."))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._fill_revenue_accounts()
        return lines

    def write(self, vals):
        result = super().write(vals)
        if "bapenda_tax_id" in vals:
            self._fill_revenue_accounts()
        return result

    @api.model
    def _fill_all_revenue_accounts(self):
        self.sudo().search([])._fill_revenue_accounts()

    def _fill_revenue_accounts(self):
        """Pick the food and beverage revenue accounts of a restaurant, creating the one a chart does not have."""
        wanted = (
            ("food_account_ids", ("food", "makanan"), "Food Sales", "Penjualan Makanan"),
            ("beverage_account_ids", ("beverage", "drink", "minuman"), "Beverage Sales", "Penjualan Minuman"),
        )
        for line in self.filtered(lambda line: line.activity_code == RESTAURANT):
            company = line.company_id.sudo()
            Account = self.env["account.account"].sudo().with_company(company.root_id).with_context(lang="en_US")
            revenue = Domain(Account._check_company_domain(company)) & Domain("account_type", "=", "income")
            for field, words, name, name_id in wanted:
                if line[field]:
                    continue
                accounts = Account.search(revenue & Domain.OR(Domain("name", "ilike", word) for word in words))
                accounts -= line.sudo().food_account_ids | line.sudo().beverage_account_ids
                if not accounts:
                    start = Account.search(revenue, limit=1).code or "400000"
                    accounts = Account.create({
                        "code": Account._search_new_account_code(start), "name": name, "account_type": "income",
                        "company_ids": [Command.set(company.root_id.ids)],
                    })
                    if self.env["res.lang"].search_count([("code", "=", "id_ID")], limit=1):
                        accounts.update_field_translations("name", {"id_ID": name_id})
                line.sudo()[field] = [Command.set(accounts.ids)]


class PajakBapendaRestaurantReportHandler(models.AbstractModel):
    _name = "l10n_id.pajak.bapenda.restaurant.report.handler"
    _inherit = "l10n_id.pajak.bapenda.report.handler"
    _description = "Pajak Bapenda Restaurant Report Handler"

    def _coretax_bapenda_columns(self, report, options):
        """The columns are those of the report."""

    def _dynamic_lines_generator(self, report, options, all_column_groups_expression_totals, warnings=None):
        bapenda_tax = self._coretax_bapenda_tax(report)
        missing = self.env["res.company"].browse(report.get_report_company_ids(options)).filtered(
            lambda company: company.l10n_id_pajak_bapenda
            and self._coretax_restaurant_activity(company)
            and not self._coretax_restaurant_activity(company).tax_id)
        if missing:
            return [(0, self._coretax_bapenda_line(report, options, "setup", self.env._(
                "Select the sales tax of %(activity)s under Pajak Bapenda in the Accounting settings of %(companies)s",
                activity=bapenda_tax.name, companies=", ".join(missing.mapped("name"))), None, 1))]
        lines = super()._dynamic_lines_generator(report, options, all_column_groups_expression_totals, warnings=warnings)
        # For the accountant: it stays out of the file sent to the regional office.
        names = not options.get("export_mode") and self._coretax_restaurant_other_accounts(report, options)
        if names:
            lines.append((0, self._coretax_bapenda_line(report, options, "other_accounts", self.env._(
                "Also in Food and Beverage, shared by their sales: %s", ", ".join(names)), None, 3)))
        return lines

    def _coretax_restaurant_other_accounts(self, report, options):
        """The names of the revenue accounts shared between food and beverage, in the order of the chart."""
        _date_from, _date_to, period = self._coretax_bapenda_period(options)
        lines, _taxes = self._coretax_bapenda_lines(report, period)
        accounts = self.env["account.account"]
        for company, items in lines.grouped("company_id").items():
            activity = self._coretax_restaurant_activity(company).sudo()
            accounts |= items.account_id - activity.food_account_ids - activity.beverage_account_ids
        return list(dict.fromkeys(accounts.sorted("code").mapped("name")))

    def _coretax_restaurant_activity(self, company):
        return company.l10n_id_bapenda_line_ids.filtered(lambda line: line.activity_code == RESTAURANT)

    def _coretax_bapenda_lines(self, report, options):
        """The journal items of the revenue accounts in the period, and the activity's taxes."""
        # A company that is also a hotel keeps the invoices of the hotel report out.
        hotels = self.env["l10n_id.bapenda.line"].sudo().search([("journal_id", "!=", False)]).filtered(
            lambda line: line.activity_code == "hotel")
        domain = report._get_options_domain(options, "strict_range") & Domain("account_id.account_type", "=", "income")
        if hotels:
            domain &= Domain("journal_id", "not in", hotels.journal_id.ids)
        lines = self.env["account.move.line"].search(domain)
        twice = self._coretax_bapenda_late_invoices(lines.move_id)
        taxes = self.env["account.tax"].with_context(active_test=False).search(
            [("l10n_id_bapenda_tax_id", "=", self._coretax_bapenda_tax(report).id)])
        return lines.filtered(lambda line: line.move_id not in twice), taxes

    def _coretax_bapenda_entries(self, report, options):
        lines, _taxes = self._coretax_bapenda_lines(report, options)
        # An entry that only moves revenue between accounts is spread like a month-end adjustment.
        adjustments = self._coretax_bapenda_adjustment_moves(lines, neutral=True)
        accounts = {
            company: (activity.sudo().food_account_ids, activity.sudo().beverage_account_ids)
            for company in lines.company_id
            for activity in [self._coretax_restaurant_activity(company)]
        }
        entries = []
        for line in lines:
            move = line.move_id
            food, beverage = accounts[line.company_id]
            column = "food" if line.account_id in food else "beverage" if line.account_id in beverage else "other"
            if move.move_type == "out_refund":
                kind = split.REFUND
            elif move in adjustments:
                kind = split.ADJUSTMENT
            else:
                kind = split.SALE
            entries.append((line.company_id.id, line.date, column, -line.balance, kind, move.id))
        return entries, {}

    def _coretax_bapenda_daily(self, report, options):
        date_from, date_to, period = self._coretax_bapenda_period(options)
        entries, _names = self._coretax_bapenda_entries(report, period)
        by_company = defaultdict(list)
        for entry in entries:
            by_company[entry[0]].append(entry)
        daily = {}
        # Company by company: each has its own rate.
        for company_id, items in by_company.items():
            company = self.env["res.company"].browse(company_id)
            rate = self._coretax_restaurant_activity(company).tax_id.sudo().amount
            allocated = self._coretax_bapenda_allocate(items)
            # For a day that sold neither food nor beverage.
            overall = [sum(values.get(column, 0.0) for values in allocated.values()) for column in COLUMNS]
            for day, values in allocated.items():
                if not date_from <= day <= date_to:
                    continue
                row = daily.setdefault(day, dict.fromkeys((*COLUMNS, "total", split.PB1_COLUMN), 0.0))
                total = sum(values.values())
                shares = self._coretax_restaurant_share(company, values, overall)
                for column, share in zip(COLUMNS, shares, strict=True):
                    row[column] += values.get(column, 0.0) + share
                row["total"] += total
                row[split.PB1_COLUMN] += company.currency_id.round(total * rate / 100)
        return daily, []

    def _coretax_restaurant_share(self, company, values, overall):
        """The day's other revenue as ``(food part, beverage part)``."""
        other = values.get("other", 0.0)
        for weights in ([values.get(column, 0.0) for column in COLUMNS], overall):
            weights = [max(weight, 0.0) for weight in weights]
            if sum(weights):
                food = company.currency_id.round(other * weights[0] / sum(weights))
                return food, other - food
        return other, 0.0


class PajakBapendaRestaurantBookedReportHandler(models.AbstractModel):
    _name = "l10n_id.pajak.bapenda.restaurant.booked.report.handler"
    _inherit = "l10n_id.pajak.bapenda.restaurant.report.handler"
    _description = "Pajak Bapenda Restaurant As Booked Report Handler"
    _coretax_bapenda_spread = False
