"""PP 55 report: the 0.5% final income tax per month, what is withheld and booked, and the bill that pays it."""

from odoo import Command, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain
from odoo.tools import date_utils, format_date

from .coretax_tools import whole

RATE = 0.005
TURNOVER_LIMIT = 4800000000


class Pp55ReportHandler(models.AbstractModel):
    _name = "l10n_id.pp55.report.handler"
    _inherit = "account.report.custom.handler"
    _description = "PP 55 Report Handler"

    def _custom_options_initializer(self, report, options, previous_options):
        super()._custom_options_initializer(report, options, previous_options=previous_options)
        if self.env.user.has_group("account.group_account_invoice"):
            options["buttons"].append(
                {"name": self.env._("Create PP 55 Bill"), "sequence": 5, "action": "action_create_pp55_bill",
                 "always_show": True},
            )

    def _caret_options_initializer(self):
        create = {"name": self.env._("Create PP 55 Bill"), "action": "caret_option_create_pp55_bill"}
        show = {"name": self.env._("Open PP 55 Bill"), "action": "caret_option_open_pp55_bill"}
        return {"l10n_id_pp55_create": [create], "l10n_id_pp55_open": [show], "l10n_id_pp55_both": [show, create]}

    # ------------------------------------------------------------------ bills

    def action_create_pp55_bill(self, options):
        date_from = fields.Date.to_date(options["date"]["date_from"])
        date_to = fields.Date.to_date(options["date"]["date_to"])
        if (date_from.year, date_from.month) != (date_to.year, date_to.month):
            raise UserError(self.env._(
                "Filter the report on a single month first, or use the menu on the month's line."))
        return self._create_bill(options, date_utils.start_of(date_to, "month"))

    def caret_option_create_pp55_bill(self, options, params):
        return self._create_bill(options, self._line_month(options, params))

    def caret_option_open_pp55_bill(self, options, params):
        month = self._line_month(options, params)
        report = self.env["account.report"].browse(options["report_id"])
        bills = self._bills(self._pp55_companies(report, options).root_id, [date_utils.end_of(month, "month")])
        return self._open_bills(bills)

    def _line_month(self, options, params):
        report = self.env["account.report"].browse(options["report_id"])
        markup = report._get_markup(params["line_id"])
        return fields.Date.to_date(f"{markup.removeprefix('pp55_')}-01")

    def _open_bills(self, bills):
        if not bills:
            raise UserError(self.env._("There is no PP 55 bill for this month."))
        action = {
            "type": "ir.actions.act_window", "name": self.env._("PP 55 Bills"), "res_model": "account.move",
            "context": {"default_move_type": "in_invoice"},
        }
        if len(bills) == 1:
            return {**action, "res_id": bills.id, "views": [(False, "form")]}
        return {**action, "domain": [("id", "in", bills.ids)], "views": [(False, "list"), (False, "form")]}

    def _create_bill(self, options, month):
        """A draft vendor bill, dated the last day of the month, for what is neither withheld nor booked yet."""
        report = self.env["account.report"].browse(options["report_id"])
        companies = self._pp55_companies(report, options)
        root = companies.root_id
        if len(root) != 1:
            raise UserError(self.env._("Select the companies of one NPWP."))
        selected = self.env["res.company"].browse(report.get_report_company_ids(options))
        if self.env["res.company"].search([("id", "child_of", root.id)]) - selected:
            raise UserError(self.env._("Select %s with all its branches: PP 55 is paid per NPWP.", root.name))
        end = date_utils.end_of(month, "month")
        if root._l10n_id_pph25_applies(end):
            raise UserError(self.env._(
                "No PP 55 bill for %(month)s: PPh 25 applies to %(company)s from %(year)s.",
                month=f"{month:%m/%Y}", company=root.name, year=root.l10n_id_pph25_year))
        if end >= fields.Date.context_today(self):
            raise UserError(self.env._("Wait until the month is over."))
        account = root._l10n_id_pp55_expense_account()
        if not account:
            raise UserError(self.env._("Set the PP 55 Tax Expense Account of %s.", root.name))
        bills = self._bills(root, [end])
        draft = bills.filtered(lambda bill: bill.state == "draft")
        if draft:
            return self._open_bills(draft)
        values = self._monthly(report, {**options, "all_entries": False}, companies, month, end)[month]
        amount = values["due"] - values["withheld"] - values["booked"]
        if amount <= 0:
            raise UserError(self.env._("Nothing left to bill for %s.", f"{month:%m/%Y}"))
        label = self.env._("PP 55 final income tax %(month)s (0.5%% of %(turnover)s)",
                           month=f"{month:%m/%Y}", turnover=f"{round(values['turnover']):,}")
        bill = self.env["account.move"].with_company(root).create({
            "move_type": "in_invoice", "company_id": root.id, "partner_id": root._l10n_id_pp55_vendor().id,
            "invoice_date": end, "date": end, "invoice_date_due": date_utils.add(end, days=15),
            "ref": f"PP 55 {month:%m/%Y}", "l10n_id_pp55_month": end,
            "invoice_line_ids": [Command.create({
                "name": label, "account_id": account.id, "quantity": 1, "price_unit": amount,
                "tax_ids": [Command.clear()],
            })],
        })
        if root.l10n_id_pp55_payable_account_id:
            bill.line_ids.filtered(
                lambda line: line.display_type == "payment_term").account_id = root.l10n_id_pp55_payable_account_id
        return self._open_bills(bill)

    def _bills(self, roots, ends):
        """The bills of those months that still count: not cancelled, not reversed."""
        return self.env["account.move"].search([
            ("company_id", "in", roots.ids), ("move_type", "=", "in_invoice"), ("l10n_id_pp55_month", "in", ends),
            ("state", "!=", "cancel"), ("payment_state", "!=", "reversed"),
        ])

    def _payment_label(self, bills, values):
        if not bills:
            if values["due"] - values["withheld"] <= 0:
                return ""
            if values["booked"] >= values["due"] - values["withheld"]:
                return self.env._("Booked without a bill")
            return self.env._("Not billed")
        if any(bill.state == "draft" for bill in bills):
            return self.env._("Draft bill")
        states = set(bills.mapped("payment_state"))
        if states == {"paid"}:
            payable = bills.line_ids.filtered(lambda line: line.account_id.account_type == "liability_payable")
            dates = payable.matched_debit_ids.mapped("max_date")
            if not dates:
                return self.env._("Paid")
            return self.env._("Paid %s", format_date(self.env, max(dates)))
        if states <= {"paid", "in_payment"}:
            return self.env._("In payment, not yet on the bank")
        if "partial" in states:
            return self.env._("Partly paid")
        return self.env._("Not paid")

    # ------------------------------------------------------------------ lines

    def _pp55_companies(self, report, options):
        companies = self.env["res.company"].browse(report.get_report_company_ids(options))
        return companies.filtered(lambda company: company.root_id.country_id.code == "ID")

    def _dynamic_lines_generator(self, report, options, all_column_groups_expression_totals, warnings=None):
        companies = self._pp55_companies(report, options)
        if not companies:
            return [(0, self._text_line(report, options, "none", self.env._(
                "No Indonesian company is selected.")))]

        date_from = fields.Date.to_date(options["date"]["date_from"])
        date_to = fields.Date.to_date(options["date"]["date_to"])
        months = self._whole_months(self._monthly(report, options, companies, date_from, date_to))
        bills = self._bills(companies.root_id, [date_utils.end_of(month, "month") for month in months])
        today = fields.Date.context_today(self)
        lines, totals = [], dict.fromkeys(("turnover", "withheld", "booked", "due"), 0)
        for month, values in sorted(months.items()):
            for key in totals:
                totals[key] += values[key]
            end = date_utils.end_of(month, "month")
            own = bills.filtered(lambda bill, end=end: bill.l10n_id_pp55_month == end)
            remaining = values["due"] - values["withheld"] - values["booked"]
            pph25 = all(root._l10n_id_pph25_applies(end) for root in companies.root_id)
            can_create = not pph25 and end < today and remaining > 0 and not any(bill.state == "draft" for bill in own)
            line = self._amount_line(report, options, f"{month:%Y-%m}", f"{month:%m/%Y}", {
                **values, "bill": ", ".join(bill.name if bill.name and bill.name != "/" else self.env._("Draft")
                                            for bill in own),
                "payment": self.env._("PPh 25 applies") if pph25 and not own else (
                    self._payment_label(own, values) if end < today else ""),
            }, 3)
            if own or can_create:
                line["caret_options"] = "l10n_id_pp55_both" if own and can_create else (
                    "l10n_id_pp55_open" if own else "l10n_id_pp55_create")
            lines.append(line)
        lines.append(self._amount_line(report, options, "total", self.env._("Total"), totals, 1))

        year = self._whole_months(
            self._monthly(report, options, companies, date_to.replace(month=1, day=1), date_to))
        turnover = sum(values["turnover"] for values in year.values())
        lines.append(self._amount_line(
            report, options, "year", self.env._("Turnover of %s so far (limit 4.8 billion)", date_to.year),
            {"turnover": turnover}, 1))
        if turnover > TURNOVER_LIMIT:
            lines.append(self._text_line(report, options, "over", self.env._(
                "Turnover is above 4.8 billion: check from which year PP 55 no longer applies.")))
        for root in companies.root_id.filtered("l10n_id_pph25"):
            if root.l10n_id_pph25_year and int(root.l10n_id_pph25_year) <= date_to.year:
                lines.append(self._text_line(report, options, f"pph25_{root.id}", self.env._(
                    "%(company)s: PPh 25 applies from %(year)s, no PP 55 bills from then.", company=root.name, year=root.l10n_id_pph25_year)))
        return [(0, line) for line in lines]

    def _domain(self, report, options, companies, date_from, date_to):
        period = {
            **options,
            "date": {
                **options["date"], "mode": "range", "date_from": fields.Date.to_string(date_from),
                "date_to": fields.Date.to_string(date_to),
            },
        }
        return report._get_options_domain(period, "strict_range") & Domain("company_id", "in", companies.ids)

    def _whole_months(self, months):
        """The months as listed on the report; a bill is still computed from the booked amounts."""
        return {month: {key: whole(amount) for key, amount in values.items()} for month, values in months.items()}

    def _monthly(self, report, options, companies, date_from, date_to):
        """``{first day of month: amounts}`` for every month of the period."""
        months = {}
        month = date_from.replace(day=1)
        while month <= date_to:
            months[month] = dict.fromkeys(("turnover", "withheld", "booked", "due"), 0)
            month = date_utils.add(month, months=1)
        lines = self.env["account.move.line"]
        for root in companies.root_id:
            base = self._domain(report, options, companies.filtered(lambda c, root=root: c.root_id == root),
                                date_from, date_to)
            # The same accounts as the Revenue line of the Profit and Loss.
            sources = [("turnover", Domain("account_id.account_type", "=", "income"), "balance:sum", -1)]
            expense = root._l10n_id_pp55_expense_account()
            if expense:
                # PP 55 bills count in the month they pay (below), whatever their accounting date.
                sources.append(("booked", Domain("account_id", "=", expense.id)
                                & Domain("move_id.l10n_id_pp55_month", "=", False), "balance:sum", 1))
            # Only debits: clearing the prepaid account later must not reduce what customers withheld.
            if root.l10n_id_pp55_withheld_account_id:
                sources.append(("withheld", Domain("account_id", "=", root.l10n_id_pp55_withheld_account_id.id),
                                "debit:sum", 1))
            for key, domain, aggregate, sign in sources:
                for month, amount in lines._read_group(base & domain, ["date:month"], [aggregate]):
                    months[month][key] += sign * amount
            if expense:
                ends = {date_utils.end_of(month, "month"): month for month in months}
                billed = lines._read_group(
                    [("company_id", "=", root.id), ("account_id", "=", expense.id), ("parent_state", "=", "posted"),
                     ("move_id.l10n_id_pp55_month", "in", list(ends))],
                    ["move_id"], ["balance:sum"])
                for move, amount in billed:
                    months[ends[move.l10n_id_pp55_month]]["booked"] += amount
        for values in months.values():
            values["due"] = round(max(values["turnover"], 0) * RATE)
        return months

    def _amount_line(self, report, options, key, name, values, level):
        if "due" in values:
            values = {
                **values, "to_pay": values["due"] - values["withheld"],
                "difference": values["booked"] + values["withheld"] - values["due"],
            }
        return {
            "id": report._get_generic_line_id(None, None, markup=f"pp55_{key}"), "name": name, "level": level,
            "columns": [
                report._build_column_dict(values.get(column["expression_label"]), column, options=options)
                for column in options["columns"]
            ],
        }

    def _text_line(self, report, options, key, name):
        return {
            "id": report._get_generic_line_id(None, None, markup=f"pp55_{key}"), "name": name, "level": 2,
            "columns": [report._build_column_dict(None, column, options=options) for column in options["columns"]],
        }
