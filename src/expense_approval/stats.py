"""Expense statistics and budget overspend warnings."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .budget import BudgetBook
from .models import ApprovalConfig, Expense, ExpenseStatus


@dataclass
class GroupStats:
    key: str
    count: int = 0
    submitted_cents: int = 0  # pending + approved
    approved_cents: int = 0
    pending_cents: int = 0
    rejected_cents: int = 0
    withdrawn_cents: int = 0
    draft_cents: int = 0

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "count": self.count,
            "submitted_cents": self.submitted_cents,
            "approved_cents": self.approved_cents,
            "pending_cents": self.pending_cents,
            "rejected_cents": self.rejected_cents,
            "withdrawn_cents": self.withdrawn_cents,
            "draft_cents": self.draft_cents,
        }


def _summarize(expenses: list[Expense], key_fn) -> list[GroupStats]:
    groups: dict[str, GroupStats] = {}
    for exp in expenses:
        key = key_fn(exp)
        group = groups.setdefault(key, GroupStats(key=key))
        group.count += 1
        if exp.status == ExpenseStatus.APPROVED:
            group.approved_cents += exp.amount_cents
            group.submitted_cents += exp.amount_cents
        elif exp.status == ExpenseStatus.PENDING:
            group.pending_cents += exp.amount_cents
            group.submitted_cents += exp.amount_cents
        elif exp.status == ExpenseStatus.REJECTED:
            group.rejected_cents += exp.amount_cents
        elif exp.status == ExpenseStatus.WITHDRAWN:
            group.withdrawn_cents += exp.amount_cents
        elif exp.status == ExpenseStatus.DRAFT:
            group.draft_cents += exp.amount_cents
    return [groups[k] for k in sorted(groups)]


def by_department(expenses: list[Expense]) -> list[GroupStats]:
    return _summarize(expenses, lambda e: e.department)


def by_category(expenses: list[Expense]) -> list[GroupStats]:
    return _summarize(expenses, lambda e: e.category)


def by_month(expenses: list[Expense]) -> list[GroupStats]:
    return _summarize(expenses, lambda e: e.month)


def by_department_category_month(expenses: list[Expense]) -> list[GroupStats]:
    return _summarize(expenses, lambda e: f"{e.department}/{e.category}/{e.month}")


@dataclass
class BudgetWarning:
    department: str
    category: str
    month: str
    limit_cents: int
    used_cents: int
    reserved_cents: int
    confirmed_cents: int
    utilization: float
    level: str  # "warning" or "exceeded"

    def to_dict(self) -> dict:
        return {
            "department": self.department,
            "category": self.category,
            "month": self.month,
            "limit_cents": self.limit_cents,
            "used_cents": self.used_cents,
            "reserved_cents": self.reserved_cents,
            "confirmed_cents": self.confirmed_cents,
            "utilization": round(self.utilization, 4),
            "level": self.level,
        }


def budget_warnings(book: BudgetBook, config: ApprovalConfig | None = None) -> list[BudgetWarning]:
    cfg = config or book.config
    warnings: list[BudgetWarning] = []
    for budget in book.all_budgets():
        util = budget.utilization
        if util > 1.0:
            level = "exceeded"
        elif util >= cfg.warning_ratio:
            level = "warning"
        else:
            continue
        warnings.append(
            BudgetWarning(
                department=budget.department,
                category=budget.category,
                month=budget.month,
                limit_cents=budget.limit_cents,
                used_cents=budget.used_cents,
                reserved_cents=budget.reserved_cents,
                confirmed_cents=budget.confirmed_cents,
                utilization=util,
                level=level,
            )
        )
    return warnings


def totals(expenses: list[Expense]) -> dict:
    counts: dict[str, int] = defaultdict(int)
    amounts: dict[str, int] = defaultdict(int)
    for exp in expenses:
        counts[exp.status.value] += 1
        amounts[exp.status.value] += exp.amount_cents
    return {
        "count": len(expenses),
        "counts_by_status": dict(sorted(counts.items())),
        "amounts_by_status_cents": dict(sorted(amounts.items())),
        "approved_cents": amounts.get("approved", 0),
        "pending_cents": amounts.get("pending", 0),
    }
