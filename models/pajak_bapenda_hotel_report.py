"""The monthly hotel turnover report for the regional revenue office: one row per room booked on the invoices of the
hotel's journal, or per invoice when the stays are not recorded.

As agreed with the regional office, the figures are those of the invoices (amount before taxes), then the credit
notes are taken off: a credit note of a listed invoice lowers its row, any other credit note of the journal is a
commission, shared equally over the rows. The tax is the hotel tax rate on the net turnover. On screen only, the
report also lists those credit notes and compares the tax with the one booked.
"""

from odoo import api, fields, models
from odoo.exceptions import ValidationError

HOTEL = "hotel"
INVOICE_TYPES = ("out_invoice", "out_receipt")


class AccountMove(models.Model):
    _inherit = "account.move"

    def _l10n_id_hotel_stays(self):
        """``[{room, check_in, check_out, guests, amount}]`` of the invoice, one per room a hotel module records.

        No dependency on such a module: the dates are read from the sales order lines behind the invoice when they
        have the fields ``pms_checkin_date`` and ``pms_checkout_date``.
        """
        self.ensure_one()
        if "sale_line_ids" not in self.env["account.move.line"]._fields:
            return []
        sale_lines = self.sudo().invoice_line_ids.sale_line_ids
        if not {"pms_checkin_date", "pms_checkout_date"} <= set(sale_lines._fields):
            return []

        def value(line, name):
            return line[name] if name in line._fields else False

        return [{
            "room": value(line, "pms_room_type_id").display_name if value(line, "pms_room_type_id")
            else line.product_id.display_name,
            "check_in": line.pms_checkin_date,
            "check_out": line.pms_checkout_date,
            "guests": (value(line, "pms_adults") or 0) + (value(line, "pms_children") or 0),
            "amount": line.price_subtotal,
        } for line in sale_lines if line.pms_checkin_date and line.pms_checkout_date]


class BapendaLine(models.Model):
    _inherit = "l10n_id.bapenda.line"

    activity_code = fields.Char(related="bapenda_tax_id.code")
    journal_id = fields.Many2one(
        "account.journal", "Invoice Journal", ondelete="restrict", check_company=False,
        help="Hotel only: the report lists the invoices of this journal.")
    stay_dates_status = fields.Char("Stay Dates", compute="_compute_stay_dates_status")

    @api.constrains("company_id", "journal_id")
    def _check_journal(self):
        for line in self.filtered("journal_id"):
            journal = line.journal_id.sudo()
            if journal.type != "sale" or journal.company_id not in line.company_id.sudo().parent_ids:
                raise ValidationError(self.env._(
                    "%(journal)s is not a sales journal of %(company)s.",
                    journal=journal.name, company=line.company_id.name))

    @api.depends("bapenda_tax_id", "journal_id")
    def _compute_stay_dates_status(self):
        for line in self:
            if line.activity_code != HOTEL or not line.journal_id:
                line.stay_dates_status = False
                continue
            invoices = self.env["account.move"].sudo().search(
                [("journal_id", "=", line.journal_id.id), ("state", "=", "posted"),
                 ("move_type", "in", INVOICE_TYPES)], order="date desc, id desc", limit=50)
            dated = len(invoices.filtered(lambda move: move._l10n_id_hotel_stays()))
            if not invoices:
                line.stay_dates_status = self.env._("No posted invoice in this journal yet")
            elif not dated:
                line.stay_dates_status = self.env._(
                    "No check-in / check-out dates: contact the developer for a hotel module for Odoo")
            else:
                line.stay_dates_status = self.env._(
                    "%(dated)s of the last %(total)s invoices have check-in and check-out dates",
                    dated=dated, total=len(invoices))


