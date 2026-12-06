from datetime import date
from decimal import Decimal
from unittest import TestCase

from planning.calculators.basic import budget_utilisation, monthly_equivalent, savings_rate
from planning.calculators.goals import (
    emergency_coverage_months,
    months_to_goal,
    required_monthly,
)
from planning.calculators.growth import fv_lump, fv_sip, scenarios
from planning.calculators.loans import (
    amortisation_schedule,
    apply_repayments,
    emi,
    prepayment_effect,
    simulate_strategy,
)


class CalculatorTests(TestCase):
    def test_savings_rate_standard(self):
        self.assertEqual(savings_rate(Decimal("50000"), Decimal("30000")), Decimal("40.00"))

    def test_savings_rate_negative(self):
        self.assertEqual(savings_rate(Decimal("20000"), Decimal("25000")), Decimal("-25.00"))

    def test_savings_rate_zero_or_negative_income(self):
        self.assertEqual(savings_rate(Decimal("0"), Decimal("5000")), Decimal("0.00"))
        self.assertEqual(savings_rate(Decimal("-100"), Decimal("50")), Decimal("0.00"))

    def test_savings_rate_rounding_half_up(self):
        self.assertEqual(savings_rate(Decimal("300"), Decimal("100")), Decimal("66.67"))
        self.assertEqual(savings_rate(Decimal("800"), Decimal("3")), Decimal("99.63"))

    def test_budget_utilisation_standard(self):
        self.assertEqual(budget_utilisation(Decimal("4000"), Decimal("5000")), Decimal("80.00"))
        self.assertEqual(budget_utilisation(Decimal("6000"), Decimal("5000")), Decimal("120.00"))

    def test_budget_utilisation_zero_limit(self):
        self.assertEqual(budget_utilisation(Decimal("1000"), Decimal("0")), Decimal("0.00"))
        self.assertEqual(budget_utilisation(Decimal("1000"), Decimal("-50")), Decimal("0.00"))

    def test_monthly_equivalent(self):
        self.assertEqual(monthly_equivalent(Decimal("2500"), "monthly"), Decimal("2500.00"))
        self.assertEqual(monthly_equivalent(Decimal("9000"), "quarterly"), Decimal("3000.00"))
        self.assertEqual(monthly_equivalent(Decimal("12000"), "yearly"), Decimal("1000.00"))
        self.assertEqual(monthly_equivalent(Decimal("1000"), "yearly"), Decimal("83.33"))

    def test_monthly_equivalent_invalid_frequency(self):
        with self.assertRaises(ValueError):
            monthly_equivalent(Decimal("1000"), "weekly")


