from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from pricing.services import PrintJob, estimate, estimate_job


def rates(**kw):
    base = dict(
        bw_single_side=Decimal("2.00"), colour_single_side=Decimal("10.00"), bw_double_side=None,
        colour_double_side=None, a3_multiplier=Decimal("2.00"), letter_multiplier=Decimal("1.00"),
        stapling_charge=Decimal("2.00"), spiral_binding_charge=Decimal("30.00"), service_charge=Decimal("0"),
    )
    base.update({k: Decimal(str(v)) if v is not None else None for k, v in kw.items()})
    return SimpleNamespace(**base)


class PricingTests(SimpleTestCase):
    def test_black_and_white_single_sided(self):
        e = estimate_job(rates(), PrintJob("a", [(1, 10, False)]))
        self.assertEqual(e.printing, Decimal("20.00"))
        self.assertEqual(e.sheets, 10)

    def test_mixed_colour_pages_are_not_double_counted(self):
        # Page 1 colour, pages 2-45 B&W => 1*10 + 44*2 = 98
        e = estimate_job(rates(), PrintJob("report", [(1, 1, True), (2, 45, False)]))
        self.assertEqual((e.colour_pages, e.bw_pages), (1, 44))
        self.assertEqual(e.printing, Decimal("98.00"))

    def test_double_sided_uses_duplex_rate_per_side_and_halves_sheets(self):
        e = estimate_job(rates(bw_double_side="1.50"), PrintJob("a", [(1, 5, False)], double_sided=True))
        self.assertEqual(e.printing, Decimal("7.50"))
        self.assertEqual(e.sheets, 3)  # ceil(5/2)

    def test_double_sided_without_duplex_rate_falls_back_to_single_rate(self):
        e = estimate_job(rates(), PrintJob("a", [(1, 4, False)], double_sided=True))
        self.assertEqual(e.printing, Decimal("8.00"))
        self.assertEqual(e.sheets, 2)

    def test_copies_multiply_printing_binding_and_sheets(self):
        e = estimate_job(rates(), PrintJob("a", [(1, 3, False)], copies=4, binding="spiral", double_sided=True))
        self.assertEqual(e.printing, Decimal("24.00"))
        self.assertEqual(e.binding_cost, Decimal("120.00"))
        self.assertEqual(e.sheets, 8)

    def test_a3_multiplier(self):
        e = estimate_job(rates(), PrintJob("a", [(1, 2, True)], paper_size="A3"))
        self.assertEqual(e.colour_rate, Decimal("20.00"))
        self.assertEqual(e.printing, Decimal("40.00"))

    def test_service_charge_once_per_order(self):
        est = estimate(rates(service_charge="5"), [PrintJob("a", [(1, 1, False)]), PrintJob("b", [(1, 1, False)])])
        self.assertEqual(est.total, Decimal("9.00"))

    def test_rounding_to_paise(self):
        e = estimate_job(rates(bw_single_side="0.333"), PrintJob("a", [(1, 3, False)]))
        self.assertEqual(e.printing, Decimal("0.99"))

    def test_zero_copies_rejected(self):
        with self.assertRaises(ValueError):
            estimate_job(rates(), PrintJob("a", [(1, 1, False)], copies=0))