class HotelTurnoverReportHandler(models.AbstractModel):
    _name = "l10n_id.hotel.turnover.report.handler"
    _inherit = "account.report.custom.handler"
    _description = "Hotel Turnover Report Handler"

    def _custom_options_initializer(self, report, options, previous_options):
        super()._custom_options_initializer(report, options, previous_options=previous_options)
        options["forced_domain"] = [
            *options.get("forced_domain", []),
            ("company_id.l10n_id_pajak_bapenda", "=", True),
            ("company_id.l10n_id_bapenda_line_ids.bapenda_tax_id.code", "=", HOTEL),
        ]

    def _caret_options_initializer(self):
        return {"l10n_id_hotel_invoice": [{"name": self.env._("Open Invoice"), "action": "caret_option_open_invoice"}]}

    def caret_option_open_invoice(self, options, params):
        report = self.env["account.report"].browse(options["report_id"])
        move_id = int(report._get_markup(params["line_id"]).rsplit("_", 1)[1])
        return {"type": "ir.actions.act_window", "res_model": "account.move", "res_id": move_id,
                "views": [(False, "form")]}

    def _dynamic_lines_generator(self, report, options, all_column_groups_expression_totals, warnings=None):
        companies = self.env["res.company"].browse(report.get_report_company_ids(options)).filtered(
            lambda company: company.l10n_id_pajak_bapenda
            and HOTEL in company.l10n_id_bapenda_line_ids.mapped("activity_code"))
        if not companies:
            return [(0, self._text(report, options, "none", self.env._(
                "No selected company files Hotel: choose it under Pajak Bapenda in the Accounting settings"), 1))]
        lines = []
        for company in companies:
            lines += self._company_lines(report, options, company)
        return [(0, line) for line in lines]

    def _company_lines(self, report, options, company):
        key = f"hotel_{company.id}"
        header = (
            ("object", self.env._("Tax Object: %s", company.name)),
            ("payer", self.env._("Taxpayer: %s", company.root_id.name)),
            ("npwpd", self.env._("NPWPD: %s", company.l10n_id_npwpd or "")),
            ("phone", self.env._("Phone / WhatsApp: %s", company.phone or "")),
        )
        lines = [self._text(report, options, f"{key}_{name}", text, 1 if name == "object" else 3)
                 for name, text in header]
        activity = company.l10n_id_bapenda_line_ids.filtered(lambda line: line.activity_code == HOTEL)
        taxes = (activity.tax_id | activity.old_tax_ids).with_context(active_test=False)
        if not taxes or not activity.journal_id:
            lines.append(self._text(report, options, f"{key}_setup", self.env._(
                "Select the sales tax and the invoice journal of Hotel under Pajak Bapenda in the Accounting settings"),
                2))
            return lines

        date_from = fields.Date.to_date(options["date"]["date_from"])
        date_to = fields.Date.to_date(options["date"]["date_to"])
        period = [("company_id", "=", company.id), ("date", ">=", date_from), ("date", "<=", date_to)]
        moves = self.env["account.move"].search(
            [*period, ("journal_id", "=", activity.journal_id.id), ("state", "=", "posted"),
             ("move_type", "in", (*INVOICE_TYPES, "out_refund"))], order="date, name, id")
        # Only documents that sell under the hotel tax.
        moves = moves.filtered(lambda move: move.line_ids.tax_ids & taxes)
        invoices = moves.filtered(lambda move: move.move_type != "out_refund")
        turnovers = {move: move.amount_untaxed_signed for move in invoices}
        commissions = self.env["account.move"]
        for refund in moves - invoices:
            if refund.reversed_entry_id in turnovers:
                turnovers[refund.reversed_entry_id] += refund.amount_untaxed_signed
            else:
                commissions |= refund
        commission = -sum(commissions.mapped("amount_untaxed_signed"))
        rows, undated = [], 0
        for move in invoices:
            stays = move._l10n_id_hotel_stays()
            undated += not stays
            # An invoice for several rooms is divided over them by the amount of each room.
            weights = [stay.get("amount") or 0 for stay in stays]
            parts = self._split(company, turnovers[move], weights if sum(weights) else [1] * len(stays or [None]))
            rows += [(move, stay, part) for stay, part in zip(stays or [None], parts, strict=True)]
        shares = self._split(company, commission, [1] * len(rows))

        totals = dict.fromkeys(("guests", "turnover", "commission", "net", "tax"), 0)
        for number, ((move, stay, turnover), share) in enumerate(zip(rows, shares, strict=True), start=1):
            net = turnover - share
            values = {
                "invoice": move.name,
                "room": stay["room"] if stay else self._item(move),
                "check_in": stay["check_in"] if stay else None,
                "check_out": stay["check_out"] if stay else None,
                "guests": stay["guests"] if stay else None,
                "turnover": turnover, "commission": share, "net": net,
                "tax": self._tax_on(company, net, self._tax_of(move, taxes, activity)),
            }
            for name in totals:
                totals[name] += values[name] or 0
            line = self._line(report, options, f"{key}_{number}_{move.id}", str(number), values, 3)
            line["caret_options"] = "l10n_id_hotel_invoice"
            lines.append(line)
        if not invoices and commissions:
            values = {"turnover": 0, "commission": commission, "net": -commission,
                      "tax": self._tax_on(company, -commission, activity.tax_id or taxes[:1])}
            totals.update(values)
            lines.append(self._line(report, options, f"{key}_only", self.env._("Credit notes"), values, 3))
        lines.append(self._line(report, options, f"{key}_total", self.env._("Total"), totals, 1))
        # The checks are for the accountant: they stay out of the file sent to the regional office.
        if not options.get("export_mode"):
            lines += self._check_lines(report, options, key, period, activity.journal_id, taxes, moves,
                                       commissions, totals["tax"], undated)
        return lines

    def _check_lines(self, report, options, key, period, journal, taxes, moves, commissions, tax, undated):
        company = journal.company_id
        lines = []
        for refund in commissions:
            line = self._line(report, options, f"{key}_credit_{refund.id}", self.env._(
                "Credit note %(name)s, %(partner)s", name=refund.name, partner=refund.partner_id.name or ""),
                {"invoice": refund.name, "commission": -refund.amount_untaxed_signed}, 3)
            line["caret_options"] = "l10n_id_hotel_invoice"
            lines.append(line)
        booked = -sum(moves.line_ids.filtered(lambda line: line.tax_line_id in taxes).mapped("balance"))
        if not company.currency_id.is_zero(booked - tax):
            lines.append(self._line(report, options, f"{key}_booked", self.env._(
                "Check: tax booked on these invoices and credit notes"), {"tax": booked}, 2))
            lines.append(self._line(report, options, f"{key}_difference", self.env._(
                "Check: booked minus reported tax"), {"tax": booked - tax}, 2))
        outside = self._booked_outside(period, journal, taxes)
        if not company.currency_id.is_zero(outside):
            lines.append(self._line(report, options, f"{key}_outside", self.env._(
                "Not in this report: tax booked outside the invoice journal"), {"tax": outside}, 2))
        if undated:
            lines.append(self._text(report, options, f"{key}_undated", self.env._(
                "%s invoices have no check-in / check-out dates: contact the developer for a hotel module for Odoo",
                undated), 2))
        return lines

    def _tax_of(self, move, taxes, activity):
        """The hotel tax used on the invoice, which may be an earlier rate."""
        return (move.line_ids.tax_line_id & taxes)[:1] or activity.tax_id or taxes[:1]

    def _tax_on(self, company, net, tax):
        return company.currency_id.round(net * tax.amount / 100)

    def _split(self, company, total, weights):
        """``total`` in proportion to ``weights``; the last part takes the rounding."""
        if not weights:
            return []
        parts = [company.currency_id.round(total * weight / sum(weights)) for weight in weights[:-1]]
        return [*parts, total - sum(parts)]

    def _item(self, move):
        """What was sold, for an invoice without stay details."""
        line = move.invoice_line_ids.filtered(
            lambda line: line.display_type == "product" and line.price_subtotal > 0)[:1]
        return line.product_id.display_name or (line.name or "").split("\n")[0]

    def _booked_outside(self, period, journal, taxes):
        """Tax generated in the period by entries that are not in the invoice journal, for example Point of Sale."""
        lines = self.env["account.move.line"].search(
            [*period, ("journal_id", "!=", journal.id), ("tax_line_id", "in", taxes.ids),
             ("parent_state", "=", "posted")])
        moves = lines.move_id
        # A late-invoiced Point of Sale order and its reversal cancel out.
        twice = self.env["l10n_id.pajak.bapenda.report.handler"]._coretax_bapenda_late_invoices(moves)
        return -sum(lines.filtered(lambda line: line.move_id not in twice).mapped("balance"))

    def _line(self, report, options, key, name, values, level):
        return {
            "id": report._get_generic_line_id(None, None, markup=key), "name": name, "level": level,
            "columns": [
                report._build_column_dict(values.get(column["expression_label"]), column, options=options)
                for column in options["columns"]
            ],
        }

    def _text(self, report, options, key, name, level):
        return {
            "id": report._get_generic_line_id(None, None, markup=key), "name": name, "level": level,
            "columns": [report._build_column_dict(None, column, options=options) for column in options["columns"]],
        }
