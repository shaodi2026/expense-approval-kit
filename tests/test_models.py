import unittest
from decimal import Decimal

from expense_approval import ApprovalConfig, ExpenseService, ValidationError, format_cents, parse_amount_to_cents
from expense_approval.models import Expense


def make_service():
    return ExpenseService(approvers_by_level={1: "manager", 2: "director", 3: "finance"})


class MoneyTests(unittest.TestCase):
    def test_parse_amount(self):
        self.assertEqual(parse_amount_to_cents("123.45"), 12345)
        self.assertEqual(parse_amount_to_cents("10"), 1000)
        self.assertEqual(parse_amount_to_cents(7), 700)
        self.assertEqual(parse_amount_to_cents(Decimal("0.01")), 1)

    def test_parse_rejects_bad_amounts(self):
        for bad in ("0", "0.00", "-1.00", "1.234", "abc", ""):
            with self.assertRaises(ValidationError, msg=bad):
                parse_amount_to_cents(bad)
        with self.assertRaises(ValidationError):
            parse_amount_to_cents(1.5)  # float rejected

    def test_format_cents(self):
        self.assertEqual(format_cents(12345), "123.45")
        self.assertEqual(format_cents(5), "0.05")
        self.assertEqual(format_cents(-250), "-2.50")


class ValidationTests(unittest.TestCase):
    def test_create_ok_sets_levels_by_threshold(self):
        svc = make_service()
        small = svc.create_expense("E1", "alice", "sales", "meals", "500.00", "2026-12-01", "lunch")
        self.assertEqual(small.required_levels, 1)
        medium = svc.create_expense("E2", "alice", "sales", "meals", "500.01", "2026-12-01", "lunch",
                                    attachments=("r.pdf",))
        self.assertEqual(medium.required_levels, 2)
        large = svc.create_expense("E3", "alice", "sales", "travel", "5000.01", "2026-12-01", "trip",
                                   attachments=("t.pdf",))
        self.assertEqual(large.required_levels, 3)

    def test_bad_category_rejected(self):
        svc = make_service()
        with self.assertRaises(ValidationError):
            svc.create_expense("E1", "alice", "sales", "crypto", "10.00", "2026-12-01", "x")

    def test_nonpositive_and_bad_date_rejected(self):
        svc = make_service()
        with self.assertRaises(ValidationError):
            svc.create_expense("E1", "alice", "sales", "meals", "0.00", "2026-12-01", "x")
        with self.assertRaises(ValidationError):
            svc.create_expense("E2", "alice", "sales", "meals", "10.00", "2026-13-01", "x")
        with self.assertRaises(ValidationError):
            svc.create_expense("E3", "alice", "sales", "meals", "10.00", "01/12/2026", "x")

    def test_attachment_rules(self):
        svc = make_service()
        # travel always needs an attachment
        with self.assertRaises(ValidationError):
            svc.create_expense("E1", "alice", "sales", "travel", "10.00", "2026-12-01", "trip")
        # meals under 1000 yuan needs none, at/above threshold needs one
        svc.create_expense("E2", "alice", "sales", "meals", "999.99", "2026-12-01", "meal")
        with self.assertRaises(ValidationError):
            svc.create_expense("E3", "alice", "sales", "meals", "1000.00", "2026-12-01", "meal")

    def test_attachment_rule_configurable(self):
        cfg = ApprovalConfig(attachment_required_categories=frozenset(), attachment_threshold_cents=None)
        svc = ExpenseService(config=cfg)
        exp = svc.create_expense("E1", "alice", "sales", "travel", "9999.00", "2026-12-01", "trip")
        self.assertEqual(exp.required_levels, 3)

    def test_duplicate_invoice_blocked_then_freed_after_reject(self):
        svc = make_service()
        svc.create_expense("E1", "alice", "sales", "meals", "10.00", "2026-12-01", "a", invoice_no="INV-9")
        with self.assertRaises(ValidationError):
            svc.create_expense("E2", "bob", "sales", "meals", "20.00", "2026-12-01", "b", invoice_no="INV-9")
        svc.submit("E1", "alice")
        svc.reject("E1", "manager", "bad scan")
        reused = svc.create_expense("E2", "bob", "sales", "meals", "20.00", "2026-12-01", "b", invoice_no="INV-9")
        self.assertEqual(reused.invoice_no, "INV-9")

    def test_duplicate_expense_id_and_bad_invoice_format(self):
        svc = make_service()
        svc.create_expense("E1", "alice", "sales", "meals", "10.00", "2026-12-01", "a")
        with self.assertRaises(ValidationError):
            svc.create_expense("E1", "alice", "sales", "meals", "10.00", "2026-12-01", "a")
        with self.assertRaises(ValidationError):
            svc.create_expense("E2", "alice", "sales", "meals", "10.00", "2026-12-01", "a", invoice_no="bad invoice!")

    def test_config_validation(self):
        with self.assertRaises(ValidationError):
            ApprovalConfig(thresholds_cents=((100, 2), (50, 1)))
        with self.assertRaises(ValidationError):
            ApprovalConfig(warning_ratio=0)
        with self.assertRaises(ValidationError):
            ApprovalConfig(attachment_required_categories=frozenset({"nope"}))

    def test_expense_dict_roundtrip(self):
        exp = Expense("E1", "alice", "sales", "meals", 1234, "2026-12-01", "lunch",
                      invoice_no="INV-1", attachments=("a.pdf",))
        self.assertEqual(Expense.from_dict(exp.to_dict()).to_dict(), exp.to_dict())


if __name__ == "__main__":
    unittest.main()
