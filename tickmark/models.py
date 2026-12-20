"""Generators for realistic financial models: the task pool.

Each generator randomises sizes, layout and numbers, so every call yields a different
workbook. On mainnet the validators' generator seeds and extra templates stay private
(a hidden task bank), so a miner cannot regenerate the clean original.
"""
from __future__ import annotations

import random

import openpyxl
from openpyxl.utils.cell import get_column_letter as L

from .normalize import save_normalized


def _inputs_sheet(wb, title, rows, r0):
    ws = wb.active
    ws.title = title
    ws.cell(row=r0 - 1, column=1, value="Assumptions")
    addr = {}
    for i, (name, value, fmt) in enumerate(rows):
        r = r0 + i
        ws.cell(row=r, column=1, value=name)
        c = ws.cell(row=r, column=2, value=value)
        if fmt:
            c.number_format = fmt
        addr[name] = f"{title}!$B${r}"
    ws.column_dimensions["A"].width = 26
    return addr


def dcf(rng: random.Random, path: str) -> None:
    wb = openpyxl.Workbook()
    n = rng.randint(4, 7)
    a = _inputs_sheet(wb, "Inputs", [
        ("Base revenue", rng.choice([800, 1200, 2500, 4200, 9000]) * 1.0 + rng.randint(0, 99), "#,##0"),
        ("Growth", round(rng.uniform(0.03, 0.15), 3), "0.0%"),
        ("EBIT margin", round(rng.uniform(0.10, 0.30), 3), "0.0%"),
        ("Tax rate", rng.choice([0.17, 0.2, 0.21, 0.25, 0.28]), "0.0%"),
        ("D&A % revenue", round(rng.uniform(0.02, 0.06), 3), "0.0%"),
        ("Capex % revenue", round(rng.uniform(0.03, 0.08), 3), "0.0%"),
        ("NWC % revenue", round(rng.uniform(0.05, 0.15), 3), "0.0%"),
        ("Discount rate", round(rng.uniform(0.07, 0.12), 3), "0.0%"),
        ("Terminal growth", round(rng.uniform(0.01, 0.03), 3), "0.0%"),
        ("Net debt", rng.choice([150, 400, 900, 1600]) * 1.0 + rng.randint(0, 50), "#,##0"),
        ("Shares outstanding", rng.choice([50, 80, 120, 300]) * 1.0 + 0.5, "#,##0.0"),
    ], r0=3)
    ws = wb.create_sheet("DCF")
    r = rng.randint(2, 4)
    c0 = 3
    rows = ["Year", "Revenue", "EBIT", "Taxes", "NOPAT", "D&A", "Capex", "NWC", "Change in NWC",
            "Free cash flow", "Discount factor", "PV of FCF"]
    R = {name: r + i for i, name in enumerate(rows)}
    for name, row in R.items():
        ws.cell(row=row, column=1, value=name)
    for i in range(n):
        c = L(c0 + i)
        p = L(c0 + i - 1)
        ws[f"{c}{R['Year']}"] = i + 1
        ws[f"{c}{R['Revenue']}"] = (f"={a['Base revenue']}*(1+{a['Growth']})" if i == 0
                                    else f"={p}{R['Revenue']}*(1+{a['Growth']})")
        ws[f"{c}{R['EBIT']}"] = f"={c}{R['Revenue']}*{a['EBIT margin']}"
        ws[f"{c}{R['Taxes']}"] = f"={c}{R['EBIT']}*{a['Tax rate']}"
        ws[f"{c}{R['NOPAT']}"] = f"={c}{R['EBIT']}-{c}{R['Taxes']}"
        ws[f"{c}{R['D&A']}"] = f"={c}{R['Revenue']}*{a['D&A % revenue']}"
        ws[f"{c}{R['Capex']}"] = f"={c}{R['Revenue']}*{a['Capex % revenue']}"
        ws[f"{c}{R['NWC']}"] = f"={c}{R['Revenue']}*{a['NWC % revenue']}"
        ws[f"{c}{R['Change in NWC']}"] = (f"={c}{R['NWC']}-{a['Base revenue']}*{a['NWC % revenue']}" if i == 0
                                          else f"={c}{R['NWC']}-{p}{R['NWC']}")
        ws[f"{c}{R['Free cash flow']}"] = (f"={c}{R['NOPAT']}+{c}{R['D&A']}-{c}{R['Capex']}-{c}{R['Change in NWC']}")
        ws[f"{c}{R['Discount factor']}"] = f"=1/(1+{a['Discount rate']})^{c}{R['Year']}"
        ws[f"{c}{R['PV of FCF']}"] = f"={c}{R['Free cash flow']}*{c}{R['Discount factor']}"
    first, last = L(c0), L(c0 + n - 1)
    s = R["PV of FCF"] + 2
    out = {"Sum of PV of FCF": f"=SUM({first}{R['PV of FCF']}:{last}{R['PV of FCF']})",
           "Terminal value": f"={last}{R['Free cash flow']}*(1+{a['Terminal growth']})/({a['Discount rate']}-{a['Terminal growth']})",
           "PV of terminal value": f"=B{s + 1}*{last}{R['Discount factor']}",
           "Enterprise value": f"=B{s}+B{s + 2}",
           "Equity value": f"=B{s + 3}-{a['Net debt']}",
           "Value per share": f"=B{s + 4}/{a['Shares outstanding']}"}
    for i, (name, f) in enumerate(out.items()):
        ws.cell(row=s + i, column=1, value=name)
        ws.cell(row=s + i, column=2, value=f).number_format = "#,##0.00"
    ws.column_dimensions["A"].width = 22
    save_normalized(wb, path)


