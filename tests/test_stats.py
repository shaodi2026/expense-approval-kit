import unittest

from expense_approval import ExpenseService


def build_service():
    svc = ExpenseService(approvers_by_level={1: "manager", 2: "director", 3: "finance"})
    svc.set_budget_yuan("sales", "travel", "2026-12", "10000.00")
    svc.set_budget_yuan("sales", "meals", "2026-12", "2000.00")
    svc.set_budget_yuan("ops", "office", "2026-12", "1000.00")
    svc.create_expense("E1", "alice", "sales", "meals", "320.50", "2026-12-03", "lunch")
    svc.submit("E1", "alice")
    svc.approve("E1", "manager")
    svc.create_expense("E2", "bob", "sales", "travel", "4200.00", "2026-12-05", "trip",
                       attachments=("t.pdf",))
    svc.submit("E2", "bob")
    svc.approve("E2", "manager")
    svc.approve("E2", "director")
    svc.create_expense("E3", "carol", "ops", "office", "850.00", "2026-12-06", "paper",
                       attachments=("q.pdf",))
    svc.submit("E3", "carol")
    svc.reject("E3", "manager", "no comparison")
    svc.create_expense("E4", "alice", "sales", "travel", "3900.00", "2026-12-08", "conf",
                       attachments=("a.pdf",))
    svc.submit("E4", "alice")
    svc.create_expense("E5", "dave", "ops", "office", "100.00", "2026-11-20", "pens")
    return svc


class StatsTests(unittest.TestCase):
    def test_by_department(self):
        svc = build_service()
        groups = {g.key: g for g in svc.stats_by_department()}
        self.assertEqual(groups["sales"].approved_cents, 32050 + 420000)
        self.assertEqual(groups["sales"].pending_cents, 390000)
        self.assertEqual(groups["sales"].submitted_cents, 32050 + 420000 + 390000)
        self.assertEqual(groups["ops"].rejected_cents, 85000)
        self.assertEqual(groups["ops"].draft_cents, 10000)
        self.assertEqual(groups["ops"].count, 2)

    def test_by_category_and_month(self):
        svc = build_service()
        cats = {g.key: g for g in svc.stats_by_category()}
        self.assertEqual(cats["travel"].approved_cents, 420000)
        self.assertEqual(cats["travel"].pending_cents, 390000)
        months = {g.key: g for g in svc.stats_by_month()}
        self.assertEqual(months["2026-12"].count, 4)
        self.assertEqual(months["2026-11"].draft_cents, 10000)

    def test_totals(self):
        svc = build_service()
        totals = svc.totals()
        self.assertEqual(totals["count"], 5)
        self.assertEqual(totals["approved_cents"], 452050)
        self.assertEqual(totals["pending_cents"], 390000)
        self.assertEqual(totals["counts_by_status"],
                         {"approved": 2, "draft": 1, "pending": 1, "rejected": 1})

    def test_warnings_at_threshold(self):
        svc = build_service()
        warnings = svc.budget_warnings()
        # sales/travel used 8100/10000 = 81% -> warning; others below 80%
        self.assertEqual(len(warnings), 1)
        self.assertEqual((warnings[0].department, warnings[0].category, warnings[0].level),
                         ("sales", "travel", "warning"))
        self.assertAlmostEqual(warnings[0].utilization, 0.81)

    def test_exceeded_warning_after_budget_cut(self):
        svc = build_service()
        svc.set_budget_yuan("sales", "travel", "2026-12", "5000.00")  # used 8100 > limit
        warnings = {(w.department, w.category): w for w in svc.budget_warnings()}
        self.assertEqual(warnings[("sales", "travel")].level, "exceeded")

    def test_no_warnings_when_under_threshold(self):
        svc = ExpenseService()
        svc.set_budget_yuan("ops", "office", "2026-12", "1000.00")
        svc.create_expense("E1", "a", "ops", "office", "100.00", "2026-12-01", "pens")
        svc.submit("E1", "a")
        self.assertEqual(svc.budget_warnings(), [])


if __name__ == "__main__":
    unittest.main()
