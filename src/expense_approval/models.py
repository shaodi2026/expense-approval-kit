"""Core data models and money helpers for expense-approval-kit.

Money is stored as integer cents to avoid floating point error.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import Enum


class ValidationError(ValueError):
    """Raised when an expense or configuration value is invalid."""


class WorkflowError(ValueError):
    """Raised when a workflow transition is illegal."""


class BudgetExceededError(ValueError):
    """Raised when a submission would exceed its budget."""


class ExpenseStatus(str, Enum):
    DRAFT = "draft"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


DEFAULT_CATEGORIES = frozenset(
    {"travel", "meals", "office", "transport", "lodging", "training", "other"}
)

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_INVOICE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_]*$")


def parse_amount_to_cents(value: str | int | Decimal) -> int:
    """Parse a yuan amount into integer cents.

    Accepts a string like ``"123.45"``, an int (whole yuan), or Decimal.
    Rejects floats (to avoid binary floating point surprises), values
    with more than two decimal places, and non-positive amounts.
    """
    if isinstance(value, bool):
        raise ValidationError("amount must not be a boolean")
    if isinstance(value, float):
        raise ValidationError("amount must be str, int or Decimal, not float")
    try:
        dec = Decimal(value) if not isinstance(value, Decimal) else value
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationError(f"invalid amount: {value!r}") from exc
    if not dec.is_finite():
        raise ValidationError("amount must be finite")
    if dec <= 0:
        raise ValidationError("amount must be positive")
    cents = dec * 100
    if cents != cents.to_integral_value():
        raise ValidationError("amount must have at most two decimal places")
    return int(cents)


def format_cents(cents: int) -> str:
    """Format integer cents as a yuan string with two decimals."""
    if isinstance(cents, bool) or not isinstance(cents, int):
        raise ValidationError("cents must be an int")
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"


def validate_date(value: str) -> str:
    if not isinstance(value, str) or not _DATE_RE.match(value):
        raise ValidationError(f"expense_date must be YYYY-MM-DD, got {value!r}")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError(f"invalid expense_date: {value!r}") from exc
    return value


def validate_month(value: str) -> str:
    if not isinstance(value, str) or not _MONTH_RE.match(value):
        raise ValidationError(f"month must be YYYY-MM, got {value!r}")
    return value


def month_of(date_str: str) -> str:
    validate_date(date_str)
    return date_str[:7]


@dataclass(frozen=True)
class ApprovalConfig:
    """Configurable validation and approval rules.

    thresholds_cents: ascending list of (upper_bound_cents, levels).
    The first bound >= amount decides the required levels; amounts
    above the last bound use ``max_levels``.
    """

    allowed_categories: frozenset[str] = DEFAULT_CATEGORIES
    attachment_required_categories: frozenset[str] = frozenset({"travel", "lodging"})
    attachment_threshold_cents: int | None = 100_000  # 1000 yuan
    thresholds_cents: tuple[tuple[int, int], ...] = ((50_000, 1), (500_000, 2))
    max_levels: int = 3
    warning_ratio: float = 0.8

    def __post_init__(self) -> None:
        if not self.allowed_categories:
            raise ValidationError("allowed_categories must not be empty")
        unknown = self.attachment_required_categories - self.allowed_categories
        if unknown:
            raise ValidationError(f"attachment categories not allowed: {sorted(unknown)}")
        if self.attachment_threshold_cents is not None and self.attachment_threshold_cents <= 0:
            raise ValidationError("attachment_threshold_cents must be positive")
        bounds = [b for b, _ in self.thresholds_cents]
        if bounds != sorted(bounds) or any(b <= 0 for b in bounds):
            raise ValidationError("thresholds_cents bounds must be positive and ascending")
        levels = [lv for _, lv in self.thresholds_cents]
        if any(lv < 1 for lv in levels) or levels != sorted(levels):
            raise ValidationError("threshold levels must be >=1 and ascending")
        if self.max_levels < 1:
            raise ValidationError("max_levels must be >= 1")
        if levels and self.max_levels < levels[-1]:
            raise ValidationError("max_levels must be >= last threshold level")
        if not (0 < self.warning_ratio <= 1):
            raise ValidationError("warning_ratio must be in (0, 1]")

    def required_levels(self, amount_cents: int) -> int:
        for bound, levels in self.thresholds_cents:
            if amount_cents <= bound:
                return levels
        return self.max_levels

    def attachment_required(self, category: str, amount_cents: int) -> bool:
        if category in self.attachment_required_categories:
            return True
        if self.attachment_threshold_cents is not None:
            return amount_cents >= self.attachment_threshold_cents
        return False


@dataclass
class Expense:
    expense_id: str
    submitter: str
    department: str
    category: str
    amount_cents: int
    expense_date: str
    description: str
    invoice_no: str = ""
    attachments: tuple[str, ...] = ()
    status: ExpenseStatus = ExpenseStatus.DRAFT
    required_levels: int = 1
    current_level: int = 0  # 0 while draft; 1..required_levels while pending
    current_assignee: str = ""
    reject_reason: str = ""

    @property
    def month(self) -> str:
        return self.expense_date[:7]

    def validate(self, config: ApprovalConfig) -> None:
        if not self.expense_id or not str(self.expense_id).strip():
            raise ValidationError("expense_id must not be empty")
        if not self.submitter or not self.submitter.strip():
            raise ValidationError("submitter must not be empty")
        if not self.department or not self.department.strip():
            raise ValidationError("department must not be empty")
        if self.category not in config.allowed_categories:
            raise ValidationError(
                f"category {self.category!r} not in {sorted(config.allowed_categories)}"
            )
        if isinstance(self.amount_cents, bool) or not isinstance(self.amount_cents, int):
            raise ValidationError("amount_cents must be an int (cents)")
        if self.amount_cents <= 0:
            raise ValidationError("amount must be positive")
        validate_date(self.expense_date)
        if not self.description or not self.description.strip():
            raise ValidationError("description must not be empty")
        if self.invoice_no:
            if not _INVOICE_RE.match(self.invoice_no):
                raise ValidationError(f"invalid invoice_no: {self.invoice_no!r}")
        clean_attachments = [a for a in self.attachments if a and str(a).strip()]
        if config.attachment_required(self.category, self.amount_cents) and not clean_attachments:
            raise ValidationError(
                f"attachment required for category={self.category} "
                f"amount={format_cents(self.amount_cents)}"
            )

    def to_dict(self) -> dict:
        return {
            "expense_id": self.expense_id,
            "submitter": self.submitter,
            "department": self.department,
            "category": self.category,
            "amount_cents": self.amount_cents,
            "expense_date": self.expense_date,
            "description": self.description,
            "invoice_no": self.invoice_no,
            "attachments": list(self.attachments),
            "status": self.status.value,
            "required_levels": self.required_levels,
            "current_level": self.current_level,
            "current_assignee": self.current_assignee,
            "reject_reason": self.reject_reason,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Expense":
        return cls(
            expense_id=str(data["expense_id"]),
            submitter=str(data["submitter"]),
            department=str(data["department"]),
            category=str(data["category"]),
            amount_cents=int(data["amount_cents"]),
            expense_date=str(data["expense_date"]),
            description=str(data["description"]),
            invoice_no=str(data.get("invoice_no", "")),
            attachments=tuple(data.get("attachments", [])),
            status=ExpenseStatus(data.get("status", "draft")),
            required_levels=int(data.get("required_levels", 1)),
            current_level=int(data.get("current_level", 0)),
            current_assignee=str(data.get("current_assignee", "")),
            reject_reason=str(data.get("reject_reason", "")),
        )


@dataclass
class AuditEntry:
    seq: int
    expense_id: str
    action: str
    actor: str
    from_status: str
    to_status: str
    level: int
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "seq": self.seq,
            "expense_id": self.expense_id,
            "action": self.action,
            "actor": self.actor,
            "from_status": self.from_status,
            "to_status": self.to_status,
            "level": self.level,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AuditEntry":
        return cls(
            seq=int(data["seq"]),
            expense_id=str(data["expense_id"]),
            action=str(data["action"]),
            actor=str(data["actor"]),
            from_status=str(data["from_status"]),
            to_status=str(data["to_status"]),
            level=int(data["level"]),
            note=str(data.get("note", "")),
        )


@dataclass
class Budget:
    department: str
    category: str
    month: str
    limit_cents: int
    reserved_cents: int = 0
    confirmed_cents: int = 0

    def validate(self, config: ApprovalConfig) -> None:
        if not self.department or not self.department.strip():
            raise ValidationError("budget department must not be empty")
        if self.category not in config.allowed_categories:
            raise ValidationError(f"budget category {self.category!r} not allowed")
        validate_month(self.month)
        if isinstance(self.limit_cents, bool) or not isinstance(self.limit_cents, int):
            raise ValidationError("limit_cents must be an int")
        if self.limit_cents < 0:
            raise ValidationError("limit_cents must be >= 0")
        if self.reserved_cents < 0 or self.confirmed_cents < 0:
            raise ValidationError("reserved/confirmed must be >= 0")

    @property
    def used_cents(self) -> int:
        return self.reserved_cents + self.confirmed_cents

    @property
    def remaining_cents(self) -> int:
        return self.limit_cents - self.used_cents

    @property
    def utilization(self) -> float:
        if self.limit_cents == 0:
            return 1.0 if self.used_cents > 0 else 0.0
        return self.used_cents / self.limit_cents

    def to_dict(self) -> dict:
        return {
            "department": self.department,
            "category": self.category,
            "month": self.month,
            "limit_cents": self.limit_cents,
            "reserved_cents": self.reserved_cents,
            "confirmed_cents": self.confirmed_cents,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Budget":
        return cls(
            department=str(data["department"]),
            category=str(data["category"]),
            month=str(data["month"]),
            limit_cents=int(data["limit_cents"]),
            reserved_cents=int(data.get("reserved_cents", 0)),
            confirmed_cents=int(data.get("confirmed_cents", 0)),
        )
