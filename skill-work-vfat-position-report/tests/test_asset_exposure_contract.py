from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from vfat_report.contracts import (
    AssetExposureAsset,
    AssetExposureComponent,
    AssetExposureDay,
    AssetExposurePoint,
    Diagnostics,
    Report,
    load_report_input,
    write_report_json,
)


TOKEN = "0x" + "ab" * 20
BLOCK_HASH = "0x" + "cd" * 32
WALLET = "0x330d2a845d2df4e329034d72719c7c53f9c1f87a"
SICKLE = "0x05a34ca31a38c136b8489d4147112cfc4a92a155"


def _payload(component: dict | None = None) -> dict:
    return {
        "schemaVersion": "1.0",
        "wallet": WALLET,
        "period": {"from": "2026-10-07T00:00:00Z", "to": "2026-10-08T12:00:00Z"},
        "filters": {"chainIds": [999], "protocols": ["nest"], "rewardTokens": []},
        "positions": [{
            "positionId": "manager:1", "chainId": 999, "protocol": "nest",
            "positionType": "nft", "sickleAddress": SICKLE,
        }],
        "activities": [],
        "capitalPoints": [],
        "assetExposurePoints": [] if component is None else [{
            "positionId": "manager:1", "chainId": 999,
            "timestamp": "2026-10-07T23:59:59Z", "blockNumber": 123,
            "blockHash": BLOCK_HASH, "status": "complete", "components": [component],
        }],
        "source": {"provider": "vfat-mcp"},
    }


def _component(**overrides: object) -> dict:
    value = {
        "tokenAddress": TOKEN.upper().replace("0X", "0x"), "symbol": "WHYPE",
        "decimals": 18, "principalRawAmount": "100", "feeRawAmount": "5",
        "rawAmount": "105", "amountQualifier": "exact",
    }
    value.update(overrides)
    return value


def _load(payload: dict):
    with tempfile.TemporaryDirectory() as temporary_directory:
        path = Path(temporary_directory) / "input.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return load_report_input(path)


class AssetExposureInputContractTests(unittest.TestCase):
    def test_exact_component_is_normalized(self) -> None:
        actual = _load(_payload(_component()))
        component = actual.asset_exposure_points[0].components[0]
        self.assertEqual(component.token_address, TOKEN)
        self.assertEqual(component.principal_raw_amount, 100)
        self.assertEqual(component.fee_raw_amount, 5)
        self.assertEqual(component.raw_amount, 105)
        self.assertEqual(component.amount_qualifier, "exact")

    def test_lower_bound_allows_unknown_fee_and_requires_principal_total(self) -> None:
        payload = _payload(_component(
            feeRawAmount=None, rawAmount="100", amountQualifier="lower_bound"
        ))
        payload["assetExposurePoints"][0]["status"] = "partial"
        actual = _load(payload)
        component = actual.asset_exposure_points[0].components[0]
        self.assertIsNone(component.fee_raw_amount)
        self.assertEqual(component.raw_amount, component.principal_raw_amount)

    def test_invalid_raw_integer_is_rejected(self) -> None:
        for invalid in ("1.5", "-1", 1):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "non-negative decimal integer string"):
                    _load(_payload(_component(rawAmount=invalid)))

    def test_exact_component_requires_fee_and_matching_total(self) -> None:
        with self.assertRaisesRegex(ValueError, "exact component"):
            _load(_payload(_component(feeRawAmount=None, rawAmount="100")))
        with self.assertRaisesRegex(ValueError, "rawAmount"):
            _load(_payload(_component(rawAmount="106")))

    def test_conflicting_token_metadata_is_rejected(self) -> None:
        payload = _payload(_component())
        duplicate = json.loads(json.dumps(payload["assetExposurePoints"][0]))
        duplicate["positionId"] = "manager:2"
        duplicate["components"][0]["decimals"] = 6
        payload["assetExposurePoints"].append(duplicate)
        with self.assertRaisesRegex(ValueError, "asset_metadata_mismatch"):
            _load(payload)

    def test_legacy_input_omits_asset_exposure_points(self) -> None:
        payload = _payload()
        payload.pop("assetExposurePoints")
        self.assertEqual(_load(payload).asset_exposure_points, ())


class AssetExposureOutputContractTests(unittest.TestCase):
    def test_report_serialization_is_deterministic(self) -> None:
        component = AssetExposureComponent(TOKEN, "WHYPE", 18, 100, 5, 105, "exact")
        point = AssetExposurePoint(
            "manager:1", 999, datetime(2026, 10, 7, 23, 59, 59, tzinfo=timezone.utc),
            123, BLOCK_HASH, "complete", (component,),
        )
        asset = AssetExposureAsset(
            999, TOKEN, "WHYPE", 18, 105, Decimal("0.000000000000000105"),
            "exact", Decimal("42"), Decimal("0.000000000000004410"), ("manager:1",),
        )
        day = AssetExposureDay(
            datetime(2026, 10, 7, tzinfo=timezone.utc).date(), "complete", point.timestamp,
            (asset,), Decimal("0.000000000000004410"), "exact",
        )
        report = Report(
            "1.0", datetime(2026, 10, 8, tzinfo=timezone.utc), {}, (), (),
            Diagnostics((), (), ()), (day,),
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            first = Path(temporary_directory) / "first.json"
            second = Path(temporary_directory) / "second.json"
            write_report_json(report, first)
            write_report_json(replace(report), second)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            output = json.loads(first.read_text(encoding="utf-8"))
            self.assertEqual(output["asset_exposure_days"][0]["assets"][0]["raw_amount"], 105)


if __name__ == "__main__":
    unittest.main()
