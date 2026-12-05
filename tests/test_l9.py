from base64 import b64decode

from lxml import etree

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from odoo.addons.l10n_id_coretax_dw.models.l9_asset import fiscal_depreciation
from odoo.addons.l10n_id_coretax_dw.tests.common import CoretaxCommon


@tagged("post_install_l10n", "post_install", "-at_install")
class TestCoretaxL9(CoretaxCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.model = cls.env["account.asset"].create({
            "name": "Electronics", "state": "model",
            "l10n_id_fiscal_group": "Group 1", "l10n_id_coretax_asset_code": "0708",
        })

    @classmethod
    def _asset(cls, name, cost, acquired, state="open", **values):
        asset = cls.env["account.asset"].create({
            "name": name, "original_value": cost, "acquisition_date": acquired, "model_id": cls.model.id, **values,
        })
        # Every asset is created as a draft; confirming it would also need accounts and a journal.
        asset.state = state
        return asset

    def _export(self, year, assets=None):
        wizard = self.env["l10n_id.l9.export"].create(
            {"year": str(year), "asset_ids": assets.ids if assets else []})
        action = wizard.action_export()
        attachment = self.env["ir.attachment"].browse(int(action["url"].split("/")[3].split("?")[0]))
        root = etree.fromstring(b64decode(attachment.datas))
        return [{child.tag: child.text for child in row} for row in root.find("ListOfDepreciation")]

    def test_fiscal_depreciation(self):
        acquired = self.env["account.asset"]._fields["acquisition_date"].to_date("2025-08-20")
        self.assertEqual(fiscal_depreciation(1500000, acquired, 4, 2025), (1500000, 156250))
        self.assertEqual(fiscal_depreciation(1500000, acquired, 4, 2026), (1343750, 375000))
        # Fully written off: the last year takes what is left, later years nothing.
        self.assertEqual(fiscal_depreciation(1500000, acquired, 4, 2029), (218750, 218750))
        self.assertEqual(fiscal_depreciation(1500000, acquired, 4, 2030), (0, 0))

    def test_values_come_from_the_model(self):
        asset = self._asset("Laptop", 6500000, "2025-08-01")
        self.assertEqual((asset.l10n_id_fiscal_group, asset.l10n_id_coretax_asset_code), ("Group 1", "0708"))
        asset.l10n_id_coretax_asset_code = "0413"
        self.model.l10n_id_coretax_asset_code = "0709"
        self.assertEqual(asset.l10n_id_coretax_asset_code, "0413", "a value set on the asset is kept")

    def test_export(self):
        laptop = self._asset("Laptop & bag", 6500000, "2025-08-01")
        building = self._asset(
            "Fit-out", 207000000, "2025-09-15", l10n_id_fiscal_group="Non-permanent",
            l10n_id_coretax_asset_code="0503")
        later = self._asset("Next year", 1000000, "2026-01-05")
        draft = self._asset("Draft", 1000000, "2025-02-01", state="draft")
        rows = self._export(2025, laptop + building + later + draft)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], {
            "CodeOfAsset": "0708", "GroupOfAsset": "Group 1", "MonthOfAcquisition": "8",
            "YearOfAcquisition": "2025", "AcquisitionPrice": "6500000", "RemainingValue": "6500000",
            "CommercialMethode": "GL", "FiscalMethode": "GL", "FiscalDepretiationThisYear": "677083",
            "Notes": f"Laptop & bag ({self.company.name}, Odoo asset {laptop.id})",
        })
        self.assertEqual((rows[1]["GroupOfAsset"], rows[1]["FiscalDepretiationThisYear"]), ("Non-permanent", "6900000"))

    def test_export_without_selection_takes_the_company_assets(self):
        self._asset("Printer", 3500000, "2025-09-01")
        self.assertEqual([row["AcquisitionPrice"] for row in self._export(2025)], ["3500000"])

    def test_disposed_on_first_of_january_is_not_in_that_year(self):
        old = self._asset("Transferred out", 6000000, "2025-03-01")
        old.write({"state": "close"})
        old.disposal_date = "2027-01-01"
        new = self._asset("Transferred in", 6000000, "2025-03-01")
        self.assertEqual([row["Notes"].split(" (")[0] for row in self._export(2027, old + new)], ["Transferred in"])
        self.assertEqual(len(self._export(2026, old)), 1, "it was still owned in 2026")

    def test_missing_values_and_unknown_code(self):
        asset = self._asset("Untagged", 5000000, "2025-03-01", model_id=False)
        with self.assertRaisesRegex(UserError, "Untagged"):
            self._export(2025, asset)
        with self.assertRaises(ValueError):
            asset.l10n_id_coretax_asset_code = "0700"

    def test_building_code_needs_a_building_group(self):
        asset = self._asset("Warehouse", 500000000, "2025-01-10", l10n_id_fiscal_group="Permanent",
                            l10n_id_coretax_asset_code="0503")
        with self.assertRaisesRegex(ValidationError, "Warehouse"):
            asset.l10n_id_fiscal_group = "Group 4"
        # The group coming from the model is checked too.
        with self.assertRaisesRegex(ValidationError, "Shed"):
            self._asset("Shed", 9000000, "2025-01-10", l10n_id_coretax_asset_code="0502")
