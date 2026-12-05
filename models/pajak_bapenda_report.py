"""The daily Pajak Bapenda reports of parking and entertainment, built from the journal items of each activity's sales
tax. The restaurant reports, in ``pajak_bapenda_restaurant_report``, reuse the daily rows but read the revenue
accounts.

Every line carrying the tax is part of its base. A line booked by a sale gets a column per account; a line booked
by another tax included in that base (a service charge, usually split over several accounts) is combined into one
column per tax group. Only posted journal items count, so a sales order never does, only its invoice, and an
invoiced Point of Sale order counts once: Odoo leaves it out of the session entry, or reverses it there.
"""

from odoo import fields, models
from odoo.fields import Domain
from odoo.tools import date_utils, format_date

from . import pajak_bapenda_split as split
from .coretax_tools import whole

TAX_COLUMN = split.PB1_COLUMN


class PajakBapendaReportHandler(models.AbstractModel):
    _name = "l10n_id.pajak.bapenda.report.handler"
    _inherit = "account.report.custom.handler"
    _description = "Pajak Bapenda Report Handler"
    # Show refunds and month-end entries on the sales days they belong to.
    _coretax_bapenda_spread = True

    def _custom_options_initializer(self, report, options, previous_options):
        super()._custom_options_initializer(report, options, previous_options=previous_options)
        code = self._coretax_bapenda_tax(report).code
        options["forced_domain"] = [
            *options.get("forced_domain", []),
            ("company_id.l10n_id_pajak_bapenda", "=", True),
            ("company_id.l10n_id_bapenda_line_ids.bapenda_tax_id.code", "=", code),
        ]
        self._coretax_bapenda_columns(report, options)

    def _coretax_bapenda_columns(self, report, options):
        """The report defines the total and tax columns; the ones before them follow what was booked."""
        fixed = {column["expression_label"]: column for column in options["columns"]}
        _daily, columns = self._coretax_bapenda_daily(report, options)
        options["columns"] = [
            *({**fixed["total"], "name": name, "expression_label": key} for key, name in columns),
            fixed["total"],
            fixed[TAX_COLUMN],
        ]

    def _caret_options_initializer(self):
        return {"l10n_id_bapenda_day": [
            {"name": self.env._("Journal Items of This Date"), "action": "caret_option_open_bapenda_day"}]}

    def caret_option_open_bapenda_day(self, options, params):
        report = self.env["account.report"].browse(options["report_id"])
        day = report._get_markup(params["line_id"]).removeprefix("bapenda_")
        period = {**options, "date": {**options["date"], "mode": "range", "date_from": day, "date_to": day}}
        lines, _taxes = self._coretax_bapenda_lines(report, period)
        return {
            "type": "ir.actions.act_window", "name": self.env._("Journal Items"), "res_model": "account.move.line",
            "views": [(False, "list"), (False, "form")], "domain": [("id", "in", lines.ids)],
        }

    def _dynamic_lines_generator(self, report, options, all_column_groups_expression_totals, warnings=None):
        bapenda_tax = self._coretax_bapenda_tax(report)
        companies = self.env["res.company"].browse(report.get_report_company_ids(options)).filtered(
            lambda company: company.l10n_id_pajak_bapenda
            and bapenda_tax in company.l10n_id_bapenda_line_ids.bapenda_tax_id)
        if not companies:
            return [(0, self._coretax_bapenda_line(report, options, "none", self.env._(
                "No selected company files %s: choose it under Pajak Bapenda in the Accounting settings",
                bapenda_tax.name), None, 1))]

        daily, _columns = self._coretax_bapenda_daily(report, options)
        totals = dict.fromkeys((column["expression_label"] for column in options["columns"]), 0.0)
        lines = [self._coretax_bapenda_line(report, options, "head", self.env._(
            "%s: turnover by date", ", ".join(companies.mapped("name"))), None, 1)]
        for day in sorted(daily):
            for key in totals:
                totals[key] += daily[day].get(key, 0.0)
            values = {key: daily[day].get(key, 0.0) for key in totals}
            line = self._coretax_bapenda_line(
                report, options, fields.Date.to_string(day), format_date(self.env, day), values, 3)
            line["caret_options"] = "l10n_id_bapenda_day"
            lines.append(line)
        lines.append(self._coretax_bapenda_line(report, options, "total", self.env._("Total"), totals, 1))
        return [(0, line) for line in lines]

    def _coretax_bapenda_line(self, report, options, key, name, values, level):
        return {
            "id": report._get_generic_line_id(None, None, markup=f"bapenda_{key}"), "name": name, "level": level,
            "columns": [
                report._build_column_dict(None if values is None else values[column["expression_label"]], column, options=options)
                for column in options["columns"]
            ],
        }

    def _coretax_bapenda_tax(self, report):
        """The return a report belongs to."""
        return self.env["l10n_id.bapenda.tax"].sudo().search([("report_ids", "in", report.ids)], limit=1)

    def _coretax_bapenda_daily(self, report, options):
        """``({date: {column: amount}}, [(column, name)])`` for the days of the selected period."""
        date_from, date_to, period = self._coretax_bapenda_period(options)
        entries, names = self._coretax_bapenda_entries(report, period)
        allocated = self._coretax_bapenda_allocate(entries)
        allocated = {day: values for day, values in allocated.items() if date_from <= day <= date_to}

        used = {column for values in allocated.values() for column, amount in values.items() if amount}
        # Sale accounts first, by code; then the combined tax columns.
        ordered = sorted(used - {TAX_COLUMN})
        keys = {column: f"column_{index}" for index, column in enumerate(ordered)}
        daily = {}
        for day, values in allocated.items():
            daily[day] = {keys[column]: whole(values[column]) for column in ordered if column in values}
            daily[day]["total"] = sum(daily[day].values())
            daily[day][TAX_COLUMN] = whole(values.get(TAX_COLUMN, 0.0))
        return daily, [(keys[column], names[column]) for column in ordered]

    def _coretax_bapenda_period(self, options):
        """``(first day, last day, options to read the entries with)``"""
        date_from = fields.Date.to_date(options["date"]["date_from"])
        date_to = fields.Date.to_date(options["date"]["date_to"])
        if self._coretax_bapenda_spread:
            # A refund can only move within its month, so whole months are needed even for a shorter period.
            start, end = date_utils.start_of(date_from, "month"), date_utils.end_of(date_to, "month")
        else:
            start, end = date_from, date_to
        return date_from, date_to, {**options, "date": {
            **options["date"], "mode": "range",
            "date_from": fields.Date.to_string(start), "date_to": fields.Date.to_string(end),
        }}

    def _coretax_bapenda_allocate(self, entries):
        """``{date: {column: amount}}``, with refunds and adjustments moved when the report spreads them."""
        if self._coretax_bapenda_spread:
            return split.allocate(entries)
        allocated = {}
        for _company, day, column, amount, _kind, _move in entries:
            values = allocated.setdefault(day, {})
            values[column] = values.get(column, 0.0) + amount
        return allocated

    def _coretax_bapenda_lines(self, report, options):
        """The journal items of the activity's taxes in the period: the base lines and the tax lines."""
        taxes = self.env["account.tax"].with_context(active_test=False).search(
            [("l10n_id_bapenda_tax_id", "=", self._coretax_bapenda_tax(report).id)])
        domain = report._get_options_domain(options, "strict_range") & (
            Domain("tax_ids", "in", taxes.ids) | Domain("tax_line_id", "in", taxes.ids))
        lines = self.env["account.move.line"].search(domain)
        twice = self._coretax_bapenda_late_invoices(lines.move_id)
        return lines.filtered(lambda line: line.move_id not in twice), taxes

    def _coretax_bapenda_late_invoices(self, moves):
        """The invoices made after their Point of Sale session closed, and the entries reversing those orders out of it.

        Both are left out, so the sale shows once, in the session entry of the day it was made. Together they add up
        to nothing, but their dates may differ from each other and from that day.
        """
        moves = moves.sudo()
        invoices = moves.filtered("pos_order_ids") | moves.reversed_pos_order_id.account_move
        reversals = moves.search([
            ("reversed_pos_order_id", "in", invoices.pos_order_ids.ids), ("state", "=", "posted")])
        # Only whole pairs: an invoice that also covers orders of a session still open has to stay.
        paired = invoices.filtered(
            lambda invoice: invoice.state == "posted"
            and invoice.pos_order_ids <= reversals.reversed_pos_order_id)
        pairs = paired | reversals.filtered(lambda move: move.reversed_pos_order_id.account_move in paired)
        return self.env["account.move"].browse(pairs.ids)

    def _coretax_bapenda_entries(self, report, options):
        """The entries for ``split.allocate`` and ``{column: name}`` of the turnover columns."""
        lines, taxes = self._coretax_bapenda_lines(report, options)
        adjustments = self._coretax_bapenda_adjustment_moves(lines.filtered(lambda line: line.tax_ids & taxes))
        entries, names = [], {}
        for line in lines:
            move = line.move_id
            if move.move_type == "out_refund":
                kind = split.REFUND
            elif move in adjustments:
                kind = split.ADJUSTMENT
            else:
                kind = split.SALE
            targets = []
            if line.tax_ids & taxes:
                if line.tax_line_id:
                    name = line.tax_line_id.tax_group_id.name
                    column = f"1 {name}"
                else:
                    # Account codes are company dependent.
                    account = line.account_id.with_company(line.company_id)
                    name = f"{account.code} {account.name}"
                    column = f"0 {name}"
                names[column] = name
                targets.append(column)
            # Only tax generated by the tax itself, so payments to the regency are left out.
            if line.tax_line_id in taxes:
                targets.append(TAX_COLUMN)
            entries.extend((line.company_id.id, line.date, column, -line.balance, kind, move.id) for column in targets)
        return entries, names

    def _coretax_bapenda_adjustment_moves(self, lines, neutral=False):
        """Miscellaneous journal entries (not Point of Sale ones) that take turnover out of the tax base.

        :param lines: the journal items making up the turnover
        :param neutral: also those that only move turnover between its columns
        """
        pos_journals = self.env["pos.config"].sudo().with_context(active_test=False).search([]).journal_id
        entries = lines.move_id.filtered(
            lambda move: move.move_type == "entry"
            and move.journal_id.type == "general"
            and move.journal_id.id not in pos_journals.ids,
        )

        def takes_out(move):
            sign = move.company_currency_id.compare_amounts(sum((move.line_ids & lines).mapped("balance")), 0)
            return sign > 0 or (neutral and not sign)

        return entries.filtered(takes_out)


class PajakBapendaBookedReportHandler(models.AbstractModel):
    _name = "l10n_id.pajak.bapenda.booked.report.handler"
    _inherit = "l10n_id.pajak.bapenda.report.handler"
    _description = "Pajak Bapenda As Booked Report Handler"
    _coretax_bapenda_spread = False
