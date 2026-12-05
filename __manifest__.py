{
    "name": "Indonesia - Coretax",
    "version": "19.0.15.0",
    "summary": "Coretax e-Bukti setup, tax reports and XML exports for Indonesia",
    "description": """
Accounting > Indonesia:

- e-Bukti: tax setting, object code on bill lines, one record per bill and object code (no journal entry)
- PPh Unifikasi: BPU XML export, Coretax CSV import, bill locked while filed
- e-Payslip: one PPh 21 record per employee and month, BPMP and BPA1 XML (Payroll > Payslips > e-Payslip)
- Monthly PP 55 report, and the year PPh 25 applies from (per company)
- PPh 21 / 25 report with the monthly payroll (BPMP) XML
- Coretax L1, L5 and L11-B (account formulas follow the 6-digit chart they were built on)
- Indonesia reports show whole rupiah, without decimals (ratios keep theirs)
- XLSX export of accounting reports follows the rounding unit of the report (whole Rp, thousands, millions)
- Coretax L9: fiscal depreciation XML from the assets (fiscal group and asset code on the asset model)
- Pajak Bapenda restaurant: daily food and beverage revenue from the Profit and Loss, with the tax on the total
- Pajak Bapenda parking and entertainment: daily turnover from the sales tax
- Pajak Bapenda hotel: monthly turnover report per invoice of the hotel journal, with check-in and check-out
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
        "data/pajak_bapenda_hotel_report.xml",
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
    "support": "vasu@trvmglobal.com",
    "license": "LGPL-3",
    "installable": True,
}
