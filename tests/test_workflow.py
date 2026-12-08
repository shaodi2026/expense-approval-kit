import unittest

from expense_approval import ExpenseService, ExpenseStatus, WorkflowError


def make_service():
    return ExpenseService(approvers_by_level={1: "manager", 2: "director", 3: "finance"})


def submitted(svc, eid="E1", amount="100.00", category="meals", attachments=()):
    svc.create_expense(eid, "alice", "sales", category, amount, "2026-12-01", "item",
                       attachments=attachments)
    svc.submit(eid, "alice")
    return svc.store.get_expense(eid)


class WorkflowTests(unittest.TestCase):
    def test_single_level_approval(self):
        svc = make_service()
        exp = submitted(svc)
        self.assertEqual(exp.status, ExpenseStatus.PENDING)
        self.assertEqual(exp.current_assignee, "manager")
        svc.approve("E1", "manager")
        self.assertEqual(exp.status, ExpenseStatus.APPROVED)

    def test_multi_level_approval_advances_assignee(self):
        svc = make_service()
        exp = submitted(svc, amount="4200.00", category="travel", attachments=("t.pdf",))
        svc.approve("E1", "manager")
        self.assertEqual(exp.status, ExpenseStatus.PENDING)
        self.assertEqual((exp.current_level, exp.current_assignee), (2, "director"))
        svc.approve("E1", "director")
        self.assertEqual(exp.status, ExpenseStatus.APPROVED)

    def test_illegal_transitions_leave_state_unchanged(self):
        svc = make_service()
        svc.create_expense("E1", "alice", "sales", "meals", "100.00", "2026-12-01", "item")
        exp = svc.store.get_expense("E1")
        for action in (lambda: svc.approve("E1", "manager"),
                       lambda: svc.reject("E1", "manager", "no"),
                       lambda: svc.transfer("E1", "manager", "director")):
            with self.assertRaises(WorkflowError):
                action()
            self.assertEqual(exp.status, ExpenseStatus.DRAFT)
            self.assertEqual(exp.current_level, 0)
        svc.submit("E1", "alice")
        svc.approve("E1", "manager")
        for action in (lambda: svc.submit("E1", "alice"),
                       lambda: svc.approve("E1", "manager"),
                       lambda: svc.withdraw("E1", "alice"),
                       lambda: svc.reject("E1", "manager", "late")):
            with self.assertRaises(WorkflowError):
                action()
            self.assertEqual(exp.status, ExpenseStatus.APPROVED)

    def test_wrong_approver_and_self_approval_rejected(self):
        svc = make_service()
        exp = submitted(svc)
        with self.assertRaises(WorkflowError):
            svc.approve("E1", "director")  # not the level-1 assignee
        with self.assertRaises(WorkflowError):
            svc.approve("E1", "alice")  # submitter
        self.assertEqual(exp.status, ExpenseStatus.PENDING)
        self.assertEqual(exp.current_level, 1)

    def test_submit_and_withdraw_only_by_submitter(self):
        svc = make_service()
        svc.create_expense("E1", "alice", "sales", "meals", "100.00", "2026-12-01", "item")
        with self.assertRaises(WorkflowError):
            svc.submit("E1", "bob")
        svc.submit("E1", "alice")
        with self.assertRaises(WorkflowError):
            svc.withdraw("E1", "bob")
        svc.withdraw("E1", "alice")
        self.assertEqual(svc.store.get_expense("E1").status, ExpenseStatus.WITHDRAWN)

    def test_withdraw_from_draft(self):
        svc = make_service()
        svc.create_expense("E1", "alice", "sales", "meals", "100.00", "2026-12-01", "item")
        svc.withdraw("E1", "alice")
        self.assertEqual(svc.store.get_expense("E1").status, ExpenseStatus.WITHDRAWN)

    def test_reject_requires_reason_and_records_it(self):
        svc = make_service()
        exp = submitted(svc)
        with self.assertRaises(WorkflowError):
            svc.reject("E1", "manager", "  ")
        self.assertEqual(exp.status, ExpenseStatus.PENDING)
        svc.reject("E1", "manager", "missing receipt")
        self.assertEqual(exp.status, ExpenseStatus.REJECTED)
        self.assertEqual(exp.reject_reason, "missing receipt")

    def test_transfer_keeps_level_and_changes_assignee(self):
        svc = make_service()
        exp = submitted(svc)
        with self.assertRaises(WorkflowError):
            svc.transfer("E1", "manager", "alice")  # to submitter
        with self.assertRaises(WorkflowError):
            svc.transfer("E1", "manager", "manager")  # same assignee
        svc.transfer("E1", "manager", "deputy")
        self.assertEqual((exp.status, exp.current_level, exp.current_assignee),
                         (ExpenseStatus.PENDING, 1, "deputy"))
        with self.assertRaises(WorkflowError):
            svc.approve("E1", "manager")  # old assignee no longer holds it
        svc.approve("E1", "deputy")
        self.assertEqual(exp.status, ExpenseStatus.APPROVED)

    def test_audit_log_records_every_step(self):
        svc = make_service()
        submitted(svc, amount="4200.00", category="travel", attachments=("t.pdf",))
        svc.transfer("E1", "manager", "deputy")
        svc.approve("E1", "deputy")
        svc.approve("E1", "director")
        entries = svc.audit_for("E1")
        self.assertEqual([e.action for e in entries], ["submit", "transfer", "approve", "approve"])
        self.assertEqual([e.seq for e in entries], [1, 2, 3, 4])
        self.assertEqual(entries[-1].to_status, "approved")

    def test_unassigned_level_allows_named_non_submitter(self):
        svc = ExpenseService()  # no approvers configured
        svc.create_expense("E1", "alice", "sales", "meals", "100.00", "2026-12-01", "item")
        svc.submit("E1", "alice")
        with self.assertRaises(WorkflowError):
            svc.approve("E1", "alice")
        svc.approve("E1", "any-lead")
        self.assertEqual(svc.store.get_expense("E1").status, ExpenseStatus.APPROVED)


if __name__ == "__main__":
    unittest.main()
