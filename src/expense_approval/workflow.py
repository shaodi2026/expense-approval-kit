"""Approval workflow state machine.

Legal transitions
-----------------
submit    DRAFT   -> PENDING   (level 1)
approve   PENDING -> PENDING   (next level, when more levels remain)
approve   PENDING -> APPROVED  (final level)
reject    PENDING -> REJECTED
transfer  PENDING -> PENDING   (assignee changes, level unchanged)
withdraw  DRAFT   -> WITHDRAWN
withdraw  PENDING -> WITHDRAWN

Any other transition raises WorkflowError and leaves the expense unchanged.
Only the current assignee may approve/reject/transfer a pending expense;
only the submitter may withdraw. When no assignee is configured for a
level (empty string), any named actor except the submitter may act --
this keeps small teams usable while still forbidding self-approval.
"""
from __future__ import annotations

from .models import AuditEntry, Expense, ExpenseStatus, ValidationError, WorkflowError

ACTIONS = ("submit", "approve", "reject", "transfer", "withdraw")


class Workflow:
    def __init__(self, approvers_by_level: dict[int, str] | None = None) -> None:
        self.approvers_by_level = dict(approvers_by_level or {})
        for level, name in self.approvers_by_level.items():
            if not isinstance(level, int) or level < 1:
                raise ValidationError("approver levels must be positive ints")
            if not name or not str(name).strip():
                raise ValidationError("approver name must not be empty")
        self.audit: list[AuditEntry] = []
        self._seq = 0

    def _assignee_for(self, level: int) -> str:
        return self.approvers_by_level.get(level, "")

    def _record(self, expense: Expense, action: str, actor: str,
                from_status: ExpenseStatus, note: str = "") -> AuditEntry:
        self._seq += 1
        entry = AuditEntry(
            seq=self._seq,
            expense_id=expense.expense_id,
            action=action,
            actor=actor,
            from_status=from_status.value,
            to_status=expense.status.value,
            level=expense.current_level,
            note=note,
        )
        self.audit.append(entry)
        return entry

    @staticmethod
    def _require_actor(actor: str) -> None:
        if not actor or not str(actor).strip():
            raise WorkflowError("actor must not be empty")

    def _require_approver(self, expense: Expense, actor: str) -> None:
        if actor == expense.submitter:
            raise WorkflowError("submitter cannot approve/reject/transfer own expense")
        if expense.current_assignee and actor != expense.current_assignee:
            raise WorkflowError(
                f"expense is assigned to {expense.current_assignee!r}, not {actor!r}"
            )

    def submit(self, expense: Expense, actor: str, note: str = "") -> AuditEntry:
        self._require_actor(actor)
        if expense.status != ExpenseStatus.DRAFT:
            raise WorkflowError(f"cannot submit from {expense.status.value}")
        if actor != expense.submitter:
            raise WorkflowError("only the submitter can submit")
        if expense.required_levels < 1:
            raise WorkflowError("required_levels must be >= 1")
        before = expense.status
        expense.status = ExpenseStatus.PENDING
        expense.current_level = 1
        expense.current_assignee = self._assignee_for(1)
        expense.reject_reason = ""
        return self._record(expense, "submit", actor, before, note)

    def approve(self, expense: Expense, actor: str, note: str = "") -> AuditEntry:
        self._require_actor(actor)
        if expense.status != ExpenseStatus.PENDING:
            raise WorkflowError(f"cannot approve from {expense.status.value}")
        self._require_approver(expense, actor)
        before = expense.status
        if expense.current_level < expense.required_levels:
            expense.current_level += 1
            expense.current_assignee = self._assignee_for(expense.current_level)
            return self._record(expense, "approve", actor, before, note)
        expense.status = ExpenseStatus.APPROVED
        expense.current_assignee = ""
        return self._record(expense, "approve", actor, before, note)

    def reject(self, expense: Expense, actor: str, reason: str = "") -> AuditEntry:
        self._require_actor(actor)
        if expense.status != ExpenseStatus.PENDING:
            raise WorkflowError(f"cannot reject from {expense.status.value}")
        self._require_approver(expense, actor)
        if not reason or not reason.strip():
            raise WorkflowError("reject reason must not be empty")
        before = expense.status
        expense.status = ExpenseStatus.REJECTED
        expense.reject_reason = reason
        expense.current_assignee = ""
        return self._record(expense, "reject", actor, before, reason)

    def transfer(self, expense: Expense, actor: str, new_assignee: str, note: str = "") -> AuditEntry:
        self._require_actor(actor)
        if expense.status != ExpenseStatus.PENDING:
            raise WorkflowError(f"cannot transfer from {expense.status.value}")
        self._require_approver(expense, actor)
        if not new_assignee or not new_assignee.strip():
            raise WorkflowError("new_assignee must not be empty")
        if new_assignee == expense.submitter:
            raise WorkflowError("cannot transfer to the submitter")
        if new_assignee == expense.current_assignee:
            raise WorkflowError("new_assignee is already the assignee")
        before = expense.status
        expense.current_assignee = new_assignee
        return self._record(expense, "transfer", actor, before, note or f"to {new_assignee}")

    def withdraw(self, expense: Expense, actor: str, note: str = "") -> AuditEntry:
        self._require_actor(actor)
        if expense.status not in (ExpenseStatus.DRAFT, ExpenseStatus.PENDING):
            raise WorkflowError(f"cannot withdraw from {expense.status.value}")
        if actor != expense.submitter:
            raise WorkflowError("only the submitter can withdraw")
        before = expense.status
        expense.status = ExpenseStatus.WITHDRAWN
        expense.current_assignee = ""
        return self._record(expense, "withdraw", actor, before, note)

    def audit_for(self, expense_id: str) -> list[AuditEntry]:
        return [e for e in self.audit if e.expense_id == expense_id]
