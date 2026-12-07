import random
from datetime import date
from decimal import Decimal
from unittest import TestCase

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase as DjangoTestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import FinancialProfile
from finance.models import Budget, Category, Goal, Investment, Loan, RecurringItem, Transaction
from finance.services import (
    get_annual_report_data,
    get_dashboard_summary,
    get_monthly_report_data,
    seed_default_categories,
)
from planning.calculators.allocation import (
    AllocationConfig,
    AllocationInput,
    GoalInput,
    LoanInput,
    allocate,
)
from planning.calculators.basic import budget_utilisation, monthly_equivalent, savings_rate
from planning.calculators.forecast import (
    inflate,
    project_net_worth,
    required_retirement_corpus,
    retirement,
    scenario_projections,
)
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
from planning.insights import generate_insights
from planning.models import AllocationPlan
from planning.services import (
    actual_vs_plan,
    allocation_inputs,
    build_snapshot,
    forecast_defaults,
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


def _make_user(username: str, email: str):
    user_model = get_user_model()
    user = user_model.objects.create_user(username=username, email=email, password="Password123!")
    FinancialProfile.objects.create(user=user, onboarding_completed=True)
    seed_default_categories(user)
    return user


class Phase2AIntegrationAndIsolationTests(DjangoTestCase):
    def setUp(self):
        self.user_a = _make_user("plan_a", "plana@example.com")
        self.user_b = _make_user("plan_b", "planb@example.com")
        self.loan_a = Loan.objects.create(
            user=self.user_a,
            name="A Car Loan",
            original_amount=Decimal("200000.00"),
            annual_rate=Decimal("10.00"),
            tenure_months=24,
        )
        self.goal_a = Goal.objects.create(
            user=self.user_a,
            name="A Emergency",
            goal_type=Goal.GoalType.EMERGENCY,
            target_amount=Decimal("100000.00"),
        )
        self.inv_a = Investment.objects.create(
            user=self.user_a,
            name="A Nifty",
            category=Investment.CategoryChoice.INDEX,
        )

    def test_transfer_validation_rules_and_db_constraint(self):
        cat_a = Category.objects.get(
            user=self.user_a, name="Food & Groceries", kind=Category.Kind.EXPENSE
        )
        # Transfer without target fails clean() and DB constraint
        tx_no_target = Transaction(
            user=self.user_a,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("1000.00"),
        )
        with self.assertRaises(ValidationError):
            tx_no_target.full_clean()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                tx_no_target.save()

        # Transfer with category fails
        tx_with_cat = Transaction(
            user=self.user_a,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("1000.00"),
            category=cat_a,
            loan=self.loan_a,
        )
        with self.assertRaises(ValidationError):
            tx_with_cat.full_clean()

        # Transfer with two targets fails
        tx_two_targets = Transaction(
            user=self.user_a,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("1000.00"),
            loan=self.loan_a,
            goal=self.goal_a,
        )
        with self.assertRaises(ValidationError):
            tx_two_targets.full_clean()

        # Income with a loan target fails
        income_cat = Category.objects.get(
            user=self.user_a, name="Salary", kind=Category.Kind.INCOME
        )
        tx_income_target = Transaction(
            user=self.user_a,
            kind=Transaction.Kind.INCOME,
            amount=Decimal("1000.00"),
            category=income_cat,
            loan=self.loan_a,
        )
        with self.assertRaises(ValidationError):
            tx_income_target.full_clean()

        # Cross-user transfer target fails clean()
        tx_cross = Transaction(
            user=self.user_b,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("1000.00"),
            loan=self.loan_a,
        )
        with self.assertRaises(ValidationError):
            tx_cross.full_clean()

    def test_user_b_isolation_on_debt_goal_investment_urls(self):
        self.client.force_login(self.user_b)

        get_404_urls = [
            reverse("debt_detail", args=[self.loan_a.pk]),
            reverse("loan_edit", args=[self.loan_a.pk]),
            reverse("loan_simulate", args=[self.loan_a.pk]),
            reverse("goal_detail", args=[self.goal_a.pk]),
            reverse("goal_edit", args=[self.goal_a.pk]),
            reverse("investment_detail", args=[self.inv_a.pk]),
            reverse("investment_edit", args=[self.inv_a.pk]),
        ]
        for url in get_404_urls:
            self.assertEqual(self.client.get(url).status_code, 404, f"Expected 404 on GET {url}")

        post_404_urls = [
            reverse("loan_edit", args=[self.loan_a.pk]),
            reverse("loan_delete", args=[self.loan_a.pk]),
            reverse("loan_repay", args=[self.loan_a.pk]),
            reverse("goal_edit", args=[self.goal_a.pk]),
            reverse("goal_delete", args=[self.goal_a.pk]),
            reverse("goal_contribute", args=[self.goal_a.pk]),
            reverse("goal_use_suggested", args=[self.goal_a.pk]),
            reverse("investment_edit", args=[self.inv_a.pk]),
            reverse("investment_delete", args=[self.inv_a.pk]),
            reverse("investment_contribute", args=[self.inv_a.pk]),
        ]
        for url in post_404_urls:
            self.assertEqual(self.client.post(url).status_code, 404, f"Expected 404 on POST {url}")

    def test_deletion_blocked_when_transfers_exist(self):
        today = timezone.localdate()
        Transaction.objects.create(
            user=self.user_a,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("5000.00"),
            date=today,
            loan=self.loan_a,
        )
        Transaction.objects.create(
            user=self.user_a,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("5000.00"),
            date=today,
            goal=self.goal_a,
        )
        Transaction.objects.create(
            user=self.user_a,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("5000.00"),
            date=today,
            investment=self.inv_a,
        )

        self.client.force_login(self.user_a)
        loan_resp = self.client.post(reverse("loan_delete", args=[self.loan_a.pk]), follow=True)
        self.assertContains(loan_resp, "Cannot delete this loan")
        self.assertTrue(Loan.objects.filter(pk=self.loan_a.pk).exists())

        goal_resp = self.client.post(reverse("goal_delete", args=[self.goal_a.pk]), follow=True)
        self.assertContains(goal_resp, "Cannot delete this goal")
        self.assertTrue(Goal.objects.filter(pk=self.goal_a.pk).exists())

        inv_resp = self.client.post(
            reverse("investment_delete", args=[self.inv_a.pk]), follow=True
        )
        self.assertContains(inv_resp, "Cannot delete this investment")
        self.assertTrue(Investment.objects.filter(pk=self.inv_a.pk).exists())

    def test_demo_user_gets_200_on_all_phase_2a_pages(self):
        call_command("seed_demo")
        demo_user = get_user_model().objects.get(username="demo")
        self.client.force_login(demo_user)

        loan = Loan.objects.filter(user=demo_user).first()
        goal = Goal.objects.filter(user=demo_user).first()
        inv = Investment.objects.filter(user=demo_user).first()

        urls = [
            reverse("dashboard"),
            reverse("debt_list"),
            reverse("loan_create"),
            reverse("debt_compare"),
            reverse("debt_detail", args=[loan.pk]),
            reverse("loan_edit", args=[loan.pk]),
            f"{reverse('loan_simulate', args=[loan.pk])}?extra_monthly=2000",
            reverse("goal_list"),
            reverse("goal_create"),
            reverse("goal_detail", args=[goal.pk]),
            reverse("goal_edit", args=[goal.pk]),
            f"{reverse('goal_what_if')}?monthly_amount=5000&target_amount=60000",
            reverse("investment_list"),
            reverse("investment_create"),
            reverse("investment_detail", args=[inv.pk]),
            reverse("investment_edit", args=[inv.pk]),
            f"{reverse('investment_project')}?monthly_amount=5000&years=5&expected_return_pct=11",
        ]
        for url in urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Expected 200 for {url}")


class Phase2BCalculatorTests(TestCase):
    def test_inflate(self):
        self.assertEqual(inflate(100_000, 6, 10), Decimal("179084.77"))

    def test_project_net_worth_zero_return_and_scenarios(self):
        rows = project_net_worth(
            start_net_worth=100_000,
            monthly_income=50_000,
            monthly_expense=30_000,
            years=2,
            salary_growth_pct=0,
            expense_growth_pct=0,
            annual_return_pct=0,
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[-1]["net_worth"], Decimal("580000.00"))

        scen = scenario_projections(100_000, 50_000, 30_000, 5, 5, 5, 1)
        self.assertEqual(scen["conservative"]["rate_pct"], Decimal("0.00"))
        self.assertLessEqual(
            scen["conservative"]["rows"][-1]["net_worth"],
            scen["moderate"]["rows"][-1]["net_worth"],
        )
        self.assertLessEqual(
            scen["moderate"]["rows"][-1]["net_worth"],
            scen["optimistic"]["rows"][-1]["net_worth"],
        )

    def test_retirement_formulas_and_round_trip(self):
        # i == post_return == 6, expense_now 50000/mo, years_to_retire 0, R 25 -> 15,000,000.00
        self.assertEqual(
            required_retirement_corpus(50_000, 25, 6, 6),
            Decimal("15000000.00"),
        )
        # Zero inflation and zero return -> expense * 12 * R
        self.assertEqual(
            required_retirement_corpus(40_000, 20, 0, 0),
            Decimal("9600000.00"),
        )
        # retirement_age <= current_age raises ValueError
        with self.assertRaises(ValueError):
            retirement(50_000, 40, 40, 25, 6, 10, 7, 100_000, 10_000)

        # Round trip: fv_lump(existing) + fv_sip(contribution + extra) within Rs 1
        ret = retirement(
            current_monthly_expense=40_000,
            current_age=35,
            retirement_age=45,
            retirement_years=20,
            inflation_pct=6,
            pre_return_pct=10,
            post_return_pct=7,
            existing_savings=500_000,
            monthly_contribution=15_000,
        )
        months = ret["years_to_retire"] * 12
        recomputed = fv_lump(500_000, 10, months) + fv_sip(
            Decimal("15000") + ret["extra_monthly_needed"], 10, months
        )
        self.assertLessEqual(abs(recomputed - ret["corpus_required"]), Decimal("1.00"))

    def test_allocation_scenario_1_high_interest_debt_and_emergency(self):
        res = allocate(
            AllocationInput(
                income=Decimal("100000"),
                essentials=Decimal("40000"),
                loans=[
                    LoanInput(
                        1, "Personal Loan", Decimal("10000"), Decimal("15"), Decimal("200000")
                    )
                ],
                emergency_saved=Decimal("0"),
                emergency_target=Decimal("240000"),
                risk_level="moderate",
                config=AllocationConfig(
                    high_interest_threshold_pct=Decimal("12"),
                    wants_pct=Decimal("20"),
                    debt_share_pct=Decimal("60"),
                ),
            )
        )
        by_key = {ln.key: ln.amount for ln in res.lines}
        self.assertFalse(res.is_deficit)
        self.assertEqual(by_key["essentials"], Decimal("40000.00"))
        self.assertEqual(by_key["mandatory_emis"], Decimal("10000.00"))
        self.assertEqual(by_key["wants"], Decimal("20000.00"))
        self.assertEqual(by_key["emergency_min"], Decimal("13333.33"))
        self.assertEqual(by_key["debt_extra"], Decimal("10000.00"))
        self.assertEqual(by_key["emergency_full"], Decimal("6666.67"))
        self.assertEqual(by_key["investments_blocked"], Decimal("0.00"))
        self.assertEqual(res.unallocated, Decimal("0.00"))
        self.assertEqual(
            sum((ln.amount for ln in res.lines), Decimal("0.00")) + res.unallocated,
            Decimal("100000.00"),
        )

    def test_allocation_scenario_2_investing_unlocked(self):
        res = allocate(
            AllocationInput(
                income=Decimal("100000"),
                essentials=Decimal("40000"),
                loans=[],
                emergency_saved=Decimal("300000"),
                emergency_target=Decimal("240000"),
                goals=[GoalInput(1, "Laptop", 1, Decimal("100000"), Decimal("10000"))],
                risk_level="moderate",
            )
        )
        by_key = {ln.key: ln.amount for ln in res.lines}
        self.assertEqual(by_key["wants"], Decimal("20000.00"))
        self.assertEqual(by_key["goal_1"], Decimal("10000.00"))
        self.assertEqual(by_key["invest_fd"], Decimal("4500.00"))
        self.assertEqual(by_key["invest_ppf"], Decimal("6000.00"))
        self.assertEqual(by_key["invest_index"], Decimal("10500.00"))
        self.assertEqual(by_key["invest_mf"], Decimal("6000.00"))
        self.assertEqual(by_key["invest_nps"], Decimal("3000.00"))
        self.assertEqual(res.unallocated, Decimal("0.00"))

    def test_allocation_scenario_3_deficit(self):
        res = allocate(
            AllocationInput(
                income=Decimal("30000"),
                essentials=Decimal("28000"),
                loans=[LoanInput(1, "Car", Decimal("5000"), Decimal("10"), Decimal("100000"))],
            )
        )
        self.assertTrue(res.is_deficit)
        self.assertEqual(res.shortfall, Decimal("3000.00"))
        self.assertEqual([ln.key for ln in res.lines], ["essentials", "mandatory_emis"])
        self.assertEqual(
            sum((ln.amount for ln in res.lines), Decimal("0.00")) + res.unallocated,
            Decimal("30000.00"),
        )

    def test_allocation_randomised_invariants(self):
        rng = random.Random(42)
        for idx in range(20):
            income = Decimal(rng.randint(15_000, 250_000))
            essentials = Decimal(rng.randint(10_000, 90_000))
            has_hi_loan = idx % 2 == 0
            loans = (
                [
                    LoanInput(
                        1,
                        "Loan A",
                        Decimal(rng.randint(2_000, 25_000)),
                        Decimal("15.00" if has_hi_loan else "8.00"),
                        Decimal(rng.randint(50_000, 400_000)),
                    )
                ]
                if idx % 3 != 0
                else []
            )
            emg_saved = Decimal(rng.randint(0, 150_000))
            emg_target = essentials * Decimal("6")
            goals = [
                GoalInput(
                    1,
                    "Goal 1",
                    rng.randint(1, 3),
                    Decimal(rng.randint(10_000, 200_000)),
                    Decimal(rng.randint(1_000, 20_000)),
                )
            ]
            res = allocate(
                AllocationInput(
                    income=income,
                    essentials=essentials,
                    loans=loans,
                    nonessential_recurring=Decimal(rng.randint(0, 15_000)),
                    emergency_saved=emg_saved,
                    emergency_target=emg_target,
                    goals=goals,
                    risk_level=rng.choice(["conservative", "moderate", "aggressive"]),
                )
            )
            self.assertEqual(
                sum((ln.amount for ln in res.lines), Decimal("0.00")) + res.unallocated,
                income,
            )
            for ln in res.lines:
                self.assertGreaterEqual(ln.amount, Decimal("0.00"))

            inv_total = sum(
                (ln.amount for ln in res.lines if ln.key.startswith("invest_")),
                Decimal("0.00"),
            )
            by_key = {ln.key: ln.amount for ln in res.lines}
            emg_final = emg_saved + by_key.get("emergency_min", Decimal("0")) + by_key.get(
                "emergency_full", Decimal("0")
            )
            if emg_final < essentials:
                self.assertEqual(inv_total, Decimal("0.00"))


class InsightRuleTests(TestCase):
    def test_empty_snapshot_does_not_crash(self):
        res = generate_insights({})
        self.assertEqual([i.rule_id for i in res], ["R11"])

    def test_rules_r1_through_r11_fire_and_do_not_fire(self):
        # Firing snapshot (triggers R1, R2(neg), R3, R4, R5, R6, R7, R8, R9, R11=off since tx>0)
        firing = {
            "month_income": Decimal("50000"),
            "month_expense": Decimal("48000"),
            "month_loan_interest": Decimal("4000"),
            "tx_count_month": 5,
            "budgets": [{"name": "Dining", "utilisation": Decimal("120.00")}],
            "prior_3m_avg_expense": Decimal("30000"),
            "top_increasing_category": "Dining",
            "loans": [
                {
                    "name": "Credit Card",
                    "outstanding": Decimal("100000"),
                    "annual_rate": Decimal("18.00"),
                    "emi": Decimal("22000"),
                }
            ],
            "avg_monthly_essential": Decimal("25000"),
            "emergency_coverage_months": Decimal("1.50"),
            "emergency_target_months": 6,
            "has_emergency_goal": True,
            "goals": [{"name": "Car", "feasibility": "Stretch"}],
            "nonessential_recurring_monthly": Decimal("8000"),
            "top_nonessential_recurring": ["Streaming", "Gym"],
            "investment_count": 1,
        }
        fired_ids = {i.rule_id for i in generate_insights(firing)}
        for expected in ("R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9"):
            self.assertIn(expected, fired_ids)
        self.assertNotIn("R10", fired_ids)
        self.assertNotIn("R11", fired_ids)

        # R10 fires when healthy + surplus + no hi-debt + 0 investments
        r10_snap = {
            "month_income": Decimal("80000"),
            "month_expense": Decimal("40000"),
            "month_loan_interest": Decimal("0"),
            "tx_count_month": 4,
            "budgets": [{"name": "Food", "utilisation": Decimal("60.00")}],
            "prior_3m_avg_expense": Decimal("40000"),
            "loans": [],
            "avg_monthly_essential": Decimal("25000"),
            "emergency_coverage_months": Decimal("6.50"),
            "emergency_target_months": 6,
            "has_emergency_goal": True,
            "goals": [{"name": "Bike", "feasibility": "On track"}],
            "nonessential_recurring_monthly": Decimal("2000"),
            "investment_count": 0,
        }
        r10_insights = generate_insights(r10_snap)
        r10_ids = {i.rule_id for i in r10_insights}
        self.assertIn("R10", r10_ids)
        self.assertIn("R2", r10_ids)
        self.assertIn("R7", r10_ids)
        for bad in ("R1", "R3", "R4", "R5", "R6", "R8", "R9", "R11"):
            self.assertNotIn(bad, r10_ids)


class Phase2BServiceTests(DjangoTestCase):
    def setUp(self):
        self.user = _make_user("p2b_svc", "p2bsvc@example.com")
        self.user.profile.opening_balance = Decimal("50000.00")
        self.user.profile.current_age = 28
        self.user.profile.retirement_age = 58
        self.user.profile.save()

        self.salary_cat = Category.objects.get(
            user=self.user, name="Salary", kind=Category.Kind.INCOME
        )
        self.rent_cat = Category.objects.get(
            user=self.user, name="Rent & Housing", kind=Category.Kind.EXPENSE
        )
        self.subs_cat = Category.objects.get(
            user=self.user, name="Subscriptions", kind=Category.Kind.EXPENSE
        )

        RecurringItem.objects.create(
            user=self.user,
            name="Salary",
            kind=RecurringItem.Kind.INCOME,
            amount=Decimal("100000.00"),
            category=self.salary_cat,
            frequency=RecurringItem.Frequency.MONTHLY,
        )
        RecurringItem.objects.create(
            user=self.user,
            name="OTT Bundle",
            kind=RecurringItem.Kind.EXPENSE,
            amount=Decimal("3000.00"),
            category=self.subs_cat,
            frequency=RecurringItem.Frequency.MONTHLY,
        )

        today = timezone.localdate()
        Transaction.objects.create(
            user=self.user,
            kind=Transaction.Kind.INCOME,
            amount=Decimal("100000.00"),
            date=today,
            category=self.salary_cat,
        )
        Transaction.objects.create(
            user=self.user,
            kind=Transaction.Kind.EXPENSE,
            amount=Decimal("35000.00"),
            date=today,
            category=self.rent_cat,
        )

        self.loan = Loan.objects.create(
            user=self.user,
            name="Credit Loan",
            original_amount=Decimal("150000.00"),
            annual_rate=Decimal("15.00"),
            tenure_months=24,
            emi_amount=Decimal("8000.00"),
        )
        self.emg = Goal.objects.create(
            user=self.user,
            name="Emergency Fund",
            goal_type=Goal.GoalType.EMERGENCY,
            target_amount=Decimal("210000.00"),
            initial_saved=Decimal("40000.00"),
        )
        self.inv = Investment.objects.create(
            user=self.user,
            name="Index",
            category=Investment.CategoryChoice.INDEX,
            initial_invested=Decimal("50000.00"),
            current_value=Decimal("60000.00"),
        )

        Transaction.objects.create(
            user=self.user,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("8000.00"),
            date=today,
            loan=self.loan,
        )
        Transaction.objects.create(
            user=self.user,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("10000.00"),
            date=today,
            goal=self.emg,
        )
        Transaction.objects.create(
            user=self.user,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("5000.00"),
            date=today,
            investment=self.inv,
        )

    def test_allocation_inputs_and_actual_vs_plan(self):
        alloc_in = allocation_inputs(self.user)
        self.assertEqual(alloc_in.income, Decimal("100000.00"))
        self.assertEqual(alloc_in.essentials, Decimal("35000.00"))
        self.assertEqual(alloc_in.nonessential_recurring, Decimal("3000.00"))
        self.assertEqual(alloc_in.emergency_saved, Decimal("50000.00"))
        self.assertEqual(len(alloc_in.loans), 1)

        month_first = timezone.localdate().replace(day=1)
        AllocationPlan.objects.create(
            user=self.user,
            month=month_first,
            income=Decimal("100000.00"),
            is_deficit=False,
            lines=[
                {"key": "mandatory_emis", "label": "EMIs", "amount": "8000.00", "reason": "EMI"},
                {"key": "emergency_full", "label": "Emg", "amount": "15000.00", "reason": "Emg"},
                {"key": "invest_index", "label": "Idx", "amount": "5000.00", "reason": "Idx"},
            ],
        )
        avp = actual_vs_plan(self.user, month_first)
        self.assertEqual(avp["source"], "saved")
        by_lbl = {r["label"]: r for r in avp["rows"]}
        self.assertEqual(by_lbl["Debt Repayments"]["actual"], Decimal("8000.00"))
        self.assertEqual(by_lbl["Emergency Fund"]["actual"], Decimal("10000.00"))
        self.assertEqual(by_lbl["Investments"]["actual"], Decimal("5000.00"))

    def test_build_snapshot_and_forecast_defaults(self):
        snap = build_snapshot(self.user)
        self.assertEqual(snap["month_income"], Decimal("100000.00"))
        self.assertEqual(snap["month_expense"], Decimal("35000.00"))
        self.assertEqual(snap["investment_count"], 1)
        insights = generate_insights(snap)
        self.assertTrue(any(i.rule_id == "R5" for i in insights))

        defaults = forecast_defaults(self.user)
        self.assertEqual(defaults["monthly_income"], Decimal("100000.00"))
        self.assertEqual(defaults["monthly_expense"], Decimal("35000.00"))
        self.assertEqual(defaults["existing_investment_value"], Decimal("60000.00"))
        self.assertEqual(defaults["avg_investment_contribution"], Decimal("5000.00"))
        self.assertEqual(defaults["current_age"], 28)
        self.assertEqual(defaults["retirement_age"], 58)


class Phase2BIntegrationTests(DjangoTestCase):
    def setUp(self):
        self.User = get_user_model()
        self.user = self.User.objects.create_user(
            username="p2b_user", email="p2b@example.com", password="Password123!"
        )
        self.other = self.User.objects.create_user(
            username="p2b_other", email="p2b_other@example.com", password="Password123!"
        )
        FinancialProfile.objects.create(
            user=self.user,
            onboarding_completed=True,
            opening_balance=Decimal("40000.00"),
            risk_level="moderate",
            current_age=26,
            retirement_age=58,
        )
        FinancialProfile.objects.create(user=self.other, onboarding_completed=True)
        seed_default_categories(self.user)
        seed_default_categories(self.other)
        sal = Category.objects.get(user=self.user, name="Salary", kind="income")
        rent = Category.objects.get(user=self.user, name="Rent & Housing", kind="expense")
        today = timezone.localdate()
        RecurringItem.objects.create(
            user=self.user,
            name="Monthly Salary",
            kind=RecurringItem.Kind.INCOME,
            amount=Decimal("100000.00"),
            frequency=RecurringItem.Frequency.MONTHLY,
            category=sal,
            is_active=True,
        )
        Transaction.objects.create(
            user=self.user,
            kind=Transaction.Kind.EXPENSE,
            category=rent,
            amount=Decimal("30000.00"),
            date=today,
        )
        Loan.objects.create(
            user=self.user,
            name="Personal Loan",
            original_amount=Decimal("200000.00"),
            annual_rate=Decimal("14.50"),
            tenure_months=24,
            emi_amount=Decimal("9650.00"),
        )
        Goal.objects.create(
            user=self.user,
            name="Emergency Fund",
            goal_type=Goal.GoalType.EMERGENCY,
            target_amount=Decimal("180000.00"),
            initial_saved=Decimal("40000.00"),
            priority=1,
        )
        Investment.objects.create(
            user=self.user,
            name="Nifty Index",
            category=Investment.CategoryChoice.INDEX,
            initial_invested=Decimal("50000.00"),
            current_value=Decimal("50000.00"),
        )

    def test_allocation_upsert_and_user_isolation(self):
        self.client.login(username="p2b_user", password="Password123!")
        resp = self.client.get(reverse("allocation"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Illustrative, based on editable assumptions.")

        save_1 = self.client.post(reverse("allocation_save"))
        self.assertRedirects(save_1, reverse("allocation"))
        save_2 = self.client.post(reverse("allocation_save"))
        self.assertRedirects(save_2, reverse("allocation"))
        self.assertEqual(AllocationPlan.objects.filter(user=self.user).count(), 1)

        month_first = timezone.localdate().replace(day=1)
        AllocationPlan.objects.create(
            user=self.other,
            month=month_first,
            income=Decimal("55555.00"),
            is_deficit=False,
            lines=[{"key": "essentials", "label": "Other Secret", "amount": "55555.00"}],
        )
        self.client.login(username="p2b_other", password="Password123!")
        other_resp = self.client.get(reverse("allocation"))
        self.assertEqual(other_resp.status_code, 200)
        self.assertNotContains(other_resp, "Personal Loan")

        self.client.login(username="p2b_user", password="Password123!")
        user_resp = self.client.get(reverse("allocation"))
        self.assertNotContains(user_resp, "55,555.00")

    def test_deficit_allocation_omits_goals_and_investments(self):
        deficit_user = self.User.objects.create_user(
            username="deficit_u", email="def@example.com", password="Password123!"
        )
        FinancialProfile.objects.create(user=deficit_user, onboarding_completed=True)
        seed_default_categories(deficit_user)
        sal = Category.objects.get(user=deficit_user, name="Salary", kind="income")
        rent = Category.objects.get(user=deficit_user, name="Rent & Housing", kind="expense")
        today = timezone.localdate()
        RecurringItem.objects.create(
            user=deficit_user,
            name="Part Time",
            kind=RecurringItem.Kind.INCOME,
            amount=Decimal("20000.00"),
            frequency=RecurringItem.Frequency.MONTHLY,
            category=sal,
            is_active=True,
        )
        Transaction.objects.create(
            user=deficit_user,
            kind=Transaction.Kind.EXPENSE,
            category=rent,
            amount=Decimal("28000.00"),
            date=today,
        )
        self.client.login(username="deficit_u", password="Password123!")
        resp = self.client.get(reverse("allocation"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Monthly Deficit Detected")
        self.client.post(reverse("allocation_save"))
        plan = AllocationPlan.objects.get(user=deficit_user)
        self.assertTrue(plan.is_deficit)
        keys = [row["key"] for row in plan.lines]
        self.assertFalse(any(k.startswith(("goal_", "invest_")) for k in keys))

    def test_forecast_and_insights_endpoints(self):
        self.client.login(username="p2b_user", password="Password123!")
        self.assertEqual(self.client.get(reverse("forecast")).status_code, 200)
        self.assertEqual(self.client.get(reverse("insights")).status_code, 200)
        nw = self.client.get(
            reverse("forecast_net_worth"),
            {
                "years": 10,
                "monthly_income": "100000",
                "monthly_expense": "40000",
                "salary_growth_pct": "6",
                "expense_growth_pct": "6",
                "annual_return_pct": "10",
            },
        )
        self.assertEqual(nw.status_code, 200)
        ret_ok = self.client.post(
            reverse("forecast_retirement"),
            {
                "current_age": 26,
                "retirement_age": 58,
                "retirement_years": 25,
                "monthly_expense": "35000",
                "inflation_pct": "6",
                "pre_return_pct": "10",
                "post_return_pct": "7",
                "existing_savings": "50000",
                "monthly_contribution": "15000",
            },
        )
        self.assertEqual(ret_ok.status_code, 200)
        self.assertContains(ret_ok, "Corpus Required")

        ret_bad = self.client.post(
            reverse("forecast_retirement"),
            {
                "current_age": 58,
                "retirement_age": 50,
                "retirement_years": 25,
                "monthly_expense": "35000",
                "inflation_pct": "6",
                "pre_return_pct": "10",
                "post_return_pct": "7",
                "existing_savings": "50000",
                "monthly_contribution": "15000",
            },
        )
        self.assertEqual(ret_bad.status_code, 200)
        self.assertContains(ret_bad, "Retirement age must be greater than current age.")

        inf = self.client.get(
            reverse("forecast_inflate"),
            {"amount": "50000", "inflation_pct": "6", "years": 15},
        )
        self.assertEqual(inf.status_code, 200)

    def test_seed_demo_produces_rich_insights_and_valid_allocation(self):
        call_command("seed_demo")
        demo_user = self.User.objects.get(username="demo")
        snap = build_snapshot(demo_user)
        insights = generate_insights(snap)
        self.assertGreaterEqual(len(insights), 4)
        alloc = allocate(allocation_inputs(demo_user))
        self.assertFalse(alloc.is_deficit)
        self.assertTrue(any(line.key == "debt_extra" for line in alloc.lines))

        self.client.login(username="demo", password="demo12345")
        for name in ("dashboard", "allocation", "forecast", "insights", "reports"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)


class ReportTests(DjangoTestCase):
    def setUp(self):
        self.User = get_user_model()
        self.user_a = self.User.objects.create_user(
            username="rep_a", email="repa@example.com", password="Password123!"
        )
        self.user_b = self.User.objects.create_user(
            username="rep_b", email="repb@example.com", password="Password123!"
        )
        FinancialProfile.objects.create(
            user=self.user_a, onboarding_completed=True, opening_balance=Decimal("25000.00")
        )
        FinancialProfile.objects.create(
            user=self.user_b, onboarding_completed=True, opening_balance=Decimal("99000.00")
        )
        seed_default_categories(self.user_a)
        seed_default_categories(self.user_b)

        today = timezone.localdate()
        self.month_first = today.replace(day=1)
        sal_a = Category.objects.get(user=self.user_a, name="Salary", kind="income")
        rent_a = Category.objects.get(user=self.user_a, name="Rent & Housing", kind="expense")
        food_a = Category.objects.get(user=self.user_a, name="Food & Groceries", kind="expense")

        Transaction.objects.create(
            user=self.user_a, kind=Transaction.Kind.INCOME, category=sal_a,
            amount=Decimal("90000.00"), date=today, description="A Salary",
        )
        Transaction.objects.create(
            user=self.user_a, kind=Transaction.Kind.EXPENSE, category=rent_a,
            amount=Decimal("20000.00"), date=today, description="A Rent",
        )
        Transaction.objects.create(
            user=self.user_a, kind=Transaction.Kind.EXPENSE, category=food_a,
            amount=Decimal("8000.00"), date=today, description="A Food",
        )
        Budget.objects.create(
            user=self.user_a, category=food_a, month=self.month_first,
            limit_amount=Decimal("6000.00"),
        )
        loan_a = Loan.objects.create(
            user=self.user_a, name="A Bike Loan", original_amount=Decimal("100000.00"),
            annual_rate=Decimal("12.00"), tenure_months=12, emi_amount=Decimal("8885.00"),
        )
        goal_a = Goal.objects.create(
            user=self.user_a, name="A Vacation", target_amount=Decimal("50000.00"),
            initial_saved=Decimal("10000.00"),
        )
        Transaction.objects.create(
            user=self.user_a, kind=Transaction.Kind.TRANSFER, amount=Decimal("8885.00"),
            date=today, loan=loan_a, description="A EMI",
        )
        Transaction.objects.create(
            user=self.user_a, kind=Transaction.Kind.TRANSFER, amount=Decimal("5000.00"),
            date=today, goal=goal_a, description="A Goal",
        )
        AllocationPlan.objects.create(
            user=self.user_a,
            month=self.month_first,
            income=Decimal("90000.00"),
            is_deficit=False,
            lines=[
                {"key": "essentials", "label": "Needs", "amount": "20000.00", "reason": "Test"}
            ],
        )

        # Prior month in same year if today.month > 1, else keep distinct amount for user_b
        sal_b = Category.objects.get(user=self.user_b, name="Salary", kind="income")
        Transaction.objects.create(
            user=self.user_b, kind=Transaction.Kind.INCOME, category=sal_b,
            amount=Decimal("777777.00"), date=today, description="Secret B Income",
        )
        Loan.objects.create(
            user=self.user_b, name="Secret B Loan", original_amount=Decimal("500000.00"),
            annual_rate=Decimal("10.00"), tenure_months=24, emi_amount=Decimal("23000.00"),
        )

    def test_monthly_report_matches_dashboard_and_isolated(self):
        today = timezone.localdate()
        dash = get_dashboard_summary(self.user_a, today=today)
        monthly = get_monthly_report_data(self.user_a, self.month_first, today=today)

        self.assertEqual(monthly["income"], dash["income"])
        self.assertEqual(monthly["expense"], dash["expense"])
        self.assertEqual(monthly["interest_paid"], dash["loan_interest_paid"])
        self.assertEqual(monthly["surplus"], dash["surplus"])
        self.assertEqual(monthly["savings_rate"], dash["savings_rate"])
        self.assertEqual(monthly["net_worth_snapshot"]["net_worth"], dash["net_worth"])

        self.client.login(username="rep_a", password="Password123!")
        resp = self.client.get(
            reverse("report_monthly"), {"month": self.month_first.strftime("%Y-%m")}
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Illustrative planning report, not financial advice.")
        self.assertContains(resp, "Net Worth as of Today")
        self.assertContains(resp, "A Bike Loan")
        self.assertContains(resp, "Saved Allocation Plan")
        self.assertNotContains(resp, "Secret B Loan")
        self.assertNotContains(resp, "7,77,777.00")

    def test_annual_totals_equal_sum_of_twelve_months(self):
        today = timezone.localdate()
        other_month = 2 if today.month != 2 else 1
        sal_a = Category.objects.get(user=self.user_a, name="Salary", kind="income")
        Transaction.objects.create(
            user=self.user_a, kind=Transaction.Kind.INCOME, category=sal_a,
            amount=Decimal("50000.00"), date=date(today.year, other_month, 10),
        )
        annual = get_annual_report_data(self.user_a, today.year, today=today)
        self.assertEqual(len(annual["months"]), 12)
        self.assertEqual(annual["total_income"], sum(m["income"] for m in annual["months"]))
        self.assertEqual(annual["total_expense"], sum(m["expense"] for m in annual["months"]))
        self.assertEqual(
            annual["total_interest"], sum(m["interest_paid"] for m in annual["months"])
        )
        self.assertEqual(annual["total_surplus"], sum(m["surplus"] for m in annual["months"]))

        self.client.login(username="rep_a", password="Password123!")
        resp = self.client.get(reverse("report_annual"), {"year": today.year})
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "7,77,777.00")

    def test_empty_month_and_login_required(self):
        for name in ("reports", "report_monthly", "report_annual"):
            self.assertRedirects(
                self.client.get(reverse(name)),
                f"{reverse('login')}?next={reverse(name)}",
            )

        self.client.login(username="rep_a", password="Password123!")
        empty_m = self.client.get(reverse("report_monthly"), {"month": "2019-01"})
        self.assertEqual(empty_m.status_code, 200)
        self.assertContains(empty_m, "No transactions or budgets for this month")
        empty_y = self.client.get(reverse("report_annual"), {"year": 2019})
        self.assertEqual(empty_y.status_code, 200)
        self.assertContains(empty_y, "No ledger activity recorded for this year")


class PerformanceQueryTests(DjangoTestCase):
    def setUp(self):
        self.User = get_user_model()
        self.user = self.User.objects.create_user(
            username="perf_u", email="perf@example.com", password="Password123!"
        )
        FinancialProfile.objects.create(
            user=self.user, onboarding_completed=True, opening_balance=Decimal("50000.00")
        )
        seed_default_categories(self.user)
        today = timezone.localdate()
        sal = Category.objects.get(user=self.user, name="Salary", kind="income")
        food = Category.objects.get(user=self.user, name="Food & Groceries", kind="expense")
        for i in range(20):
            Transaction.objects.create(
                user=self.user,
                kind=Transaction.Kind.EXPENSE if i % 5 else Transaction.Kind.INCOME,
                category=food if i % 5 else sal,
                amount=Decimal("1000.00") if i % 5 else Decimal("50000.00"),
                date=today,
                description=f"Item {i}",
            )
        for i in range(5):
            Loan.objects.create(
                user=self.user,
                name=f"Loan {i}",
                original_amount=Decimal("50000.00"),
                annual_rate=Decimal("11.00"),
                tenure_months=12,
                emi_amount=Decimal("4419.00"),
            )
            Goal.objects.create(
                user=self.user,
                name=f"Goal {i}",
                target_amount=Decimal("40000.00"),
                initial_saved=Decimal("5000.00"),
            )
            Investment.objects.create(
                user=self.user,
                name=f"Inv {i}",
                category=Investment.CategoryChoice.INDEX,
                initial_invested=Decimal("10000.00"),
                current_value=Decimal("12000.00"),
            )
        self.client.login(username="perf_u", password="Password123!")

    def test_page_query_counts_bounded(self):
        cases = [
            ("dashboard", 45),
            ("transaction_list", 12),
            ("debt_list", 10),
            ("goal_list", 20),
            ("investment_list", 10),
            ("allocation", 30),
            ("report_monthly", 30),
        ]
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        for url_name, max_queries in cases:
            with self.subTest(url_name=url_name):
                with CaptureQueriesContext(connection) as ctx:
                    resp = self.client.get(reverse(url_name))
                self.assertEqual(resp.status_code, 200)
                self.assertLessEqual(
                    len(ctx),
                    max_queries,
                    f"{url_name} ran {len(ctx)} queries (limit {max_queries})",
                )
