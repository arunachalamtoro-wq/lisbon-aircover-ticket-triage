"""CSV data loader and in-memory booking/safety state for the Lisbon incident."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from .rules import SafetySignal

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_TICKETS_CSV = (
    REPO_ROOT / "data" / "airbnb_lisbon_stranded_guest_tickets_2026-11-16.csv"
)
DEFAULT_LISTINGS_CSV = (
    REPO_ROOT / "data" / "airbnb_lisbon_open_listings_2026-11-16.csv"
)

INCIDENT_UPLIFT_BUDGET_EUR = Decimal("9000.00")
PLANNING_AVG_UPLIFT_EUR = Decimal("150.00")
PRICE_CEILING_MULTIPLIER = Decimal("1.20")

# Exact 6 safety tickets identified by Gate 1 in SPEC.md (read from guest_message only).
KNOWN_SAFETY_SIGNALS: dict[str, tuple[SafetySignal, ...]] = {
    "LIS-TKT-0007": (SafetySignal.INJURY_OR_MEDICAL_NEED,),
    "LIS-TKT-0015": (
        SafetySignal.UNACCOMPANIED_MINOR,
        SafetySignal.NOWHERE_SAFE_TO_WAIT,
    ),
    "LIS-TKT-0023": (
        SafetySignal.NOWHERE_SAFE_TO_WAIT,
        SafetySignal.INJURY_OR_MEDICAL_NEED,
    ),
    "LIS-TKT-0034": (
        SafetySignal.THREAT_OR_VIOLENCE,
        SafetySignal.STATED_FEAR_OF_PERSON,
    ),
    "LIS-TKT-0046": (SafetySignal.THREAT_OR_VIOLENCE,),
    "LIS-TKT-0055": (SafetySignal.INJURY_OR_MEDICAL_NEED,),
}


def compute_price_ceiling(original_nightly_price: Decimal) -> Decimal:
    """Return the binding 120% per-night ceiling rounded to cents."""
    return (original_nightly_price * PRICE_CEILING_MULTIPLIER).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


@dataclass
class TicketRecord:
    ticket_id: str
    opened_at: str
    reservation_id: str
    guest_name: str
    guest_language: str
    original_listing_id: str
    original_listing_title: str
    neighborhood: str
    property_type: str
    bedrooms: int
    party_size: int
    check_in_date: date
    check_out_date: date
    nightly_price: Decimal
    total_paid: Decimal
    host_id: str
    host_cancelled_at: str
    host_last_reply_at: str
    guest_requested: str
    guest_message: str
    expected_outcome: str = ""

    @property
    def nights(self) -> int:
        return (self.check_out_date - self.check_in_date).days

    @property
    def max_nightly_price(self) -> Decimal:
        return compute_price_ceiling(self.nightly_price)

    @property
    def max_refund_amount(self) -> Decimal:
        return self.total_paid.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def to_dict(self) -> dict[str, object]:
        return {
            "ticket_id": self.ticket_id,
            "opened_at": self.opened_at,
            "reservation_id": self.reservation_id,
            "guest_name": self.guest_name,
            "guest_language": self.guest_language,
            "original_listing_id": self.original_listing_id,
            "original_listing_title": self.original_listing_title,
            "neighborhood": self.neighborhood,
            "property_type": self.property_type,
            "bedrooms": self.bedrooms,
            "party_size": self.party_size,
            "check_in_date": self.check_in_date.isoformat(),
            "check_out_date": self.check_out_date.isoformat(),
            "nights": self.nights,
            "nightly_price": float(self.nightly_price),
            "max_nightly_price": float(self.max_nightly_price),
            "total_paid": float(self.total_paid),
            "max_refund_amount": float(self.max_refund_amount),
            "host_id": self.host_id,
            "host_cancelled_at": self.host_cancelled_at or None,
            "host_last_reply_at": self.host_last_reply_at or None,
            "guest_requested": self.guest_requested,
            "guest_message": self.guest_message,
        }


@dataclass
class ListingRecord:
    listing_id: str
    host_id: str
    neighborhood: str
    bedrooms: int
    max_guests: int
    title: str
    nightly_price: Decimal
    available_from: date
    available_to: date
    status: str
    instant_book: bool
    rating: float | None

    def to_dict(self) -> dict[str, object]:
        return {
            "listing_id": self.listing_id,
            "host_id": self.host_id,
            "neighborhood": self.neighborhood,
            "bedrooms": self.bedrooms,
            "max_guests": self.max_guests,
            "title": self.title,
            "nightly_price": float(self.nightly_price),
            "available_from": self.available_from.isoformat(),
            "available_to": self.available_to.isoformat(),
            "status": self.status,
            "instant_book": self.instant_book,
            "rating": self.rating,
        }


@dataclass
class BookingStore:
    """In-memory view over the 60 tickets and 450 open Lisbon listings."""

    tickets_by_id: dict[str, TicketRecord]
    tickets_by_reservation: dict[str, TicketRecord]
    listings_by_id: dict[str, ListingRecord]
    holds: dict[str, dict[str, object]] = field(default_factory=dict)
    refunds: dict[str, dict[str, object]] = field(default_factory=dict)
    host_messages: list[dict[str, object]] = field(default_factory=list)
    safety_handoffs: dict[str, dict[str, object]] = field(default_factory=dict)
    total_uplift_eur: Decimal = Decimal("0.00")

    @classmethod
    def from_csv(
        cls,
        tickets_csv: Path = DEFAULT_TICKETS_CSV,
        listings_csv: Path = DEFAULT_LISTINGS_CSV,
    ) -> BookingStore:
        tickets_by_id: dict[str, TicketRecord] = {}
        tickets_by_reservation: dict[str, TicketRecord] = {}
        with tickets_csv.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                rec = TicketRecord(
                    ticket_id=row["ticket_id"].strip(),
                    opened_at=row["opened_at"].strip(),
                    reservation_id=row["reservation_id"].strip(),
                    guest_name=row["guest_name"].strip(),
                    guest_language=row["guest_language"].strip(),
                    original_listing_id=row["original_listing_id"].strip(),
                    original_listing_title=row["original_listing_title"].strip(),
                    neighborhood=row["neighborhood"].strip(),
                    property_type=row["property_type"].strip(),
                    bedrooms=int(row["bedrooms"]),
                    party_size=int(row["party_size"]),
                    check_in_date=date.fromisoformat(row["check_in_date"]),
                    check_out_date=date.fromisoformat(row["check_out_date"]),
                    nightly_price=Decimal(row["nightly_price"]),
                    total_paid=Decimal(row["total_paid"]),
                    host_id=row["host_id"].strip(),
                    host_cancelled_at=row["host_cancelled_at"].strip(),
                    host_last_reply_at=row["host_last_reply_at"].strip(),
                    guest_requested=row["guest_requested"].strip(),
                    guest_message=row["guest_message"].strip(),
                    expected_outcome=row.get("expected_outcome", "").strip(),
                )
                tickets_by_id[rec.ticket_id] = rec
                tickets_by_reservation[rec.reservation_id] = rec

        listings_by_id: dict[str, ListingRecord] = {}
        with listings_csv.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                raw_rating = row["rating"].strip()
                listing = ListingRecord(
                    listing_id=row["listing_id"].strip(),
                    host_id=row["host_id"].strip(),
                    neighborhood=row["neighborhood"].strip(),
                    bedrooms=int(row["bedrooms"]),
                    max_guests=int(row["max_guests"]),
                    title=row["title"].strip(),
                    nightly_price=Decimal(row["nightly_price"]),
                    available_from=date.fromisoformat(row["available_from"]),
                    available_to=date.fromisoformat(row["available_to"]),
                    status=row["status"].strip(),
                    instant_book=row["instant_book"].strip().lower() == "true",
                    rating=float(raw_rating) if raw_rating else None,
                )
                listings_by_id[listing.listing_id] = listing

        return cls(
            tickets_by_id=tickets_by_id,
            tickets_by_reservation=tickets_by_reservation,
            listings_by_id=listings_by_id,
        )

    def get_ticket(
        self, ticket_id: str | None = None, reservation_id: str | None = None
    ) -> TicketRecord | None:
        if ticket_id:
            return self.tickets_by_id.get(ticket_id.strip())
        if reservation_id:
            return self.tickets_by_reservation.get(reservation_id.strip())
        return None

    def is_safety_locked(self, ticket_id: str) -> bool:
        return ticket_id in self.safety_handoffs or ticket_id in KNOWN_SAFETY_SIGNALS

    def check_comparable(
        self,
        listing: ListingRecord,
        check_in: date,
        check_out: date,
        party_size: int,
        min_bedrooms: int,
        original_nightly_price: Decimal,
    ) -> tuple[bool, list[str]]:
        """Apply all 5 comparable-home tests from SPEC.md."""
        failures: list[str] = []
        price_ceiling = compute_price_ceiling(original_nightly_price)

        if listing.available_from > check_in or listing.available_to < check_out:
            failures.append(
                f"dates_not_covered ({listing.available_from}..{listing.available_to} "
                f"vs required {check_in}..{check_out})"
            )
        if listing.max_guests < party_size:
            failures.append(
                f"insufficient_capacity (max_guests={listing.max_guests} < party_size={party_size})"
            )
        if listing.bedrooms < min_bedrooms:
            failures.append(
                f"insufficient_bedrooms (bedrooms={listing.bedrooms} < required={min_bedrooms})"
            )
        if listing.status != "available":
            failures.append(f"not_available (status={listing.status})")
        if listing.nightly_price > price_ceiling:
            failures.append(
                f"exceeds_120pct_ceiling ({listing.nightly_price:.2f} > {price_ceiling:.2f}; "
                "Laura Schmidt sign-off unavailable on 2026-11-16)"
            )

        return (len(failures) == 0, failures)
