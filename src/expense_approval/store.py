"""In-memory store with JSON persistence."""
from __future__ import annotations

import json
from pathlib import Path

from .budget import BudgetBook
from .models import ApprovalConfig, AuditEntry, Expense, ValidationError
from .workflow import Workflow


class Store:
    def __init__(self, config: ApprovalConfig | None = None,
                 approvers_by_level: dict[int, str] | None = None) -> None:
        self.config = config or ApprovalConfig()
        self.expenses: dict[str, Expense] = {}
        self.budgets = BudgetBook(config=self.config)
        self.workflow = Workflow(approvers_by_level=approvers_by_level)

    def add_expense(self, expense: Expense) -> Expense:
        if expense.expense_id in self.expenses:
            raise ValidationError(f"duplicate expense_id: {expense.expense_id!r}")
        self.expenses[expense.expense_id] = expense
        return expense

    def get_expense(self, expense_id: str) -> Expense:
        try:
            return self.expenses[expense_id]
        except KeyError as exc:
            raise ValidationError(f"unknown expense_id: {expense_id!r}") from exc

    def all_expenses(self) -> list[Expense]:
        return [self.expenses[k] for k in sorted(self.expenses)]

    def save(self, path: str | Path) -> None:
        data = {
            "expenses": [e.to_dict() for e in self.all_expenses()],
            "budgets": self.budgets.to_dict()["budgets"],
            "audit": [a.to_dict() for a in self.workflow.audit],
            "approvers_by_level": {str(k): v for k, v in self.workflow.approvers_by_level.items()},
            "audit_seq": self.workflow._seq,
        }
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path, config: ApprovalConfig | None = None) -> "Store":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        approvers = {int(k): str(v) for k, v in data.get("approvers_by_level", {}).items()}
        store = cls(config=config, approvers_by_level=approvers)
        for item in data.get("expenses", []):
            expense = Expense.from_dict(item)
            store.expenses[expense.expense_id] = expense
        store.budgets = BudgetBook.from_dict({"budgets": data.get("budgets", [])}, config=store.config)
        store.workflow.audit = [AuditEntry.from_dict(a) for a in data.get("audit", [])]
        store.workflow._seq = int(data.get("audit_seq", len(store.workflow.audit)))
        return store