def loan(rng: random.Random, path: str) -> None:
    wb = openpyxl.Workbook()
    years = rng.choice([2, 3, 4, 5])
    ppy = rng.choice([4, 12])
    a = _inputs_sheet(wb, "Inputs", [
        ("Principal", float(rng.choice([50_000, 120_000, 250_000, 800_000]) + rng.randint(0, 999)), "#,##0"),
        ("Annual rate", round(rng.uniform(0.025, 0.09), 4), "0.00%"),
        ("Years", years, "0"),
        ("Payments per year", ppy, "0"),
    ], r0=3)
    ws = wb.create_sheet("Schedule")
    ws["A1"] = "Periodic rate"
    ws["B1"] = f"={a['Annual rate']}/{a['Payments per year']}"
    ws["A2"] = "Number of payments"
    ws["B2"] = f"={a['Years']}*{a['Payments per year']}"
    ws["A3"] = "Payment"
    ws["B3"] = f"={a['Principal']}*B1/(1-(1+B1)^(-B2))"
    h = 5
    for j, name in enumerate(["Period", "Opening balance", "Interest", "Principal", "Closing balance"]):
        ws.cell(row=h, column=1 + j, value=name)
    n = years * ppy
    for i in range(n):
        r = h + 1 + i
        ws[f"A{r}"] = i + 1
        ws[f"B{r}"] = f"={a['Principal']}" if i == 0 else f"=E{r - 1}"
        ws[f"C{r}"] = f"=B{r}*$B$1"
        ws[f"D{r}"] = f"=$B$3-C{r}"
        ws[f"E{r}"] = f"=B{r}-D{r}"
    last = h + n
    t = last + 2
    ws[f"A{t}"] = "Total interest"
    ws[f"B{t}"] = f"=SUM(C{h + 1}:C{last})"
    ws[f"A{t + 1}"] = "Total repaid"
    ws[f"B{t + 1}"] = f"=SUM(D{h + 1}:D{last})+B{t}"
    ws[f"A{t + 2}"] = "Final balance"
    ws[f"B{t + 2}"] = f"=E{last}"
    save_normalized(wb, path)


