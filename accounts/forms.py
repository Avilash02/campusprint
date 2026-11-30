import re

from django import forms
from django.conf import settings
from django.contrib.auth import authenticate, password_validation
from django.db import transaction

from .models import ShopkeeperProfile, StudentProfile, User


class BootstrapMixin:
    """Adds Bootstrap classes to every widget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, (forms.CheckboxInput,)):
                w.attrs.setdefault("class", "form-check-input")
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                w.attrs.setdefault("class", "form-select")
            elif isinstance(w, forms.RadioSelect):
                pass
            else:
                w.attrs.setdefault("class", "form-control")


def normalise_usn(value):
    return re.sub(r"[\s-]", "", value or "").upper()


class LoginForm(BootstrapMixin, forms.Form):
    """Students can log in with their USN or email; staff use email."""

    email = forms.CharField(label="Email or USN", max_length=254,
                            widget=forms.TextInput(attrs={"autocomplete": "username", "autofocus": True}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user = None
        super().__init__(*args, **kwargs)

    def clean(self):
        data = super().clean()
        login, password = (data.get("email") or "").strip(), data.get("password")
        if login and password:
            email = login.lower()
            if "@" not in login:  # a USN: find the student's email
                profile = StudentProfile.objects.filter(usn=normalise_usn(login)).select_related("user").first()
                email = profile.user.email if profile else ""
            self.user = authenticate(self.request, email=email, password=password) if email else None
            if self.user is None:
                raise forms.ValidationError("Incorrect email/USN or password.")
            if not self.user.is_active:
                raise forms.ValidationError("This account has been deactivated. Contact the administrator.")
        return data


class _BaseAccountForm(BootstrapMixin, forms.Form):
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20, required=False)
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        data = super().clean()
        if data.get("password"):
            temp = User(email=data.get("email", ""), first_name=data.get("first_name", ""))
            try:
                password_validation.validate_password(data["password"], temp)
            except forms.ValidationError as e:
                self.add_error("password", e)
        return data

    def _make_user(self, role):
        d = self.cleaned_data
        return User.objects.create_user(
            email=d["email"], password=d["password"], first_name=d["first_name"],
            last_name=d.get("last_name", ""), phone=d.get("phone", ""), role=role,
        )


class StudentRegistrationForm(_BaseAccountForm):
    usn = forms.CharField(label="USN", max_length=20, help_text="Your University Seat Number, e.g. NN25MCA020",
                          widget=forms.TextInput(attrs={"autocapitalize": "characters", "placeholder": "NN25MCA020"}))
    department = forms.CharField(max_length=120, required=False)

    field_order = ["first_name", "last_name", "usn", "email", "department", "phone", "password"]

    def clean_usn(self):
        usn = normalise_usn(self.cleaned_data["usn"])
        if not re.fullmatch(settings.USN_PATTERN, usn):
            raise forms.ValidationError("Enter a valid USN, like NN25MCA020.")
        if StudentProfile.objects.filter(usn=usn).exists():
            raise forms.ValidationError("An account with this USN already exists. Try logging in.")
        return usn

    @transaction.atomic
    def save(self):
        user = self._make_user(User.Role.STUDENT)
        StudentProfile.objects.create(
            user=user, usn=self.cleaned_data["usn"],
            department=self.cleaned_data.get("department", ""),
        )
        return user


class ShopkeeperCreateForm(_BaseAccountForm):
    shop = forms.ModelChoiceField(queryset=None, required=False, empty_label="— Not assigned yet —")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from shops.models import Shop

        self.fields["shop"].queryset = Shop.objects.order_by("name")
        self.fields["password"].help_text = "Share this temporary password with the shopkeeper securely."

    @transaction.atomic
    def save(self):
        user = self._make_user(User.Role.SHOPKEEPER)
        ShopkeeperProfile.objects.create(user=user, shop=self.cleaned_data.get("shop"))
        return user


class AssignShopForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = ShopkeeperProfile
        fields = ["shop"]


class ProfileForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "phone"]
