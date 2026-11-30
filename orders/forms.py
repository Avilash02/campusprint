from django import forms

from accounts.forms import BootstrapMixin

from .models import Complaint, PrintOrder, PrintSettings


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": ".pdf,.jpg,.jpeg,.png", "class": "form-control"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single = super().clean
        if isinstance(data, (list, tuple)):
            return [single(d, initial) for d in data]
        return [single(data, initial)]


class UploadForm(forms.Form):
    files = MultipleFileField(label="Add documents")


class OrderForm(BootstrapMixin, forms.Form):
    """Everything on the one-page order form except the files themselves.

    Settings apply to every file in the order. Page range and colour pages are
    per file and read separately (fields named range_<id> / colour_<id>).
    """

    copies = forms.IntegerField(min_value=1, max_value=100, initial=1,
                                widget=forms.NumberInput(attrs={"inputmode": "numeric"}))
    colour_mode = forms.ChoiceField(label="Colour", choices=PrintSettings.ColourMode.choices,
                                    initial="bw", widget=forms.RadioSelect)
    double_sided = forms.TypedChoiceField(
        label="Sides", choices=[("False", "Single-sided"), ("True", "Double-sided")],
        coerce=lambda v: v == "True", initial="False", widget=forms.RadioSelect,
    )
    paper_size = forms.ChoiceField(choices=PrintSettings.PaperSize.choices, initial="A4")
    binding = forms.ChoiceField(choices=PrintSettings.Binding.choices, initial="none")
    shop = forms.ModelChoiceField(queryset=None, widget=forms.RadioSelect, empty_label=None,
                                  error_messages={"required": "Choose a print shop."})
    instructions = forms.CharField(
        label="Note for the shop", required=False, max_length=1000,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "e.g. Please collate the copies"}),
    )

    def __init__(self, *args, shops, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["shop"].queryset = shops


class PriceChangeForm(BootstrapMixin, forms.Form):
    amount = forms.DecimalField(min_value=0, max_digits=10, decimal_places=2,
                                widget=forms.NumberInput(attrs={"step": "0.01"}))
    note = forms.CharField(label="Reason", max_length=300,
                           widget=forms.TextInput(attrs={"placeholder": "e.g. 3 extra pages added"}))


class RejectForm(BootstrapMixin, forms.Form):
    reason = forms.CharField(max_length=300, widget=forms.TextInput(attrs={"placeholder": "e.g. File is blank / out of A3 paper"}))


class ComplaintForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ["order", "subject", "message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, student, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["order"].queryset = PrintOrder.objects.filter(student=student).exclude(status="draft")
        self.fields["order"].required = False
        self.fields["order"].empty_label = "— Not about a specific order —"


class ComplaintResponseForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ["status", "admin_response"]
        widgets = {"admin_response": forms.Textarea(attrs={"rows": 4})}
        labels = {"admin_response": "Response to student"}
