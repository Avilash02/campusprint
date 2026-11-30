from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q


class PrintOrder(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"  # internal: order being built on the order page
        SUBMITTED = "submitted", "New"
        PRINTING = "printing", "Printing"
        READY = "ready", "Ready"
        COMPLETED = "completed", "Collected"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    class PaymentMethod(models.TextChoices):
        CASH = "cash", "Cash at collection"
        ONLINE = "online", "Online payment"

    QUEUE_STATUSES = [Status.SUBMITTED, Status.PRINTING]
    ACTIVE_STATUSES = QUEUE_STATUSES + [Status.READY]
    CLOSED_STATUSES = [Status.COMPLETED, Status.REJECTED, Status.CANCELLED]

    order_number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="print_orders")
    shop = models.ForeignKey("shops.Shop", on_delete=models.PROTECT, null=True, blank=True, related_name="orders")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    payment_method = models.CharField(max_length=10, choices=PaymentMethod.choices, default=PaymentMethod.CASH)
    instructions = models.TextField("Additional instructions", blank=True, max_length=1000)
    estimated_total = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    estimate_breakdown = models.JSONField(default=dict, blank=True)
    final_total = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    rejection_reason = models.CharField(max_length=300, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-submitted_at", "-created_at"]
        indexes = [
            models.Index(fields=["shop", "status"]),
            models.Index(fields=["student", "status"]),
            models.Index(fields=["status", "updated_at"]),
        ]
        constraints = [
            models.UniqueConstraint(fields=["student"], condition=Q(status="draft"), name="one_draft_per_student"),
        ]

    def __str__(self):
        return self.order_number or f"Draft #{self.pk}"

    @property
    def is_draft(self):
        return self.status == self.Status.DRAFT

    @property
    def is_closed(self):
        return self.status in self.CLOSED_STATUSES

    @property
    def amount_due(self) -> Decimal | None:
        return self.final_total if self.final_total is not None else self.estimated_total

    @property
    def total_pages(self):
        return sum(d.page_count for d in self.documents.all())


class PrintSettings(models.Model):
    class PaperSize(models.TextChoices):
        A4 = "A4", "A4"
        A3 = "A3", "A3"
        LETTER = "LETTER", "Letter"

    class ColourMode(models.TextChoices):
        BW = "bw", "Black & white"
        COLOUR = "colour", "Colour"
        CUSTOM = "custom", "Mixed"

    class Binding(models.TextChoices):
        NONE = "none", "None"
        STAPLE = "staple", "Stapling"
        SPIRAL = "spiral", "Spiral binding"

    document = models.OneToOneField("documents.Document", on_delete=models.CASCADE, related_name="settings")
    copies = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(100)])
    paper_size = models.CharField(max_length=10, choices=PaperSize.choices, default=PaperSize.A4)
    double_sided = models.BooleanField(default=False)
    colour_mode = models.CharField(max_length=10, choices=ColourMode.choices, default=ColourMode.BW)
    page_range = models.CharField(max_length=200, blank=True, help_text="Blank means all pages.")
    colour_pages = models.CharField(max_length=200, blank=True)
    binding = models.CharField(max_length=10, choices=Binding.choices, default=Binding.NONE)

    class Meta:
        verbose_name_plural = "print settings"

    def __str__(self):
        return f"Settings for {self.document}"


class PageInstruction(models.Model):
    """Normalised, non-overlapping page ranges with their colour choice."""

    settings = models.ForeignKey(PrintSettings, on_delete=models.CASCADE, related_name="page_instructions")
    start_page = models.PositiveIntegerField()
    end_page = models.PositiveIntegerField()
    is_colour = models.BooleanField(default=False)

    class Meta:
        ordering = ["start_page"]
        constraints = [
            models.CheckConstraint(condition=Q(start_page__gte=1), name="page_start_positive"),
            models.CheckConstraint(condition=Q(end_page__gte=F("start_page")), name="page_end_after_start"),
        ]

    def __str__(self):
        pages = f"Page {self.start_page}" if self.start_page == self.end_page else f"Pages {self.start_page}–{self.end_page}"
        return f"{pages}: {'Colour' if self.is_colour else 'Black & white'}"


class Quotation(models.Model):
    """A price set by the shop that differs from the automatic estimate (with the reason)."""

    order = models.ForeignKey(PrintOrder, on_delete=models.CASCADE, related_name="quotations")
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])
    system_estimate = models.DecimalField(max_digits=10, decimal_places=2)
    note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.order}: {self.amount}"


class OrderStatusHistory(models.Model):
    order = models.ForeignKey(PrintOrder, on_delete=models.CASCADE, related_name="history")
    from_status = models.CharField(max_length=20, choices=PrintOrder.Status.choices, blank=True)
    to_status = models.CharField(max_length=20, choices=PrintOrder.Status.choices)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["order", "created_at"]), models.Index(fields=["to_status", "created_at"])]
        verbose_name_plural = "order status history"


class Complaint(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        RESOLVED = "resolved", "Resolved"

    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="complaints")
    order = models.ForeignKey(PrintOrder, on_delete=models.SET_NULL, null=True, blank=True, related_name="complaints")
    subject = models.CharField(max_length=150)
    message = models.TextField(max_length=2000)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True)
    admin_response = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.subject
