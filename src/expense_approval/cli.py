"""Command line interface backed by a JSON store file."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .models import ValidationError, WorkflowError, format_cents
from .service import ExpenseService
from .store import Store

DEFAULT_APPROVERS = {1: "manager", 2: "director", 3: "finance"}


def _load(db: str) -> ExpenseService:
    path = Path(db)
    if path.exists():
        return ExpenseService(store=Store.load(path))
    return ExpenseService(approvers_by_level=dict(DEFAULT_APPROVERS))


def _save(service: ExpenseService, db: str) -> None:
    service.store.save(db)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="expense-approval", description="Expense approval toolkit")
    parser.add_argument("--db", default="expenses.json", help="JSON store file")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("set-budget", help="set a monthly department/category budget (yuan)")
    p.add_argument("department")
    p.add_argument("category")
    p.add_argument("month")
    p.add_argument("limit_yuan")

    p = sub.add_parser("create", help="create a draft expense")
    p.add_argument("expense_id")
    p.add_argument("--submitter", required=True)
    p.add_argument("--department", required=True)
    p.add_argument("--category", required=True)
    p.add_argument("--amount", required=True, help="amount in yuan, e.g. 123.45")
    p.add_argument("--date", required=True, dest="expense_date")
    p.add_argument("--description", required=True)
    p.add_argument("--invoice", default="")
    p.add_argument("--attachment", action="append", default=[])

    for name in ("submit", "approve", "withdraw"):
        p = sub.add_parser(name, help=f"{name} an expense")
        p.add_argument("expense_id")
        p.add_argument("--actor", required=True)

    p = sub.add_parser("reject", help="reject a pending expense")
    p.add_argument("expense_id")
    p.add_argument("--actor", required=True)
    p.add_argument("--reason", required=True)

    p = sub.add_parser("transfer", help="transfer a pending expense to another approver")
    p.add_argument("expense_id")
    p.add_argument("--actor", required=True)
    p.add_argument("--to", required=True, dest="new_assignee")

    p = sub.add_parser("list", help="list expenses")
    p.add_argument("--status", default=None)

    sub.add_parser("stats", help="print statistics as JSON")
    sub.add_parser("warnings", help="print budget warnings as JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    service = _load(args.db)
    try:
        if args.command == "set-budget":
            budget = service.set_budget_yuan(args.department, args.category, args.month, args.limit_yuan)
            print(f"budget {budget.department}/{budget.category}/{budget.month} = {format_cents(budget.limit_cents)}")
            _save(service, args.db)
        elif args.command == "create":
            exp = service.create_expense(
                args.expense_id, args.submitter, args.department, args.category,
                args.amount, args.expense_date, args.description,
                invoice_no=args.invoice, attachments=tuple(args.attachment),
            )
            print(f"created {exp.expense_id} status={exp.status.value} amount={format_cents(exp.amount_cents)} levels={exp.required_levels}")
            _save(service, args.db)
        elif args.command == "submit":
            service.submit(args.expense_id, args.actor)
            exp = service.store.get_expense(args.expense_id)
            print(f"{exp.expense_id} status={exp.status.value} level={exp.current_level}/{exp.required_levels} assignee={exp.current_assignee}")
            _save(service, args.db)
        elif args.command == "approve":
            service.approve(args.expense_id, args.actor)
            exp = service.store.get_expense(args.expense_id)
            print(f"{exp.expense_id} status={exp.status.value} level={exp.current_level}/{exp.required_levels} assignee={exp.current_assignee}")
            _save(service, args.db)
        elif args.command == "reject":
            service.reject(args.expense_id, args.actor, args.reason)
            exp = service.store.get_expense(args.expense_id)
            print(f"{exp.expense_id} status={exp.status.value} reason={exp.reject_reason}")
            _save(service, args.db)
        elif args.command == "transfer":
            service.transfer(args.expense_id, args.actor, args.new_assignee)
            exp = service.store.get_expense(args.expense_id)
            print(f"{exp.expense_id} status={exp.status.value} assignee={exp.current_assignee}")
            _save(service, args.db)
        elif args.command == "withdraw":
            service.withdraw(args.expense_id, args.actor)
            exp = service.store.get_expense(args.expense_id)
            print(f"{exp.expense_id} status={exp.status.value}")
            _save(service, args.db)
        elif args.command == "list":
            for exp in service.list_expenses(status=args.status):
                print(f"{exp.expense_id} {exp.status.value} {exp.department}/{exp.category} {format_cents(exp.amount_cents)} by {exp.submitter}")
        elif args.command == "stats":
            payload = {
                "totals": service.totals(),
                "by_department": [g.to_dict() for g in service.stats_by_department()],
                "by_category": [g.to_dict() for g in service.stats_by_category()],
                "by_month": [g.to_dict() for g in service.stats_by_month()],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        elif args.command == "warnings":
            print(json.dumps([w.to_dict() for w in service.budget_warnings()], ensure_ascii=False, indent=2))
    except (ValidationError, WorkflowError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
