from django import forms

from accounts.forms import BootstrapMixin

from .models import Shop

TIME = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")


class ShopAdminForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Shop
        fields = [
            "name", "location", "description", "contact_phone", "contact_email",
            "opening_days", "opening_time", "closing_time", "is_active",
        ]
        widgets = {"opening_time": TIME, "closing_time": TIME, "description": forms.Textarea(attrs={"rows": 3})}


class ShopSettingsForm(BootstrapMixin, forms.ModelForm):
    """What a shopkeeper may edit about their own shop."""

    class Meta:
        model = Shop
        fields = [
            "description", "contact_phone", "contact_email", "opening_days", "opening_time", "closing_time",
        ]
        widgets = {"opening_time": TIME, "closing_time": TIME, "description": forms.Textarea(attrs={"rows": 3})}


class AvailabilityForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Shop
        fields = ["is_accepting_orders", "availability_note"]
        labels = {"is_accepting_orders": "Accepting new orders", "availability_note": "Note for students (optional)"}
