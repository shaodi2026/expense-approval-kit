"""Randomized tests against independent brute-force references.

Reference 1 (budget + stats): after a random sequence of valid and
invalid operations, recompute every budget's reserved/confirmed amounts
and every group statistic by scanning the expense list from scratch.

Reference 2 (state machine): a small independent transition table
predicts, for each random action, whether it must succeed and what the
resulting (status, level) must be. Illegal actions must raise and
leave the expense unchanged.
"""
import random
import unittest

from expense_approval import (
    BudgetExceededError,
    ExpenseService,
    ExpenseStatus,
    ValidationError,
    WorkflowError,
)

SEED = 20261209
APPROVERS = {1: "manager", 2: "director", 3: "finance"}
DEPTS = ["sales", "ops"]
CATS = ["meals", "travel", "office"]
MONTH = "2026-12"


def brute_force_budgets(expenses):
    """{(dept, cat, month): (reserved, confirmed)} recomputed from expenses."""
    result = {}
    for exp in expenses:
        key = (exp.department, exp.category, exp.month)
        reserved, confirmed = result.get(key, (0, 0))
        if exp.status == ExpenseStatus.PENDING:
            reserved += exp.amount_cents
        elif exp.status == ExpenseStatus.APPROVED:
            confirmed += exp.amount_cents
        result[key] = (reserved, confirmed)
    return result


def brute_force_group(expenses, key_fn):
    result = {}
    for exp in expenses:
        bucket = result.setdefault(key_fn(exp), {"approved": 0, "pending": 0, "rejected": 0,
                                                  "withdrawn": 0, "draft": 0, "count": 0})
        bucket[exp.status.value] += exp.amount_cents
        bucket["count"] += 1
    return result


class RandomBudgetStatsTests(unittest.TestCase):
    def test_random_operations_match_brute_force(self):
        rng = random.Random(SEED)
        svc = ExpenseService(approvers_by_level=dict(APPROVERS))
        for dept in DEPTS:
            for cat in CATS:
                svc.set_budget_cents(dept, cat, MONTH, rng.choice([200_000, 500_000, 1_000_000]))

        ids = []
        for i in range(60):
            eid = f"R{i:03d}"
            dept = rng.choice(DEPTS)
            cat = rng.choice(CATS)
            cents = rng.choice([5_000, 12_345, 80_000, 250_000, 600_000])
            amount = f"{cents // 100}.{cents % 100:02d}"
            svc.create_expense(eid, f"user{i % 5}", dept, cat, amount,
                               f"2026-12-{rng.randint(1, 28):02d}", "item",
                               invoice_no=f"INV-{i}", attachments=("a.pdf",))
            ids.append(eid)

        for _ in range(300):
            eid = rng.choice(ids)
            exp = svc.store.get_expense(eid)
            action = rng.choice(["submit", "approve", "reject", "transfer", "withdraw"])
            try:
                if action == "submit":
                    svc.submit(eid, exp.submitter)
                elif action == "approve":
                    svc.approve(eid, exp.current_assignee or "manager")
                elif action == "reject":
                    svc.reject(eid, exp.current_assignee or "manager", "reason")
                elif action == "transfer":
                    svc.transfer(eid, exp.current_assignee or "manager", "deputy")
                else:
                    svc.withdraw(eid, exp.submitter)
            except (WorkflowError, BudgetExceededError, ValidationError):
                pass  # illegal/blocked actions are part of the random walk

        expenses = svc.store.all_expenses()
        expected = brute_force_budgets(expenses)
        for budget in svc.store.budgets.all_budgets():
            key = (budget.department, budget.category, budget.month)
            exp_reserved, exp_confirmed = expected.get(key, (0, 0))
            self.assertEqual(budget.reserved_cents, exp_reserved, key)
            self.assertEqual(budget.confirmed_cents, exp_confirmed, key)
            self.assertLessEqual(budget.used_cents, budget.limit_cents, key)

        for groups, key_fn in ((svc.stats_by_department(), lambda e: e.department),
                               (svc.stats_by_category(), lambda e: e.category),
                               (svc.stats_by_month(), lambda e: e.month)):
            reference = brute_force_group(expenses, key_fn)
            self.assertEqual({g.key for g in groups}, set(reference))
            for group in groups:
                ref = reference[group.key]
                self.assertEqual(group.approved_cents, ref["approved"])
                self.assertEqual(group.pending_cents, ref["pending"])
                self.assertEqual(group.rejected_cents, ref["rejected"])
                self.assertEqual(group.withdrawn_cents, ref["withdrawn"])
                self.assertEqual(group.draft_cents, ref["draft"])
                self.assertEqual(group.count, ref["count"])
                self.assertEqual(group.submitted_cents, ref["approved"] + ref["pending"])

        # Warnings must match a direct scan of the budgets.
        expected_warnings = {
            (b.department, b.category)
            for b in svc.store.budgets.all_budgets()
            if b.utilization >= svc.config.warning_ratio
        }
        actual_warnings = {(w.department, w.category) for w in svc.budget_warnings()}
        self.assertEqual(actual_warnings, expected_warnings)


