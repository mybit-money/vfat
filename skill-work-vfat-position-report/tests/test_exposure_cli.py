from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from vfat_report.contracts import AssetExposurePoint
from vfat_report.exposure_cli import main


WALLET = "0x330d2a845d2df4e329034d72719c7c53f9c1f87a"
SICKLE = "0x05a34ca31a38c136b8489d4147112cfc4a92a155"
MANAGER = "0xeaf58788a405f3253814b4559391a22be8616250"


def _payload(start: str, end: str) -> dict:
    return {
        "schemaVersion": "1.0", "wallet": WALLET,
        "period": {"from": start, "to": end},
        "filters": {"chainIds": [999], "protocols": ["nest"], "rewardTokens": []},
        "positions": [{
            "positionId": f"{MANAGER}:1", "chainId": 999, "protocol": "nest",
            "positionType": "nft", "sickleAddress": SICKLE, "tokenId": "1",
            "nftManagerAddress": MANAGER, "positionRootTokenId": f"{MANAGER}:1",
            "metadata": {"protocolType": "nest", "poolAddress": "0x" + "11" * 20, "underlying": []},
        }],
        "activities": [], "capitalPoints": [],
        "source": {"provider": "vfat-mcp", "keep": {"unchanged": True}},
    }


def _point() -> AssetExposurePoint:
    timestamp = datetime(2026, 10, 8, 8, tzinfo=timezone.utc)
    return AssetExposurePoint(
        f"{MANAGER}:1", 999, timestamp, 123, "0x" + "ab" * 32,
        "partial", (), ("position_snapshot_unavailable",),
    )


class ExposureCliTests(unittest.TestCase):
    def test_writes_atomically_preserves_fields_and_records_audit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "input.json"
            original = _payload("2026-10-07T00:00:00Z", "2026-10-08T12:00:00Z")
            path.write_text(json.dumps(original), encoding="utf-8")
            with patch("vfat_report.exposure_cli.collect_exposure_points", return_value=(_point(),)):
                result = main([
                    "--input", str(path), "--output", str(path), "--cache-dir", str(root / "cache"),
                    "--rpc", "https://rpc.invalid", "--now", "2026-10-08T08:00:00Z",
                ])
            self.assertEqual(result, 0)
            output = json.loads(path.read_text(encoding="utf-8"))
            for key in ("schemaVersion", "wallet", "period", "filters", "positions", "activities", "capitalPoints"):
                self.assertEqual(output[key], original[key])
            self.assertEqual(output["source"]["keep"], {"unchanged": True})
            self.assertEqual(output["assetExposurePoints"][0]["blockNumber"], 123)
            audit = output["source"]["assetExposureAudit"]
            self.assertEqual(audit["rpcEndpoints"], ["https://rpc.invalid"])
            self.assertEqual(audit["successfulPositionIds"], [])
            self.assertEqual(audit["unavailableReasons"][f"{MANAGER}:1"], ["position_snapshot_unavailable"])

    def test_history_root_is_loaded_for_collector_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            history = root / "old" / "input.json"
            current = root / "current" / "input.json"
            history.parent.mkdir()
            current.parent.mkdir()
            history.write_text(json.dumps(_payload("2026-10-05T00:00:00Z", "2026-10-07T00:00:00Z")), encoding="utf-8")
            current.write_text(json.dumps(_payload("2026-10-07T00:00:00Z", "2026-10-08T12:00:00Z")), encoding="utf-8")
            seen = {}

            def collect(report_input, state, **kwargs):
                seen["start"] = report_input.start
                return ()

            with patch("vfat_report.exposure_cli.collect_exposure_points", side_effect=collect):
                main([
                    "--input", str(current), "--output", str(current), "--history-root", str(root),
                    "--cache-dir", str(root / "cache"), "--now", "2026-10-08T08:00:00Z",
                ])
            self.assertEqual(seen["start"].isoformat(), "2026-10-05T00:00:00+00:00")

    def test_failure_does_not_partially_overwrite_input(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "input.json"
            original = json.dumps(_payload("2026-10-07T00:00:00Z", "2026-10-08T12:00:00Z"))
            path.write_text(original, encoding="utf-8")
            with patch(
                "vfat_report.exposure_cli.collect_exposure_points", side_effect=RuntimeError("boom")
            ):
                with self.assertRaisesRegex(RuntimeError, "boom"):
                    main(["--input", str(path), "--output", str(path), "--now", "2026-10-08T08:00:00Z"])
            self.assertEqual(path.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main()
