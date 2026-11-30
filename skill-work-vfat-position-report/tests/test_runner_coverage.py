from __future__ import annotations

import unittest
from datetime import datetime, timezone

from vfat_report.contracts import ActivityInput, NormalizedTransaction
from vfat_report.runner import _assert_transaction_coverage


class RunnerCoverageTests(unittest.TestCase):
    def test_missing_report_transaction_fails_closed(self) -> None:
        activity = ActivityInput(
            999,
            "0x" + "ab" * 32,
            datetime(2026, 10, 7, tzinfo=timezone.utc),
            "compound",
        )

        with self.assertRaisesRegex(RuntimeError, "report_transaction_mismatch.*missing=999:0x"):
            _assert_transaction_coverage((activity,), ())

    def test_exact_transaction_set_is_accepted(self) -> None:
        transaction_hash = "0x" + "cd" * 32
        timestamp = datetime(2026, 10, 7, tzinfo=timezone.utc)
        activity = ActivityInput(999, transaction_hash, timestamp, "compound")
        transaction = NormalizedTransaction(999, transaction_hash, timestamp, "compound")

        _assert_transaction_coverage((activity,), (transaction,))


if __name__ == "__main__":
    unittest.main()
