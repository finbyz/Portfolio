# Investment Portfolio for ERPNext

Investment Portfolio is an open-source app for ERPNext by [FinByz Tech](https://finbyz.tech/erpnext). It tracks the shares, mutual funds and ETFs your company buys with its own money, and posts every buy and sell to your books as a journal entry.

Full guide with screenshots: [Investment Portfolio for ERPNext](https://finbyz.tech/erpnext/apps/investment-portfolio-erpnext)

## Who it is for

Holding companies, family-run groups and any business that invests surplus or treasury cash. If your accounts team keeps investments in a spreadsheet and posts journals by hand, this app moves that work into ERPNext, next to the rest of your accounts.

## The problem it solves

Standard ERPNext has no module for investments a company holds in other companies. Share Management records who owns shares in your own company, not the securities you buy. Without an app, each purchase, sale, brokerage charge and capital gain is a manual journal, and the holding position lives outside the ERP.

## What the app adds

- **Investment Portfolio**, a submittable document for each purchase lot: company, date, segment, category, script, quantity, entry price, entry charges and total cost of ownership. On submit it creates the entry journal: debit Capital Account and Investment Charges, credit Bank.
- **Sales in parts.** Enter exit quantity, price, charges and date, then click **Create Exit JV**. Each sale is kept as a row in the holding's exit table (Investment Portfolio Segment) with its own journal. The app credits the Capital Account at cost, debits Bank and charges, and books the gain or loss to the Investment Income Account. Status moves from Holding to Partially Exited to Exited as the pending quantity falls.
- **Existing holdings.** Tick **Is Existing** and link the journal you already posted, so opening positions come in without a second entry.
- **Bonus issues.** An **Apply Bonus** button on the Investment Portfolio list takes a script, ratio and bonus date, updates quantity and average price on every open lot, and keeps the record in an **Investment Corporate Action** document.
- **Splits.** Split one holding into new holdings, with a summary that checks amount and quantity match.
- **Masters:** Script (code, name, benchmark), Investment Segment and Category. Equity, Mutual Funds and ETF segments and Equity and Debt categories are created on install.
- **Default accounts on Company:** Bank, Capital, Investment Charges and Investment Income (custom fields in an Investment Portfolio Accounts section), picked up on every new lot and editable per transaction.
- **Two reports.** *Script-Wise Portfolio Holdings Report* shows balance quantity, average price, invested value and entry charges per script, with a chart. *Script-Wise Trade Book Report* lists every buy and sell with in and out quantities, running balance, average rate and journal link.
- **Safe cancellation.** Cancelling an exit journal removes that sale from the holding and resets the pending quantity.

Everything sits in a **Portfolio Management** workspace.

## Installation

```bash
cd ~/frappe-bench
bench get-app https://github.com/finbyz/Portfolio --branch version-16
bench --site your-site.local install-app portfolio
```

Use the branch that matches your ERPNext version (see below). On Frappe Cloud, add the app from the [Marketplace](https://cloud.frappe.io/marketplace/apps/portfolio).

## Set up and first use

1. Open your **Company** and fill the **Investment Portfolio Accounts** section: Bank Account, Capital Account (for example a demat or investments asset account), Investment Charges Account and Investment Income Account.
2. Check the **Investment Segment** and **Category** lists and add any you need. Create a **Script** for each security you hold.
3. Create a new **Investment Portfolio**: pick segment, category, script and date, then enter quantity and entry price. Charges are worked out from the total cost of ownership, or tick **Set Entry Charges Manually** to type them.
4. Submit. The entry journal is posted and the status becomes **Holding**.
5. When you sell, open the holding, fill the **Exit** section and click **Create Exit JV**. Repeat for each partial sale.
6. For a bonus issue, use **Apply Bonus** on the Investment Portfolio list. For a split, use the split section on the holding.
7. Run the **Script-Wise Portfolio Holdings Report** to see what you hold, and the **Script-Wise Trade Book Report** for the full history.

## Supported versions

| ERPNext | Branch |
| --- | --- |
| Version 16 | `version-16` (current release line, 16.0.1) |
| Version 15 | `version-15` |
| Version 14 | `version-14` (older, last updated 2024) |

The app needs ERPNext, as it posts Journal Entries and adds fields to Company.

## Licence

GNU General Public License v3.0. See [license.txt](license.txt).

## Documentation and support

- Full guide with screenshots: [Investment Portfolio for ERPNext](https://finbyz.tech/erpnext/apps/investment-portfolio-erpnext)
- More open-source apps: [ERPNext apps by FinByz](https://finbyz.tech/erpnext/apps)
- Need help with setup or changes? [Contact us](https://finbyz.tech/contact)

Built and maintained by [FinByz Tech](https://finbyz.tech/erpnext), an ERPNext partner founded in 2016.
