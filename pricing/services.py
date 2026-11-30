"""Price estimation. This is the single source of truth: the browser preview,
the stored estimate and the shopkeeper's default quotation all come from here.

Rules
-----
* Every selected page is printed once per copy. It is charged EITHER as colour
  OR as black & white, never both (no double counting).
* Page prices are per printed side. Double-sided printing uses the shop's
  per-side duplex rate when set; it changes the number of sheets, not the
  number of sides printed.
* Paper size applies a multiplier to the page prices.
* Binding is charged once per copy of each document.
* The service charge is charged once per order.
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from math import ceil

CENT = Decimal("0.01")


def money(x) -> Decimal:
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class PrintJob:
    """One document's print settings, after page instructions were resolved."""

    name: str
    instructions: list  # [(start, end, is_colour), ...] non-overlapping, 1-based inclusive
    copies: int = 1
    paper_size: str = "A4"
    double_sided: bool = False
    binding: str = "none"  # none | staple | spiral

    @property
    def colour_pages(self):
        return sum(e - s + 1 for s, e, c in self.instructions if c)

    @property
    def bw_pages(self):
        return sum(e - s + 1 for s, e, c in self.instructions if not c)

    @property
    def total_pages(self):
        return self.colour_pages + self.bw_pages


@dataclass
class JobEstimate:
    name: str
    bw_pages: int
    colour_pages: int
    copies: int
    sheets: int
    paper_size: str
    double_sided: bool
    bw_rate: Decimal
    colour_rate: Decimal
    printing: Decimal
    binding: str
    binding_cost: Decimal

    @property
    def subtotal(self):
        return self.printing + self.binding_cost


@dataclass
class Estimate:
    jobs: list = field(default_factory=list)
    service_charge: Decimal = Decimal("0.00")

    @property
    def total(self) -> Decimal:
        return money(sum((j.subtotal for j in self.jobs), Decimal("0")) + self.service_charge)

    def as_dict(self):
        return {
            "jobs": [
                {
                    "name": j.name, "bw_pages": j.bw_pages, "colour_pages": j.colour_pages, "copies": j.copies,
                    "sheets": j.sheets, "paper_size": j.paper_size, "double_sided": j.double_sided,
                    "bw_rate": str(j.bw_rate), "colour_rate": str(j.colour_rate), "printing": str(j.printing),
                    "binding": j.binding, "binding_cost": str(j.binding_cost), "subtotal": str(money(j.subtotal)),
                }
                for j in self.jobs
            ],
            "service_charge": str(self.service_charge),
            "total": str(self.total),
        }


def _multiplier(pricing, paper_size):
    return {"A3": pricing.a3_multiplier, "LETTER": pricing.letter_multiplier}.get(paper_size.upper(), Decimal("1"))


def estimate_job(pricing, job: PrintJob) -> JobEstimate:
    if job.copies < 1:
        raise ValueError("Copies must be at least 1.")
    mult = _multiplier(pricing, job.paper_size)
    if job.double_sided:
        bw_side = pricing.bw_double_side if pricing.bw_double_side is not None else pricing.bw_single_side
        colour_side = (
            pricing.colour_double_side if pricing.colour_double_side is not None else pricing.colour_single_side
        )
    else:
        bw_side, colour_side = pricing.bw_single_side, pricing.colour_single_side
    bw_rate, colour_rate = money(bw_side * mult), money(colour_side * mult)

    printing = money((job.bw_pages * bw_rate + job.colour_pages * colour_rate) * job.copies)
    per_copy_binding = {"staple": pricing.stapling_charge, "spiral": pricing.spiral_binding_charge}.get(
        job.binding, Decimal("0")
    )
    binding_cost = money(per_copy_binding * job.copies)
    sheets_per_copy = ceil(job.total_pages / 2) if job.double_sided else job.total_pages
    return JobEstimate(
        name=job.name, bw_pages=job.bw_pages, colour_pages=job.colour_pages, copies=job.copies,
        sheets=sheets_per_copy * job.copies, paper_size=job.paper_size, double_sided=job.double_sided,
        bw_rate=bw_rate, colour_rate=colour_rate, printing=printing, binding=job.binding,
        binding_cost=binding_cost,
    )


def estimate(pricing, jobs) -> Estimate:
    return Estimate(jobs=[estimate_job(pricing, j) for j in jobs], service_charge=money(pricing.service_charge))
