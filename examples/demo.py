"""Runnable demo: budgets, multi-level approval, reject/release, stats and warnings.

Run from the repository root:
    PYTHONPATH=src python3 examples/demo.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from expense_approval import ExpenseService, format_cents  # noqa: E402


def main() -> None:
    service = ExpenseService(approvers_by_level={1: "manager", 2: "director", 3: "finance"})

    service.set_budget_yuan("sales", "travel", "2026-12", "10000.00")
    service.set_budget_yuan("sales", "meals", "2026-12", "2000.00")
    service.set_budget_yuan("ops", "office", "2026-12", "1000.00")

    # Small expense: 1 approval level.
    service.create_expense("E001", "alice", "sales", "meals", "320.50", "2026-12-03",
                           "client lunch", invoice_no="INV-001", attachments=("receipt.pdf",))
    service.submit("E001", "alice")
    service.approve("E001", "manager")

    # Medium expense: 2 approval levels.
    service.create_expense("E002", "bob", "sales", "travel", "4200.00", "2026-12-05",
                           "train and hotel", invoice_no="INV-002", attachments=("ticket.pdf",))
    service.submit("E002", "bob")
    service.approve("E002", "manager")
    service.approve("E002", "director")

    # Rejected expense: its budget reservation is released.
    service.create_expense("E003", "carol", "ops", "office", "850.00", "2026-12-06",
                           "printer paper", invoice_no="INV-003", attachments=("quote.pdf",))
    service.submit("E003", "carol")
    service.reject("E003", "manager", "missing price comparison")

    # Pending expense that pushes sales/travel over the 80% warning line.
    service.create_expense("E004", "alice", "sales", "travel", "3900.00", "2026-12-08",
                           "conference trip", invoice_no="INV-004", attachments=("agenda.pdf",))
    service.submit("E004", "alice")

    print("== Expenses ==")
    for exp in service.list_expenses():
        print(f"{exp.expense_id} {exp.status.value} {exp.department}/{exp.category} "
              f"{format_cents(exp.amount_cents)} levels={exp.required_levels} "
              f"assignee={exp.current_assignee or '-'}")

    print("== Budgets ==")
    for budget in service.store.budgets.all_budgets():
        print(f"{budget.department}/{budget.category}/{budget.month} "
              f"limit={format_cents(budget.limit_cents)} "
              f"reserved={format_cents(budget.reserved_cents)} "
              f"confirmed={format_cents(budget.confirmed_cents)} "
              f"remaining={format_cents(budget.remaining_cents)}")

    print("== Warnings ==")
    warnings = service.budget_warnings()
    if warnings:
        for warning in warnings:
            print(f"{warning.level} {warning.department}/{warning.category}/{warning.month} "
                  f"used={format_cents(warning.used_cents)} "
                  f"utilization={warning.utilization:.0%}")
    else:
        print("none")

    print("== Stats by department ==")
    for group in service.stats_by_department():
        print(f"{group.key} approved={format_cents(group.approved_cents)} "
              f"pending={format_cents(group.pending_cents)} "
              f"rejected={format_cents(group.rejected_cents)}")

    print("== Audit for E002 ==")
    for entry in service.audit_for("E002"):
        print(f"#{entry.seq} {entry.action} by {entry.actor} "
              f"{entry.from_status}->{entry.to_status} level={entry.level}")


if __name__ == "__main__":
    main()
