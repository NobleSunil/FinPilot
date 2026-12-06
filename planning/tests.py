from decimal import Decimal
from unittest import TestCase

from planning.calculators.basic import budget_utilisation, monthly_equivalent, savings_rate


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