def var_model(rng: random.Random, path: str) -> None:
    """Value-at-Risk from spread changes. Change is (new - old) / AVERAGE(old, new):
    the London Whale spreadsheet divided by the SUM instead, which halved volatility."""
    wb = openpyxl.Workbook()
    days = rng.randint(15, 25)
    a = _inputs_sheet(wb, "Inputs", [
        ("Position notional", float(rng.choice([5e6, 2e7, 8e7, 2.5e8])), "#,##0"),
        ("Confidence z-score", 2.33, "0.00"),
        ("Holding period days", 10, "0"),
    ], r0=3)
    ws = wb.create_sheet("VaR")
    ws["A1"], ws["B1"], ws["C1"] = "Day", "Spread (bp)", "Relative change"
    level = rng.uniform(60, 140)
    for i in range(days):
        r = 2 + i
        level = max(5.0, level * (1 + rng.gauss(0, 0.03)))
        ws[f"A{r}"] = i + 1
        ws[f"B{r}"] = round(level, 2)
        if i > 0:
            ws[f"C{r}"] = f"=(B{r}-B{r - 1})/AVERAGE(B{r - 1},B{r})"
    last = 1 + days
    s = last + 2
    ws[f"A{s}"], ws[f"B{s}"] = "Daily volatility", f"=STDEV(C3:C{last})"
    ws[f"A{s + 1}"], ws[f"B{s + 1}"] = "Horizon volatility", f"=B{s}*SQRT({a['Holding period days']})"
    ws[f"A{s + 2}"], ws[f"B{s + 2}"] = "Value at Risk", f"={a['Position notional']}*B{s + 1}*{a['Confidence z-score']}"
    save_normalized(wb, path)


def cash_plan(rng: random.Random, path: str) -> None:
    wb = openpyxl.Workbook()
    months = 12
    a = _inputs_sheet(wb, "Inputs", [
        ("Opening cash", float(rng.choice([20_000, 60_000, 150_000]) + rng.randint(0, 999)), "#,##0"),
        ("Monthly sales", float(rng.choice([40_000, 90_000, 200_000]) + rng.randint(0, 999)), "#,##0"),
        ("Sales growth per month", round(rng.uniform(0.0, 0.04), 3), "0.0%"),
        ("Collected same month", round(rng.uniform(0.4, 0.8), 2), "0%"),
        ("COGS % sales", round(rng.uniform(0.35, 0.6), 2), "0%"),
        ("Salaries", float(rng.choice([15_000, 30_000, 60_000])), "#,##0"),
        ("Rent", float(rng.choice([3_000, 8_000, 15_000])), "#,##0"),
    ], r0=3)
    ws = wb.create_sheet("Cash")
    rows = ["Month", "Sales", "Collections", "COGS paid", "Salaries", "Rent", "Total payments",
            "Net cash flow", "Opening cash", "Closing cash"]
    R = {n: 2 + i for i, n in enumerate(rows)}
    for n, r in R.items():
        ws.cell(row=r, column=1, value=n)
    for i in range(months):
        c, p = L(2 + i), L(1 + i)
        ws[f"{c}{R['Month']}"] = i + 1
        ws[f"{c}{R['Sales']}"] = (f"={a['Monthly sales']}" if i == 0 else f"={p}{R['Sales']}*(1+{a['Sales growth per month']})")
        ws[f"{c}{R['Collections']}"] = (f"={c}{R['Sales']}*{a['Collected same month']}" if i == 0 else
                                        f"={c}{R['Sales']}*{a['Collected same month']}+{p}{R['Sales']}*(1-{a['Collected same month']})")
        ws[f"{c}{R['COGS paid']}"] = f"={c}{R['Sales']}*{a['COGS % sales']}"
        ws[f"{c}{R['Salaries']}"] = f"={a['Salaries']}"
        ws[f"{c}{R['Rent']}"] = f"={a['Rent']}"
        ws[f"{c}{R['Total payments']}"] = f"=SUM({c}{R['COGS paid']}:{c}{R['Rent']})"
        ws[f"{c}{R['Net cash flow']}"] = f"={c}{R['Collections']}-{c}{R['Total payments']}"
        ws[f"{c}{R['Opening cash']}"] = (f"={a['Opening cash']}" if i == 0 else f"={p}{R['Closing cash']}")
        ws[f"{c}{R['Closing cash']}"] = f"={c}{R['Opening cash']}+{c}{R['Net cash flow']}"
    last = L(1 + months)
    s = R["Closing cash"] + 2
    ws[f"A{s}"], ws[f"B{s}"] = "Year-end cash", f"={last}{R['Closing cash']}"
    ws[f"A{s + 1}"], ws[f"B{s + 1}"] = "Lowest closing cash", f"=MIN(B{R['Closing cash']}:{last}{R['Closing cash']})"
    ws[f"A{s + 2}"], ws[f"B{s + 2}"] = "Total payments", f"=SUM(B{R['Total payments']}:{last}{R['Total payments']})"
    save_normalized(wb, path)


