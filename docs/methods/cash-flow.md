# The yearly cash flow

**What it does.** From your cost table, the yearly energy and a tariff it works out every year of the project, and from the years: the cost of energy, the present value, the return, the payback and the tariff that breaks even.

> **[COMPLIANCE]** A developer's comparison of options from your own figures. Not a financial model for a lender, and not for financing decisions. It is before tax and debt.

| | |
|---|---|
| Tool | Yearly cash flow (`bohemian-wind tool run cash_flow`), module *Project economics* |
| Label | Experimental. The arithmetic is checked, as below, not the costs or the energy you type; no higher label has been given |
| Code | `bohemian_wind/economics/cashflow.py` |
| Changes a project's result | No. The cost of energy beside a layout stays as it is |

## Method

**Time.** Whole years. Year 0 is the last year of construction, years 1 to N are the years of operation. Money moves at the end of its year. Present values stand at the end of year 0; what is spent earlier is carried forward to it.

**Energy.** Normal year × (1 − ageing)^(year − 1) × the share reached in the first years × (1 − curtailment).

**Income.** Energy × tariff. The tariff can be one figure, a table by year, or a contract of some years with a price of your own after it.

**Costs.** From [the cost table](cost-table.md). The capital follows the shares you give for the years of construction. Items with years of their own stay in them. Decommissioning and the residual value fall in the last year.

**Real and nominal.** The tool starts in real terms: every amount in money of the price year, and a return above inflation. In nominal terms every amount is in money of its own year, and the return has inflation in it. Both give the same project when 1 + nominal = (1 + real) × (1 + inflation).

| Figure | What it is |
|---|---|
| Cost of energy | The one price for all the energy of the life, rising with inflation, at which the present value is zero |
| Tariff that breaks even | The same for the contract alone, with its own rise, given what the energy earns afterwards |
| Return (IRR) | The rate at which the present value is zero |
| Modified return (MIRR) | Spending brought back at one rate, income carried forward at another, and the rate that joins them |
| Payback | Years of operation until everything spent has come back: without a return, and with the one you ask for |

**A return that is not single.** Flows that change sign more than once can have several rates of return, or none. Every rate between −90 % and 1,000 % is looked for. With one above zero and one below it, caused by the cost of taking the wind farm down, the first is given and the second is named. With two above zero the tool gives no return, and says why.

## Tax and a loan, as an illustration

Off unless you ask. It is an illustration of the effect, not a financing model:

- one tax rate; the whole capital written off, land too, in a straight line or by the declining method (twice the straight line's share of what is left, and the straight line once that is more);
- losses carried forward without limit;
- one loan, drawn with the spending, its interest during construction added to it, paid back in equal yearly sums.

No tax holiday, reserve, fee, value-added or withholding tax. You type every rate. Give an inflation too: a loan's interest and a written-off sum do not rise with it.

## Starting values

| Value | Default | Where it comes from |
|---|---|---|
| Return | 8 % a year | A provisional starting value |
| Life | 25 years | The same |
| Ageing | 0 | None assumed; the tool warns. Published: 1.6 ± 0.2 % of output a year at 282 wind farms in the United Kingdom (Staffell and Green, 2014); 0.17 % for newer and 0.53 % for older plants over their first ten years in the United States (Hamilton and others, 2020) |
| Construction | All in year 0 | The convention of the simple formula |
| Inflation, tax, loan | None | Typed by you, or not used |

In a project they are settings of the project, under *Project economics*, and the same for every tool.

## Limits

- One energy a year. Good and bad wind years are not in it, nor the hours in which prices are low.
- Every price after a contract is your assumption. The program has no forecast.
- No working capital, reserves, value-added tax or duties, unless you give them as costs.
- A return above what you ask does not say that a project can be built or financed.

## How it was tested

`tests/test_cash_flow.py`, 29 tests:

| Case | Known answer | Got |
|---|---|---|
| 1,000 repaid by 162.7454 a year for 10 years | 10 % | 10.00000 % |
| Energy ageing 1.6 % a year | The closed sum of a growing annuity | the same to 12 figures |
| Only the inputs of `energy/cost.py`, three cases | Its cost of energy | the same to 12 figures |
| Three years with every kind of money | By hand | the same |
| One project in real and nominal terms, three kinds of tariff | Equal | equal to 10 figures |
| NREL manual, 1995: five years with tax and declining write-off | Flows 7,274 / 6,558 / 6,223 / 6,087 / 6,259; present value 13,572 in both terms; return 61.2 %; modified 32.9 %; life-cycle cost 15,091 | 7,274 / 6,558 / 6,223 / 6,087 / 6,259; 13,572; 61.2 %; 32.95 %; 15,091 |
| The same manual: two projects and a payback | 28.9 %, 31.8 %; 6 and 8 years | 28.9 %, 31.8 %; 6.0 and 8.0 years |
| NREL Cost of Wind Energy Review, 2024 edition, six projects | 42, 117, 181, 240, 174, 80 USD per MWh | the same |
| NREL's finance model SAM (NREL-PySAM 8.0.0), an invented 45 MW wind farm | Present value 53,693,782; with 30 % tax 26,573,885; with a loan too 37,800,216 | the same; no year differs by more than 0.00001 |
| numpy-financial 1.1.0, 40 random projects | Present value, return, modified return, loan payments | the same to 6 figures or more |
| Flows with two returns (10 % and 20 %; 10 % and 10.05 %), with none, and with one below zero | Found and said | found and said |

To repeat the comparison with SAM: `python tools/economics_check/against_sam.py`. Neither SAM nor numpy-financial is part of the program.

The manual's text gives the first year's running cost as 2,300 in one place. Its own table uses 1,300, which is what reproduces its results.

## Sources

- W. Short, D. J. Packey and T. Holt, [A Manual for the Economic Evaluation of Energy Efficiency and Renewable Energy Technologies](https://www.nrel.gov/docs/legosti/old/5173.pdf), NREL/TP-462-5173, 1995.
- NREL, [Cost of Wind Energy Review: 2024 Edition](https://nrel.gov/docs/fy25osti/91775.pdf), NREL publication 91775.
- I. Staffell and R. Green, [How does wind farm performance decline with age?](https://ui.adsabs.harvard.edu/abs/2014REne...66..775S), Renewable Energy volume 66, page 775, 2014.
- S. D. Hamilton and others, [How does wind project performance change with age in the United States?](https://emp.lbl.gov/publications/how-does-wind-project-performance), Joule 4, 2020.
