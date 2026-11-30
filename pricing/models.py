from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

MONEY = dict(max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])


class ShopPricing(models.Model):
    """Per-shop rates. Page prices are per printed side on A4 paper."""

    shop = models.OneToOneField("shops.Shop", on_delete=models.CASCADE, related_name="pricing")
    bw_single_side = models.DecimalField("B&W, single-sided (per page)", default=Decimal("2.00"), **MONEY)
    colour_single_side = models.DecimalField("Colour, single-sided (per page)", default=Decimal("10.00"), **MONEY)
    bw_double_side = models.DecimalField(
        "B&W, double-sided (per side)", null=True, blank=True, **MONEY,
        help_text="Leave blank to charge the single-sided rate for each side.",
    )
    colour_double_side = models.DecimalField(
        "Colour, double-sided (per side)", null=True, blank=True, **MONEY,
        help_text="Leave blank to charge the single-sided rate for each side.",
    )
    a3_multiplier = models.DecimalField(
        "A3 price multiplier", max_digits=4, decimal_places=2, default=Decimal("2.00"),
        validators=[MinValueValidator(Decimal("0.1"))],
    )
    letter_multiplier = models.DecimalField(
        "Letter price multiplier", max_digits=4, decimal_places=2, default=Decimal("1.00"),
        validators=[MinValueValidator(Decimal("0.1"))],
    )
    stapling_charge = models.DecimalField("Stapling (per copy)", default=Decimal("2.00"), **MONEY)
    spiral_binding_charge = models.DecimalField("Spiral binding (per copy)", default=Decimal("30.00"), **MONEY)
    service_charge = models.DecimalField("Service charge (per order)", default=Decimal("0.00"), **MONEY)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "shop pricing"

    def __str__(self):
        return f"Pricing for {self.shop}"
