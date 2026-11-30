from django import forms

from accounts.forms import BootstrapMixin

from .models import ShopPricing


class ShopPricingForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = ShopPricing
        exclude = ["shop", "updated_at"]
        widgets = {f: forms.NumberInput(attrs={"step": "0.01", "min": "0"}) for f in [
            "bw_single_side", "colour_single_side", "bw_double_side", "colour_double_side",
            "a3_multiplier", "letter_multiplier", "stapling_charge", "spiral_binding_charge", "service_charge",
        ]}