class LoanCalculatorTests(TestCase):
    def test_emi_standard_and_zero_rate(self):
        calc_emi = emi(1_000_000, 9, 60)
        self.assertLessEqual(abs(calc_emi - Decimal("20758")), Decimal("1.00"))
        self.assertEqual(emi(120_000, 0, 12), Decimal("10000.00"))

    def test_schedule_invariants(self):
        loan_amount = Decimal("500000.00")
        calc_emi = emi(loan_amount, 10, 36)
        sched = amortisation_schedule(loan_amount, 10, calc_emi)
        rows = sched["rows"]
        self.assertTrue(sched["summary"]["paid_off"])
        self.assertEqual(rows[-1]["balance"], Decimal("0.00"))
        total_principal = sum((r["principal"] for r in rows), Decimal("0.00"))
        total_interest = sum((r["interest"] for r in rows), Decimal("0.00"))
        total_payments = sum((r["payment"] for r in rows), Decimal("0.00"))
        self.assertLessEqual(abs(total_principal - loan_amount), Decimal("0.05"))
        self.assertEqual(total_interest + total_principal, total_payments)

    def test_prepayment_extra_monthly_and_lump_sum(self):
        loan_emi = emi(600_000, 10, 60)
        extra_eff = prepayment_effect(600_000, 10, loan_emi, extra_monthly=3000)
        self.assertGreater(extra_eff["months_saved"], 0)
        self.assertGreater(extra_eff["interest_saved"], Decimal("0.00"))

        lump_eff = prepayment_effect(600_000, 10, loan_emi, lump_sum=100_000, lump_month=6)
        self.assertGreater(lump_eff["months_saved"], 0)
        self.assertGreater(lump_eff["interest_saved"], Decimal("0.00"))

    def test_non_payoff_case_stops_cleanly(self):
        # 100,000 at 12% has 1,000/month interest; EMI 900 cannot pay it off
        sched = amortisation_schedule(100_000, 12, 900)
        self.assertFalse(sched["summary"]["paid_off"])
        self.assertEqual(sched["summary"]["months"], 0)

    def test_simulate_strategy_avalanche_vs_snowball_and_single_loan(self):
        loans = [
            (1, "Small Low Rate", Decimal("40000"), Decimal("8"), Decimal("2000")),
            (2, "Med High Rate", Decimal("120000"), Decimal("18"), Decimal("4000")),
            (3, "Large Mid Rate", Decimal("250000"), Decimal("11"), Decimal("6500")),
        ]
        budget = Decimal("16000")
        snow = simulate_strategy(loans, budget, "snowball")
        aval = simulate_strategy(loans, budget, "avalanche")
        self.assertTrue(snow["paid_off"])
        self.assertTrue(aval["paid_off"])
        self.assertLessEqual(aval["total_interest"], snow["total_interest"])

        # Single loan under either strategy equals amortisation_schedule
        single_emi = emi(200_000, 10, 24)
        single = [(1, "Only Loan", Decimal("200000"), Decimal("10"), single_emi)]
        base = amortisation_schedule(200_000, 10, single_emi)["summary"]
        sim_s = simulate_strategy(single, single_emi, "snowball")
        sim_a = simulate_strategy(single, single_emi, "avalanche")
        self.assertEqual(sim_s["months"], base["months"])
        self.assertEqual(sim_s["total_interest"], base["total_interest"])
        self.assertEqual(sim_a["months"], base["months"])
        self.assertEqual(sim_a["total_interest"], base["total_interest"])

        # Budget below minimums raises ValueError
        with self.assertRaises(ValueError):
            simulate_strategy(loans, Decimal("10000"), "avalanche")

    def test_apply_repayments_12_equal_emis(self):
        loan_emi = emi(120_000, 12, 12)
        repayments = [(date(2026, m, 5), loan_emi) for m in range(1, 13)]
        res = apply_repayments(120_000, 12, repayments)
        self.assertLessEqual(res["outstanding"], Decimal("1.00"))
        self.assertGreater(res["interest_paid"], Decimal("0.00"))
        self.assertGreater(res["principal_paid"], Decimal("119999.00"))


class GrowthAndGoalCalculatorTests(TestCase):
    def test_fv_lump_and_fv_sip(self):
        self.assertEqual(fv_lump(100_000, 12, 12), Decimal("112682.50"))
        sip_val = fv_sip(10_000, 12, 120)
        self.assertLessEqual(abs(sip_val - Decimal("2300387")), Decimal("1.00"))

    def test_scenarios_clamp_at_zero(self):
        res = scenarios(5000, 1, 12)
        self.assertEqual(res["conservative"]["rate_pct"], Decimal("0.00"))
        self.assertEqual(res["conservative"]["value"], Decimal("60000.00"))
        self.assertGreater(res["optimistic"]["value"], res["moderate"]["value"])

    def test_required_monthly_and_round_trip(self):
        self.assertEqual(required_monthly(120_000, 0, 12, 0), Decimal("10000.00"))
        self.assertEqual(required_monthly(50_000, 60_000, 12, 8), Decimal("0.00"))
        self.assertIsNone(required_monthly(100_000, 0, 0, 10))

        target = Decimal("500000")
        pmt = required_monthly(target, 0, 60, 10)
        self.assertIsNotNone(pmt)
        round_trip = fv_sip(pmt, 10, 60)
        self.assertLessEqual(abs(round_trip - target), Decimal("1.00"))

    def test_months_to_goal_edge_cases(self):
        self.assertEqual(months_to_goal(50_000, 50_000, 0), 0)
        self.assertIsNone(months_to_goal(100_000, 20_000, 0, 8))
        self.assertEqual(months_to_goal(120_000, 0, 10_000, 0), 12)

    def test_emergency_coverage_months_edge_cases(self):
        self.assertEqual(emergency_coverage_months(150_000, 25_000), Decimal("6.00"))
        self.assertEqual(emergency_coverage_months(150_000, 0), Decimal("0.00"))
        self.assertEqual(emergency_coverage_months(0, 25_000), Decimal("0.00"))
