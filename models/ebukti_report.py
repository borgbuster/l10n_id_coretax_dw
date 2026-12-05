"""e-Bukti report: every e-Bukti and e-Payslip of the filtered period, and below them the tax due by status."""

from odoo import fields, models

from .coretax_tools import whole


class EbuktiReportHandler(models.AbstractModel):
    _name = "l10n_id.ebukti.report.handler"
    _inherit = "account.report.custom.handler"
    _description = "e-Bukti Report Handler"

    def _caret_options_initializer(self):
        return {
            "l10n_id.ebukti": [{"name": self.env._("Open e-Bukti"), "action": "caret_option_open_record_form"}],
            "l10n_id.epayslip": [{"name": self.env._("Open e-Payslip"), "action": "caret_option_open_record_form"}],
        }

    def _dynamic_lines_generator(self, report, options, all_column_groups_expression_totals, warnings=None):
        domain = [
            ("date", ">=", fields.Date.to_date(options["date"]["date_from"])),
            ("date", "<=", fields.Date.to_date(options["date"]["date_to"])),
            ("company_id", "in", report.get_report_company_ids(options)),
        ]
        documents = self.env["l10n_id.ebukti"].search(domain, order="date, name")
        # Payroll figures are only for users who may read them.
        payslips = self.env["l10n_id.epayslip"]
        hidden = False
        if payslips.has_access("read"):
            payslips = payslips.search(domain, order="date, name")
        else:
            hidden = bool(payslips.sudo().search_count(domain, limit=1))
        live = [doc for doc in documents if doc.state != "cancelled"]
        live_payslips = [doc for doc in payslips if doc.state != "cancelled"]
        states = dict(self.env["l10n_id.ebukti"]._fields["state"]._description_selection(self.env))
        lines = [self._header_line(report, options, "list", self.env._("e-Bukti of the period"))]
        for doc in documents:
            values = {
                "date": doc.date, "bill": doc.reference, "object": doc.object_id.code or "",
                "status": states[doc.state], "coretax_id": doc.coretax_number or "",
                "base": whole(doc.base), "amount": whole(doc.amount),
            }
            lines.append({
                "id": report._get_generic_line_id("l10n_id.ebukti", doc.id),
                "name": f"{doc.name}  {doc.partner_id.name or ''}",
                "level": 3,
                "caret_options": "l10n_id.ebukti",
                "columns": self._columns(report, options, values),
            })
        if payslips:
            lines.append(self._header_line(report, options, "payslips", self.env._("e-Payslip of the period")))
        forms = {"bpmp": "BPMP", "bpa1": "BPA1"}
        for doc in payslips:
            values = {
                "date": doc.date, "bill": forms[doc.form], "object": doc.tax_object,
                "status": states[doc.state], "coretax_id": doc.coretax_number or "",
                "base": whole(doc.gross), "amount": whole(doc.due),
            }
            lines.append({
                "id": report._get_generic_line_id("l10n_id.epayslip", doc.id),
                "name": f"{doc.name}  {doc.employee_id.name}",
                "level": 3,
                "caret_options": "l10n_id.epayslip",
                "columns": self._columns(report, options, values),
            })
        if hidden:
            lines.append(self._header_line(
                report, options, "hidden", self.env._("e-Payslips are not shown: payroll access is needed")))
        lines.append(self._header_line(report, options, "due", self.env._("Tax Due")))
        amounts = [(doc.state, whole(doc.base), whole(doc.amount)) for doc in live]
        amounts += [(doc.state, whole(doc.gross), whole(doc.due)) for doc in live_payslips]
        for state in ("not_filed", "filed"):
            lines.append(self._total_line(
                report, options, state, states[state], [row for row in amounts if row[0] == state]))
        lines.append(self._total_line(report, options, "total", self.env._("Total Tax Due"), amounts, level=1))
        return [(0, line) for line in lines]

    def _columns(self, report, options, values):
        return [
            report._build_column_dict(values.get(column["expression_label"]), column, options=options)
            for column in options["columns"]
        ]

    def _header_line(self, report, options, key, name):
        return {
            "id": report._get_generic_line_id(None, None, markup=key), "name": name, "level": 0,
            "columns": [report._build_column_dict(None, None) for _column in options["columns"]],
        }

    def _total_line(self, report, options, key, name, amounts, level=3):
        values = {"base": sum(row[1] for row in amounts), "amount": sum(row[2] for row in amounts)}
        return {
            "id": report._get_generic_line_id(None, None, markup=f"due_{key}"), "name": name, "level": level,
            "columns": self._columns(report, options, values),
        }