# Independent state-machine reference: (status, action) -> allowed?
LEGAL = {
    ("draft", "submit"), ("draft", "withdraw"),
    ("pending", "approve"), ("pending", "reject"),
    ("pending", "transfer"), ("pending", "withdraw"),
}


def reference_next(status, level, required, action):
    """Return (status, level) after a legal action, else None."""
    if (status, action) not in LEGAL:
        return None
    if action == "submit":
        return ("pending", 1)
    if action == "approve":
        return ("approved", level) if level >= required else ("pending", level + 1)
    if action == "reject":
        return ("rejected", level)
    if action == "transfer":
        return ("pending", level)
    if action == "withdraw":
        return ("withdrawn", level)
    return None


class RandomStateMachineTests(unittest.TestCase):
    def test_random_actions_match_reference_table(self):
        rng = random.Random(SEED + 1)
        svc = ExpenseService(approvers_by_level=dict(APPROVERS))
        amounts = {"E1": "100.00", "E2": "900.00", "E3": "9000.00"}  # 1, 2, 3 levels
        for eid, amount in amounts.items():
            svc.create_expense(eid, "alice", "sales", "meals", amount, "2026-12-01", "item",
                               attachments=("a.pdf",))

        for _ in range(400):
            eid = rng.choice(list(amounts))
            exp = svc.store.get_expense(eid)
            action = rng.choice(["submit", "approve", "reject", "transfer", "withdraw"])
            before = (exp.status.value, exp.current_level, exp.current_assignee)
            expected = reference_next(exp.status.value, exp.current_level,
                                      exp.required_levels, action)
            try:
                if action == "submit":
                    svc.submit(eid, "alice")
                elif action == "approve":
                    svc.approve(eid, exp.current_assignee)
                elif action == "reject":
                    svc.reject(eid, exp.current_assignee, "reason")
                elif action == "transfer":
                    svc.transfer(eid, exp.current_assignee, "deputy")
                else:
                    svc.withdraw(eid, "alice")
            except (WorkflowError, BudgetExceededError):
                # Illegal action: reference must agree, and state is unchanged.
                self.assertIsNone(expected, f"{action} from {before} should be legal")
                self.assertEqual((exp.status.value, exp.current_level, exp.current_assignee), before)
            else:
                self.assertIsNotNone(expected, f"{action} from {before} should be illegal")
                self.assertEqual((exp.status.value, exp.current_level), expected)
                if action == "transfer":
                    self.assertEqual(exp.current_assignee, "deputy")

        # Audit sequence numbers are contiguous starting at 1.
        seqs = [e.seq for e in svc.store.workflow.audit]
        self.assertEqual(seqs, list(range(1, len(seqs) + 1)))


if __name__ == "__main__":
    unittest.main()
