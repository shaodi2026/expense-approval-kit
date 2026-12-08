import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from expense_approval import ExpenseService, ExpenseStatus
from expense_approval.cli import main as cli_main
from expense_approval.store import Store


class StoreTests(unittest.TestCase):
    def test_save_load_roundtrip_preserves_state_and_budget(self):
        svc = ExpenseService(approvers_by_level={1: "manager", 2: "director"})
        svc.set_budget_yuan("sales", "travel", "2026-12", "10000.00")
        svc.create_expense("E1", "alice", "sales", "travel", "4200.00", "2026-12-05", "trip",
                           invoice_no="INV-1", attachments=("t.pdf",))
        svc.submit("E1", "alice")
        svc.approve("E1", "manager")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "store.json"
            svc.store.save(path)
            loaded = ExpenseService(store=Store.load(path))
        exp = loaded.store.get_expense("E1")
        self.assertEqual(exp.status, ExpenseStatus.PENDING)
        self.assertEqual((exp.current_level, exp.current_assignee), (2, "director"))
        budget = loaded.store.budgets.get("sales", "travel", "2026-12")
        self.assertEqual(budget.reserved_cents, 420000)
        self.assertEqual([e.action for e in loaded.audit_for("E1")], ["submit", "approve"])
        # The loaded service can finish the approval and confirm the budget.
        loaded.approve("E1", "director")
        self.assertEqual(budget.confirmed_cents, 420000)


class CliTests(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli_main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "expenses.json")
            code, out, _ = self.run_cli("--db", db, "set-budget", "sales", "meals", "2026-12", "1000.00")
            self.assertEqual(code, 0)
            self.assertIn("budget sales/meals/2026-12 = 1000.00", out)
            code, out, _ = self.run_cli("--db", db, "create", "E1", "--submitter", "alice",
                                        "--department", "sales", "--category", "meals",
                                        "--amount", "120.00", "--date", "2026-12-02",
                                        "--description", "lunch", "--invoice", "INV-1")
            self.assertEqual(code, 0)
            self.assertIn("created E1 status=draft amount=120.00 levels=1", out)
            code, out, _ = self.run_cli("--db", db, "submit", "E1", "--actor", "alice")
            self.assertEqual(code, 0)
            self.assertIn("E1 status=pending level=1/1 assignee=manager", out)
            code, out, _ = self.run_cli("--db", db, "approve", "E1", "--actor", "manager")
            self.assertEqual(code, 0)
            self.assertIn("E1 status=approved", out)
            code, out, _ = self.run_cli("--db", db, "list")
            self.assertEqual(code, 0)
            self.assertIn("E1 approved sales/meals 120.00 by alice", out)
            code, out, _ = self.run_cli("--db", db, "stats")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["totals"]["approved_cents"], 12000)
            code, out, _ = self.run_cli("--db", db, "warnings")
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out), [])

    def test_cli_illegal_action_returns_error_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "expenses.json")
            self.run_cli("--db", db, "create", "E1", "--submitter", "alice",
                         "--department", "sales", "--category", "meals",
                         "--amount", "120.00", "--date", "2026-12-02",
                         "--description", "lunch")
            code, _, err = self.run_cli("--db", db, "approve", "E1", "--actor", "manager")
            self.assertEqual(code, 1)
            self.assertIn("cannot approve from draft", err)


if __name__ == "__main__":
    unittest.main()