def portfolio(rng: random.Random, path: str) -> None:
    wb = openpyxl.Workbook()
    k = rng.randint(3, 5)
    months = rng.randint(12, 24)
    names = rng.sample(["Equities", "Bonds", "Gold", "REITs", "Cash", "EM equities", "Credit"], k)
    w = [rng.random() for _ in range(k)]
    w = [round(x / sum(w), 3) for x in w]
    w[-1] = round(1 - sum(w[:-1]), 3)
    rows = [(f"Weight {n}", w[i], "0.0%") for i, n in enumerate(names)] + [("Risk-free rate (annual)", round(rng.uniform(0.01, 0.045), 4), "0.00%")]
    a = _inputs_sheet(wb, "Inputs", rows, r0=3)
    ws = wb.create_sheet("Returns")
    ws["A1"] = "Month"
    for j, n in enumerate(names):
        ws.cell(row=1, column=2 + j, value=n)
    pc = L(2 + k)
    ws[f"{pc}1"] = "Portfolio"
    for i in range(months):
        r = 2 + i
        ws[f"A{r}"] = i + 1
        for j in range(k):
            ws.cell(row=r, column=2 + j, value=round(rng.gauss(0.005, 0.02 + 0.01 * j), 4))
        terms = "+".join(f"{L(2 + j)}{r}*{a['Weight ' + names[j]]}" for j in range(k))
        ws[f"{pc}{r}"] = f"={terms}"
    last = 1 + months
    s = last + 2
    ws[f"A{s}"], ws[f"B{s}"] = "Mean monthly return", f"=AVERAGE({pc}2:{pc}{last})"
    ws[f"A{s + 1}"], ws[f"B{s + 1}"] = "Monthly volatility", f"=STDEV({pc}2:{pc}{last})"
    ws[f"A{s + 2}"], ws[f"B{s + 2}"] = "Sharpe ratio (annual)", f"=(B{s}*12-{a['Risk-free rate (annual)']})/(B{s + 1}*SQRT(12))"
    save_normalized(wb, path)


GENERATORS = {"dcf": dcf, "loan": loan, "var": var_model, "cash_plan": cash_plan, "portfolio": portfolio}

