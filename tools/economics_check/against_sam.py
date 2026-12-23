"""Works out one invented wind farm with NREL's finance model SAM and with this program, and prints the two side by side.

    pip install NREL-PySAM
    python tools/economics_check/against_sam.py

The figures it printed on 23 December 2026 (NREL-PySAM 8.0.0) are the reference values of tests/test_cash_flow.py.
SAM is needed for this check only: the program does not use it.
"""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import PySAM.Singleowner as so  # noqa: E402

import test_cash_flow as case  # noqa: E402
from bohemian_wind.economics import cashflow as cf  # noqa: E402

RUN = []                                    # SAM's results vanish with the object that made them


def sam(tax: float, loan: float):
    """45 MW, 158 GWh falling 0.5 % a year, 65 million, 30,000 a MW and 2 a MWh, 90 a MWh rising 1 %, 25 years."""
    s = so.default("WindPowerSingleOwner")
    RUN.append(s)
    for k, v in dict(analysis_period=25, construction_financing_cost=0, cost_debt_closing=0, cost_debt_fee=0, cost_other_financing=0, debt_option=0, debt_percent=loan, dscr_reserve_months=0,
                     equip1_reserve_cost=0, federal_tax_rate=[tax], state_tax_rate=[0], inflation_rate=2.5, real_discount_rate=7.0, months_working_reserve=0, months_receivables_reserve=0,
                     reserves_interest=0, salvage_percentage=0, system_capacity=45_000, term_int_rate=6, term_tenor=14, payment_option=0).items():
        setattr(s.FinancialParameters, k, v)
    s.Revenue.ppa_soln_mode, s.Revenue.ppa_price_input, s.Revenue.ppa_escalation = 1, [0.09], 1
    s.SystemCosts.om_capacity, s.SystemCosts.om_production, s.SystemCosts.total_installed_cost = [30.0], [2.0], 65e6
    d = s.Depreciation
    for k in dir(d):
        if k.startswith(("depr_alloc", "depr_bonus")):
            setattr(d, k, 0)
    d.depr_en_basis_mat, d.depr_alloc_custom_percent, d.depr_custom_schedule = 0, 100, [5.0] * 20      # a straight line over 20 years
    s.SystemOutput.gen, s.SystemOutput.degradation, s.SystemOutput.system_capacity = [158e6 / 8760] * 8760, [0.5], 45_000
    s.Lifetime.system_use_lifetime_output = 0
    s.execute(0)
    return s.Outputs


if __name__ == "__main__":
    f, c = case.sam_case()
    m = cf.measures(f, c)
    for name, tax, loan in (("before tax and debt", 0, 0), ("30 % tax", 30, 0), ("30 % tax and a loan of 60 %", 30, 60)):
        o = sam(tax, loan)
        x = cf.illustrate(f, c, cf.Finance(tax, cf.STRAIGHT, 20, loan, 6, 14))
        print(f"\n{name}\n  present value   SAM {o.project_return_aftertax_npv:,.2f}   here {np.sum(x['own_money'] * f.discount):,.2f}"
              f"\n  return, %       SAM {o.project_return_aftertax_irr:.6f}   here {x['own_money_irr']['irr_pct']:.6f}"
              f"\n  largest difference in any year's cash: {np.abs(np.array(o.cf_project_return_aftertax) - x['own_money']).max():.6f}")
        if not tax:
            print(f"  cost of energy, cents a kWh   SAM {o.lcoe_nom:.6f} nominal, {o.lcoe_real:.6f} real   here {m['cost_of_energy_level'] / 10:.6f}, {m['cost_of_energy'] / 10.25:.6f}")
        if loan:
            print(f"  yearly payment  SAM {o.cf_debt_payment_total[1]:,.2f}   here {x['service'][0]:,.2f}\n  lowest cover before tax   SAM {o.min_dscr:.6f}   here {x['least_cover_before_tax']:.6f}")
