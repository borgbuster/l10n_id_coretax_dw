{
    "name": "Indonesia - Coretax",
    "version": "19.0.10.0",
    "summary": "Coretax e-Bukti setup, tax reports and XML exports for Indonesia",
    "description": """
Accounting > Indonesia:

- e-Bukti: tax setting, object code on bill lines, one record per bill and object code (no journal entry)
- PPh Unifikasi: BPU XML export, Coretax CSV import, bill locked while filed
- e-Payslip: one PPh 21 record per employee and month, BPMP and BPA1 XML (Payroll > Payslips > e-Payslip)
- Income tax regime per company (PP 55 or PPh 25) and the monthly PP 55 report
- PPh 21 / 25 report with the monthly payroll (BPMP) XML
- Coretax L1, L5 and L11-B (account formulas follow the 6-digit chart they were built on)
- XLSX export of accounting reports follows the rounding unit of the report (whole Rp, thousands, millions)
- Coretax L9: fiscal depreciation XML from the assets (fiscal group and asset code on the asset model)
- Pajak Bapenda: daily turnover per activity (restaurant, hotel, parking, entertainment), chosen per company
    """,
    "category": "Accounting/Localizations",
    "countries": ["id"],
    "depends": [
        "account_asset",
        "account_reports",
        "accountant",
        "l10n_id",
        "l10n_id_efaktur_coretax",
        "l10n_id_hr_payroll",
        "point_of_sale",
    ],
    "data": [
        "security/coretax_security.xml",
        "data/coretax_object_data.xml",
        "data/ebukti_sequence.xml",
        "data/coretax_reports.xml",
        "data/pajak_bapenda_report.xml",
        "data/pph_21_25_report.xml",
        "data/ebukti_report.xml",
        "data/coretax_menus.xml",
        "data/bapenda_tax_data.xml",
        "data/pp55_report.xml",
        "views/coretax_views.xml",
        "views/ebukti_views.xml",
        "views/account_tax_views.xml",
        "views/epayslip_views.xml",
        "views/res_config_settings_views.xml",
        "views/l9_views.xml",
    ],
    "author": "Vasu Mahajan",
    "license": "LGPL-3",
    "installable": True,
}
