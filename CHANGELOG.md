# Changelog

## 0.1.0 - 2026-12-09

- Initial release.
- Expense submission with amount validation (integer cents), category checks,
  invoice de-duplication, and configurable attachment rules.
- Multi-level approval state machine driven by amount thresholds, with
  reject, transfer, and withdraw branches plus an audit log.
- Department/category monthly budgets: reserve on submit, confirm on final
  approval, release on reject or withdraw.
- Statistics by department, category, and month, with budget utilization
  warnings.
- JSON persistence and a command line interface.
- Randomized tests against independent brute-force references.
