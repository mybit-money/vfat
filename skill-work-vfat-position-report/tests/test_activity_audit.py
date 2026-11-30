from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.test_history_merge import POSITION_ID, _payload
from vfat_report.contracts import load_report_input


class ActivityAuditTests(unittest.TestCase):
    def _audited_payload(self, count: int = 3) -> dict:
        payload = _payload("2026-10-07T00:00:00Z", "2026-10-08T00:00:00Z")
        expected_hashes = ["0x" + f"{index:064x}" for index in range(count)]
        payload["activities"] = [
            {
                "chainId": 999,
                "transactionHash": transaction_hash,
                "timestamp": "2026-10-07T12:00:00Z",
                "actionType": "compounded",
                "sourcePositionIds": [POSITION_ID],
            }
            for transaction_hash in expected_hashes
        ]
        payload["source"]["activityAudit"] = {
            "expectedTransactionKeys": [
                f"999:{transaction_hash}" for transaction_hash in expected_hashes
            ],
            "positionFetches": [
                {
                    "positionId": POSITION_ID,
                    "requestId": "request-1",
                    "asOf": "2026-10-08T00:01:00Z",
                    "rawCount": count,
                    "inWindowCount": count,
                }
            ],
        }
        return payload

    def test_missing_normalized_activity_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "input.json"
            payload = self._audited_payload(200)
            payload["activities"].pop()
            path.write_text(json.dumps(payload), encoding="utf-8")

            with self.assertRaisesRegex(
                ValueError,
                "activity_audit_mismatch.*missing=999:0x",
            ):
                load_report_input(path)

    def test_exact_audit_set_is_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "input.json"
            payload = self._audited_payload()
            path.write_text(json.dumps(payload), encoding="utf-8")

            result = load_report_input(path)

            self.assertEqual(len(result.activities), 3)

    def test_compatible_history_input_is_audited_before_merge(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            current = root / "current" / "input.json"
            history = root / "history" / "input.json"
            current.parent.mkdir()
            history.parent.mkdir()
            current.write_text(json.dumps(self._audited_payload()), encoding="utf-8")
            history_payload = self._audited_payload()
            history_payload["activities"].pop()
            history.write_text(json.dumps(history_payload), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "activity_audit_mismatch"):
                load_report_input(current, history_root=root)



    def test_activity_history_count_regression_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            current = root / "current" / "input.json"
            history = root / "history" / "input.json"
            current.parent.mkdir()
            history.parent.mkdir()
            current.write_text(json.dumps(self._audited_payload(0)), encoding="utf-8")
            history.write_text(json.dumps(self._audited_payload(20)), encoding="utf-8")

            with self.assertRaisesRegex(
                ValueError,
                "activity_history_regressed.*previous=20.*current=0",
            ):
                load_report_input(current, history_root=root)

if __name__ == "__main__":
    unittest.main()
