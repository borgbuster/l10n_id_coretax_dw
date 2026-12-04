"""PPh 21 / 25 report: Coretax monthly payroll (BPMP) XML from the e-Payslips of the filtered month."""

from calendar import monthrange

from odoo import fields, models
from odoo.exceptions import UserError

from . import coretax_pph21_ter as ter
from .coretax_tools import digits

TAX_OBJECT = "21-100-01"
DTP_LIMIT = 10000000


class Pph21ReportHandler(models.AbstractModel):
    _name = "l10n_id.pph21.report.handler"
    _inherit = "account.report.custom.handler"
    _description = "PPh 21 / 25 Report Handler"

    def _custom_options_initializer(self, report, options, previous_options):
        super()._custom_options_initializer(report, options, previous_options=previous_options)
        if self.env.user.has_group("hr_payroll.group_hr_payroll_user"):
            options["buttons"].append(
                {"name": self.env._("PPh 21 XML"), "sequence": 5, "action": "action_export_pph21_xml",
                 "always_show": True},
            )

    def action_export_pph21_xml(self, options):
        """Download the BPMP XML of the month shown on the report, from its e-Payslips that are not filed."""
        report = self.env["account.report"].browse(options["report_id"])
        date_from = fields.Date.to_date(options["date"]["date_from"])
        date_to = fields.Date.to_date(options["date"]["date_to"])
        if (date_from.year, date_from.month) != (date_to.year, date_to.month):
            raise UserError(self.env._("Filter the report on a single month first."))
        first = date_to.replace(day=1)
        last = date_to.replace(day=monthrange(date_to.year, date_to.month)[1])
        company_ids = report.get_report_company_ids(options)
        slips = self.env["hr.payslip"].search(
            [("date_to", ">=", first), ("date_to", "<=", last), ("state", "!=", "cancel"),
             ("company_id", "in", company_ids)],
        )
        model = self.env["l10n_id.epayslip"]
        model._l10n_id_sync(slips, revive=False)
        month = model.search([("date", "=", last), ("company_id", "in", company_ids), ("state", "!=", "cancelled")])
        final = month.filtered(lambda doc: doc.form == "bpa1")
        docs = (month - final).filtered(lambda doc: doc.state == "not_filed" and doc.gross > 0)
        excluded = sorted(final.filtered(lambda doc: doc.state == "not_filed").employee_id.mapped("name"))
        drafts = sorted(set(slips.filtered(lambda slip: slip.state == "draft").employee_id.mapped("name")))
        messages = []
        if excluded:
            messages.append(self.env._("File a BPA1 for: %s", ", ".join(excluded)))
        if drafts:
            messages.append(self.env._("Payslips still in draft are not included: %s", ", ".join(drafts)))
        if not docs:
            raise UserError("\n".join(
                [self.env._("No BPMP left to file in %s for the selected companies.", first.strftime("%m/%Y")),
                 *messages]))
        action = docs.action_export_xml()
        if not messages:
            return action
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": self.env._("Not everything is in the XML"),
                "message": ". ".join(messages),
                "type": "warning",
                "sticky": True,
                "next": action,
            },
        }

    def _coretax_pph21_needs_bpa1(self, slip):
        """December payslips, and the last payslip of a leaving employee, go on a BPA1 instead of a BPMP."""
        if slip.date_to.month == 12:
            return True
        if not slip.l10n_id_include_pkp_ptkp:
            return False
        end = slip.version_id.contract_date_end
        versions = slip.employee_id.version_ids.mapped("date_version")
        return not (end and versions and max(versions) > end)

    def _coretax_pph21_identity(self, slip, problems):
        """Who the payslip's employee is for Coretax; ``None``, with ``problems`` extended, when incomplete."""
        employee = slip.employee_id
        version = slip.version_id
        status = ter.PTKP.get(version.l10n_id_kode_ptkp or "")
        # The NIK serves as NPWP; fall back to the employee's current record when the payslip's version lacks it.
        tin = digits(version.identification_id or employee.identification_id)
        passport = (version.passport_id or employee.passport_id or "").strip()
        position = (employee.job_title or employee.job_id.name or "").strip()
        country = version.country_id or employee.country_id
        foreign = bool(country) and country.code != "ID"

        found = []
        if not status:
            found.append(self.env._("no PTKP code"))
        if foreign and not passport:
            found.append(self.env._("foreign employee (nationality %s) without passport number", country.name))
        elif not tin and not passport:
            found.append(self.env._("no NIK/NPWP and no passport"))
        elif tin and len(tin) not in (15, 16):
            found.append(self.env._("Identification No has %s digits", len(tin)))
        if not position:
            found.append(self.env._("no job title / position"))
        if found:
            problems.extend(f"{employee.name}: {text}" for text in found)
            return None
        return {
            "status": status, "tin": tin, "passport": passport, "position": position,
            "option": "Foreign" if foreign or not tin else "Resident",
        }