def operating_model(rng: random.Random, path: str) -> None:
    """Hard tier: a monthly operating model, 3-5 product lines over 24 or 36 months, with a P&L,
    cash and an annual summary (about 1,000-1,600 cells). Several lines need an annual figure
    turned monthly (/12, ^(1/12)), totals add separate product blocks, and tax is floored at zero
    with MAX(0, ...): unusual-looking but correct, so a careless auditor flags it."""
    wb = openpyxl.Workbook()
    k = rng.randint(3, 5)
    months = rng.choice([24, 36])
    names = rng.sample(["Core", "Premium", "Services", "Licences", "Hardware", "Support", "Online"], k)
    rows = []
    for n in names:
        rows += [(f"Units month 1 - {n}", float(rng.choice([400, 900, 2500, 6000]) + rng.randint(0, 99)), "#,##0"),
                 (f"Annual unit growth - {n}", round(rng.uniform(0.05, 0.4), 3), "0.0%"),
                 (f"Price - {n}", float(rng.choice([12, 35, 80, 240, 900])) + rng.randint(0, 9) * 0.5, "#,##0.00"),
                 (f"COGS % revenue - {n}", round(rng.uniform(0.25, 0.65), 3), "0.0%")]
    rows += [("Annual price increase", round(rng.uniform(0.01, 0.06), 3), "0.0%"),
             ("Annual salary per head", float(rng.choice([42_000, 60_000, 85_000, 110_000])), "#,##0"),
             ("Rent per month", float(rng.choice([4_000, 9_000, 20_000])), "#,##0"),
             ("Marketing % revenue", round(rng.uniform(0.03, 0.12), 3), "0.0%"),
             ("Capex per month", float(rng.choice([5_000, 15_000, 40_000])), "#,##0"),
             ("Useful life (years)", rng.choice([3, 4, 5]), "0"),
             ("Debt", float(rng.choice([200_000, 750_000, 2_000_000])), "#,##0"),
             ("Annual interest rate", round(rng.uniform(0.04, 0.11), 4), "0.00%"),
             ("Tax rate", rng.choice([0.19, 0.21, 0.25, 0.3]), "0.0%"),
             ("Opening cash", float(rng.choice([100_000, 400_000, 1_200_000])), "#,##0")]
    a = _inputs_sheet(wb, "Inputs", rows, r0=3)
    c0 = 3
    cols = [L(c0 + i) for i in range(months)]

    seg = wb.create_sheet("Segments")
    seg["A2"], seg["A3"] = "Month", "Year"
    for i, c in enumerate(cols):
        seg[f"{c}2"], seg[f"{c}3"] = i + 1, i // 12 + 1
    r = 5
    rev_rows, cogs_rows = [], []
    for n in names:
        seg[f"A{r}"] = n
        R = {"Units": r + 1, "Price": r + 2, "Revenue": r + 3, "COGS": r + 4}
        for lbl, row in R.items():
            seg[f"A{row}"] = lbl
        for i, c in enumerate(cols):
            p = cols[i - 1] if i else None
            seg[f"{c}{R['Units']}"] = (f"={a['Units month 1 - ' + n]}" if i == 0 else
                                       f"={p}{R['Units']}*(1+{a['Annual unit growth - ' + n]})^(1/12)")
            seg[f"{c}{R['Price']}"] = f"={a['Price - ' + n]}*(1+{a['Annual price increase']})^({c}$3-1)"
            seg[f"{c}{R['Revenue']}"] = f"={c}{R['Units']}*{c}{R['Price']}"
            seg[f"{c}{R['COGS']}"] = f"={c}{R['Revenue']}*{a['COGS % revenue - ' + n]}"
        rev_rows.append(R["Revenue"])
        cogs_rows.append(R["COGS"])
        r += 6
    tr, tc = r, r + 1
    seg[f"A{tr}"], seg[f"A{tc}"] = "Total revenue", "Total COGS"
    for c in cols:
        seg[f"{c}{tr}"] = "=" + "+".join(f"{c}{x}" for x in rev_rows)
        seg[f"{c}{tc}"] = "=" + "+".join(f"{c}{x}" for x in cogs_rows)

    pl = wb.create_sheet("P&L")
    lines = ["Month", "Revenue", "COGS", "Gross profit", "Headcount", "Salaries", "Rent", "Marketing",
             "Total opex", "EBITDA", "Capex", "Depreciation", "EBIT", "Interest", "Profit before tax",
             "Tax", "Net income", "Opening cash", "Cash flow", "Closing cash"]
    P = {n: 2 + i for i, n in enumerate(lines)}
    for n, row in P.items():
        pl[f"A{row}"] = n
    heads = float(rng.randint(6, 20))
    first = cols[0]
    for i, c in enumerate(cols):
        p = cols[i - 1] if i else None
        if i and i % 3 == 0:
            heads += rng.choice([0, 1, 1, 2])
        pl[f"{c}{P['Month']}"] = i + 1
        pl[f"{c}{P['Revenue']}"] = f"=Segments!{c}{tr}"
        pl[f"{c}{P['COGS']}"] = f"=Segments!{c}{tc}"
        pl[f"{c}{P['Gross profit']}"] = f"={c}{P['Revenue']}-{c}{P['COGS']}"
        pl[f"{c}{P['Headcount']}"] = heads
        pl[f"{c}{P['Salaries']}"] = f"={c}{P['Headcount']}*{a['Annual salary per head']}/12"
        pl[f"{c}{P['Rent']}"] = f"={a['Rent per month']}"
        pl[f"{c}{P['Marketing']}"] = f"={c}{P['Revenue']}*{a['Marketing % revenue']}"
        pl[f"{c}{P['Total opex']}"] = f"=SUM({c}{P['Salaries']}:{c}{P['Marketing']})"
        pl[f"{c}{P['EBITDA']}"] = f"={c}{P['Gross profit']}-{c}{P['Total opex']}"
        pl[f"{c}{P['Capex']}"] = f"={a['Capex per month']}"
        pl[f"{c}{P['Depreciation']}"] = f"=SUM(${first}{P['Capex']}:{c}{P['Capex']})/({a['Useful life (years)']}*12)"
        pl[f"{c}{P['EBIT']}"] = f"={c}{P['EBITDA']}-{c}{P['Depreciation']}"
        pl[f"{c}{P['Interest']}"] = f"={a['Debt']}*{a['Annual interest rate']}/12"
        pl[f"{c}{P['Profit before tax']}"] = f"={c}{P['EBIT']}-{c}{P['Interest']}"
        pl[f"{c}{P['Tax']}"] = f"=MAX(0,{c}{P['Profit before tax']}*{a['Tax rate']})"
        pl[f"{c}{P['Net income']}"] = f"={c}{P['Profit before tax']}-{c}{P['Tax']}"
        pl[f"{c}{P['Opening cash']}"] = (f"={a['Opening cash']}" if i == 0 else f"={p}{P['Closing cash']}")
        pl[f"{c}{P['Cash flow']}"] = f"={c}{P['Net income']}+{c}{P['Depreciation']}-{c}{P['Capex']}"
        pl[f"{c}{P['Closing cash']}"] = f"={c}{P['Opening cash']}+{c}{P['Cash flow']}"

    sm = wb.create_sheet("Summary")
    years = months // 12
    sm["A2"] = "Year"
    labels = ["Revenue", "EBITDA", "Net income", "EBITDA margin", "Year-end cash"]
    S = {n: 3 + i for i, n in enumerate(labels)}
    for n, row in S.items():
        sm[f"A{row}"] = n
    for y in range(years):
        c = L(2 + y)
        a0, a1 = cols[12 * y], cols[12 * y + 11]
        sm[f"{c}2"] = y + 1
        sm[f"{c}{S['Revenue']}"] = f"=SUM('P&L'!{a0}{P['Revenue']}:{a1}{P['Revenue']})"
        sm[f"{c}{S['EBITDA']}"] = f"=SUM('P&L'!{a0}{P['EBITDA']}:{a1}{P['EBITDA']})"
        sm[f"{c}{S['Net income']}"] = f"=SUM('P&L'!{a0}{P['Net income']}:{a1}{P['Net income']})"
        sm[f"{c}{S['EBITDA margin']}"] = f"={c}{S['EBITDA']}/{c}{S['Revenue']}"
        sm[f"{c}{S['Year-end cash']}"] = f"='P&L'!{a1}{P['Closing cash']}"
    t = S["Year-end cash"] + 2
    lastc = L(1 + years)
    sm[f"A{t}"], sm[f"B{t}"] = "Total net income", f"=SUM(B{S['Net income']}:{lastc}{S['Net income']})"
    sm[f"A{t + 1}"], sm[f"B{t + 1}"] = "Lowest closing cash", f"=MIN('P&L'!{first}{P['Closing cash']}:{cols[-1]}{P['Closing cash']})"
    save_normalized(wb, path)


# Hard tier generators live apart from GENERATORS, so standard rounds (and every published
# number from them) stay byte-identical.
HARD_GENERATORS = {"operating": operating_model}
