"""Budget book: reserve on submit, confirm on approval, release on reject/withdraw."""
from __future__ import annotations

from .models import (
    ApprovalConfig,
    Budget,
    BudgetExceededError,
    ValidationError,
    format_cents,
)


class BudgetBook:
    def __init__(self, config: ApprovalConfig | None = None) -> None:
        self.config = config or ApprovalConfig()
        self._budgets: dict[tuple[str, str, str], Budget] = {}

    def set_budget(self, department: str, category: str, month: str, limit_cents: int) -> Budget:
        budget = Budget(department=department, category=category, month=month, limit_cents=limit_cents)
        budget.validate(self.config)
        key = (department, category, month)
        existing = self._budgets.get(key)
        if existing is not None:
            existing.limit_cents = limit_cents
            return existing
        self._budgets[key] = budget
        return budget

    def get(self, department: str, category: str, month: str) -> Budget | None:
        return self._budgets.get((department, category, month))

    def all_budgets(self) -> list[Budget]:
        return [self._budgets[k] for k in sorted(self._budgets)]

    def can_reserve(self, department: str, category: str, month: str, amount_cents: int) -> bool:
        budget = self.get(department, category, month)
        if budget is None:
            return True  # no budget configured: allowed, tracked in stats without a limit
        return budget.used_cents + amount_cents <= budget.limit_cents

    def reserve(self, department: str, category: str, month: str, amount_cents: int) -> None:
        if amount_cents <= 0:
            raise ValidationError("reserve amount must be positive")
        budget = self.get(department, category, month)
        if budget is None:
            return
        if budget.used_cents + amount_cents > budget.limit_cents:
            raise BudgetExceededError(
                f"budget exceeded for {department}/{category}/{month}: "
                f"used {format_cents(budget.used_cents)} + {format_cents(amount_cents)} "
                f"> limit {format_cents(budget.limit_cents)}"
            )
        budget.reserved_cents += amount_cents

    def confirm(self, department: str, category: str, month: str, amount_cents: int) -> None:
        budget = self.get(department, category, month)
        if budget is None:
            return
        if budget.reserved_cents < amount_cents:
            raise ValidationError("confirm exceeds reserved amount")
        budget.reserved_cents -= amount_cents
        budget.confirmed_cents += amount_cents

    def release(self, department: str, category: str, month: str, amount_cents: int) -> None:
        budget = self.get(department, category, month)
        if budget is None:
            return
        if budget.reserved_cents < amount_cents:
            raise ValidationError("release exceeds reserved amount")
        budget.reserved_cents -= amount_cents

    def to_dict(self) -> dict:
        return {"budgets": [b.to_dict() for b in self.all_budgets()]}

    @classmethod
    def from_dict(cls, data: dict, config: ApprovalConfig | None = None) -> "BudgetBook":
        book = cls(config=config)
        for item in data.get("budgets", []):
            budget = Budget.from_dict(item)
            budget.validate(book.config)
            book._budgets[(budget.department, budget.category, budget.month)] = budget
        return book
