"""ExpenseService: coordinates validation, workflow and budgets.

Invoice de-duplication rule: an invoice number is blocked while another
expense carrying it is in DRAFT, PENDING or APPROVED. REJECTED and
WITHDRAWN expenses free the invoice number so a corrected expense can
be submitted again.
"""
from __future__ import annotations

from . import stats as stats_mod
from .models import (
    ApprovalConfig,
    Expense,
    ExpenseStatus,
    ValidationError,
    parse_amount_to_cents,
)
from .store import Store

_ACTIVE_FOR_INVOICE = (ExpenseStatus.DRAFT, ExpenseStatus.PENDING, ExpenseStatus.APPROVED)


class ExpenseService:
    def __init__(self, config: ApprovalConfig | None = None,
                 approvers_by_level: dict[int, str] | None = None,
                 store: Store | None = None) -> None:
        self.store = store or Store(config=config, approvers_by_level=approvers_by_level)
        self.config = self.store.config

    # -- budgets ---------------------------------------------------------
    def set_budget_yuan(self, department: str, category: str, month: str, limit_yuan: str):
        return self.store.budgets.set_budget(
            department, category, month, parse_amount_to_cents(limit_yuan)
            if str(limit_yuan).strip() not in ("0", "0.0", "0.00") else 0
        )

    def set_budget_cents(self, department: str, category: str, month: str, limit_cents: int):
        return self.store.budgets.set_budget(department, category, month, limit_cents)

    # -- expenses --------------------------------------------------------
    def create_expense(self, expense_id: str, submitter: str, department: str,
                       category: str, amount_yuan: str, expense_date: str,
                       description: str, invoice_no: str = "",
                       attachments: tuple[str, ...] | list[str] = ()) -> Expense:
        amount_cents = parse_amount_to_cents(amount_yuan)
        expense = Expense(
            expense_id=expense_id,
            submitter=submitter,
            department=department,
            category=category,
            amount_cents=amount_cents,
            expense_date=expense_date,
            description=description,
            invoice_no=invoice_no,
            attachments=tuple(attachments),
            required_levels=self.config.required_levels(amount_cents),
        )
        expense.validate(self.config)
        self._check_invoice_unique(expense)
        return self.store.add_expense(expense)

    def _check_invoice_unique(self, candidate: Expense) -> None:
        if not candidate.invoice_no:
            return
        for other in self.store.all_expenses():
            if other.expense_id == candidate.expense_id:
                continue
            if other.invoice_no == candidate.invoice_no and other.status in _ACTIVE_FOR_INVOICE:
                raise ValidationError(
                    f"duplicate invoice_no {candidate.invoice_no!r} "
                    f"(already used by {other.expense_id})"
                )

    def submit(self, expense_id: str, actor: str, note: str = ""):
        expense = self.store.get_expense(expense_id)
        expense.validate(self.config)
        self._check_invoice_unique(expense)
        # Reserve first so a budget failure leaves the expense in DRAFT.
        self.store.budgets.reserve(expense.department, expense.category, expense.month, expense.amount_cents)
        try:
            return self.store.workflow.submit(expense, actor, note)
        except Exception:
            self.store.budgets.release(expense.department, expense.category, expense.month, expense.amount_cents)
            raise

    def approve(self, expense_id: str, actor: str, note: str = ""):
        expense = self.store.get_expense(expense_id)
        was_pending = expense.status == ExpenseStatus.PENDING
        was_final = was_pending and expense.current_level >= expense.required_levels
        entry = self.store.workflow.approve(expense, actor, note)
        if was_final and expense.status == ExpenseStatus.APPROVED:
            self.store.budgets.confirm(expense.department, expense.category, expense.month, expense.amount_cents)
        return entry

    def reject(self, expense_id: str, actor: str, reason: str):
        expense = self.store.get_expense(expense_id)
        entry = self.store.workflow.reject(expense, actor, reason)
        self.store.budgets.release(expense.department, expense.category, expense.month, expense.amount_cents)
        return entry

    def transfer(self, expense_id: str, actor: str, new_assignee: str, note: str = ""):
        expense = self.store.get_expense(expense_id)
        return self.store.workflow.transfer(expense, actor, new_assignee, note)

    def withdraw(self, expense_id: str, actor: str, note: str = ""):
        expense = self.store.get_expense(expense_id)
        was_pending = expense.status == ExpenseStatus.PENDING
        entry = self.store.workflow.withdraw(expense, actor, note)
        if was_pending:
            self.store.budgets.release(expense.department, expense.category, expense.month, expense.amount_cents)
        return entry

    # -- reporting -------------------------------------------------------
    def list_expenses(self, status: str | None = None) -> list[Expense]:
        expenses = self.store.all_expenses()
        if status is None:
            return expenses
        wanted = ExpenseStatus(status)
        return [e for e in expenses if e.status == wanted]

    def stats_by_department(self):
        return stats_mod.by_department(self.store.all_expenses())

    def stats_by_category(self):
        return stats_mod.by_category(self.store.all_expenses())

    def stats_by_month(self):
        return stats_mod.by_month(self.store.all_expenses())

    def budget_warnings(self):
        return stats_mod.budget_warnings(self.store.budgets, self.config)

    def totals(self):
        return stats_mod.totals(self.store.all_expenses())

    def audit_for(self, expense_id: str):
        return self.store.workflow.audit_for(expense_id)
