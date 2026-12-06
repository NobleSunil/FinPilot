from decimal import Decimal

from django.test import SimpleTestCase

from accounts.templatetags.currency_tags import format_inr


class InrFilterTests(SimpleTestCase):
    def test_indian_grouping(self):
        self.assertEqual(format_inr(Decimal("1234567.5")), "₹12,34,567.50")
        self.assertEqual(format_inr(123456), "₹1,23,456.00")
        self.assertEqual(format_inr(12345), "₹12,345.00")
        self.assertEqual(format_inr(1000), "₹1,000.00")
        self.assertEqual(format_inr(999), "₹999.00")
        self.assertEqual(format_inr(0), "₹0.00")

    def test_negative_and_rounding(self):
        self.assertEqual(format_inr(Decimal("-1234567.5")), "-₹12,34,567.50")
        self.assertEqual(format_inr(Decimal("10.005")), "₹10.01")

    def test_empty_values(self):
        self.assertEqual(format_inr(None), "")
        self.assertEqual(format_inr(""), "")
