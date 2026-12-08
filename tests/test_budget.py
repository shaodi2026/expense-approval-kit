import unittest

from expense_approval import BudgetExceededError, ExpenseService, ExpenseStatus, ValidationError


def make_service():
    svc = ExpenseService(approvers_by_level={1: "manager", 2: "director", 3: "finance"})
    svc.set_budget_yuan("sales", "meals", "2026-12", "1000.00")
    return svc


class BudgetTests(unittest.TestCase):
    def test_submit_reserves_approve_confirms(self):
        svc = make_service()
        svc.create_expense("E1", "alice", "sales", "meals", "300.00", "2026-12-02", "lunch")
        budget = svc.store.budgets.get("sales", "meals", "2026-12")
        self.assertEqual((budget.reserved_cents, budget.confirmed_cents), (0, 0))
        svc.submit("E1", "alice")
        self.assertEqual((budget.reserved_cents, budget.confirmed_cents), (30000, 0))
        svc.approve("E1", "manager")
        self.assertEqual((budget.reserved_cents, budget.confirmed_cents), (0, 30000))
        self.assertEqual(budget.remaining_cents, 70000)

    def test_intermediate_approve_keeps_reservation(self):
        svc = make_service()
        svc.set_budget_yuan("sales", "travel", "2026-12", "10000.00")
        svc.create_expense("E1", "alice", "sales", "travel", "4200.00", "2026-12-02", "trip",
                           attachments=("t.pdf",))
        svc.submit("E1", "alice")
        svc.approve("E1", "manager")  # level 1 of 2
        budget = svc.store.budgets.get("sales", "travel", "2026-12")
        self.assertEqual((budget.reserved_cents, budget.confirmed_cents), (420000, 0))
        svc.approve("E1", "director")
        self.assertEqual((budget.reserved_cents, budget.confirmed_cents), (0, 420000))

    def test_reject_and_withdraw_release_reservation(self):
        svc = make_service()
        svc.create_expense("E1", "alice", "sales", "meals", "300.00", "2026-12-02", "lunch")
        svc.submit("E1", "alice")
        svc.reject("E1", "manager", "no")
        budget = svc.store.budgets.get("sales", "meals", "2026-12")
        self.assertEqual((budget.reserved_cents, budget.confirmed_cents), (0, 0))
        svc.create_expense("E2", "alice", "sales", "meals", "200.00", "2026-12-03", "lunch")
        svc.submit("E2", "alice")
        svc.withdraw("E2", "alice")
        self.assertEqual((budget.reserved_cents, budget.confirmed_cents), (0, 0))

    def test_over_budget_submit_fails_and_stays_draft(self):
        svc = make_service()
        svc.create_expense("E1", "alice", "sales", "meals", "800.00", "2026-12-02", "lunch",
                           attachments=("r.pdf",))
        svc.submit("E1", "alice")
        svc.create_expense("E2", "bob", "sales", "meals", "300.00", "2026-12-03", "lunch")
        with self.assertRaises(BudgetExceededError):
            svc.submit("E2", "bob")
        exp = svc.store.get_expense("E2")
        self.assertEqual(exp.status, ExpenseStatus.DRAFT)
        budget = svc.store.budgets.get("sales", "meals", "2026-12")
        self.assertEqual(budget.reserved_cents, 80000)  # unchanged

    def test_exact_budget_boundary_is_allowed(self):
        svc = make_service()
        svc.create_expense("E1", "alice", "sales", "meals", "1000.00", "2026-12-02", "banquet",
                           attachments=("r.pdf",))
        svc.submit("E1", "alice")  # used == limit is allowed
        svc.approve("E1", "manager")
        budget = svc.store.budgets.get("sales", "meals", "2026-12")
        self.assertEqual(budget.remaining_cents, 0)

    def test_no_budget_configured_allows_submission(self):
        svc = make_service()
        svc.create_expense("E1", "alice", "ops", "office", "500.00", "2026-12-02", "paper")
        svc.submit("E1", "alice")
        svc.approve("E1", "manager")
        self.assertIsNone(svc.store.budgets.get("ops", "office", "2026-12"))

    def test_budget_is_scoped_by_month(self):
        svc = make_service()
        svc.create_expense("E1", "alice", "sales", "meals", "900.00", "2026-11-02", "lunch",
                           attachments=("r.pdf",))
        svc.submit("E1", "alice")  # November has no budget: allowed
        budget = svc.store.budgets.get("sales", "meals", "2026-12")
        self.assertEqual(budget.used_cents, 0)

    def test_set_budget_validation_and_update(self):
        svc = make_service()
        with self.assertRaises(ValidationError):
            svc.set_budget_cents("sales", "meals", "2026-13", 100)
        with self.assertRaises(ValidationError):
            svc.set_budget_cents("sales", "nope", "2026-12", 100)
        with self.assertRaises(ValidationError):
            svc.set_budget_cents("sales", "meals", "2026-12", -1)
        svc.set_budget_yuan("sales", "meals", "2026-12", "1500.00")
        self.assertEqual(svc.store.budgets.get("sales", "meals", "2026-12").limit_cents, 150000)


if __name__ == "__main__":
    unittest.main()
