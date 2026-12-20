import concurrent.futures
import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jsonschema

from tools.hotspot_traffic_guard import (
    BEIJING_TZ,
    EVALUATOR_ROLE,
    HOTSPOT_CIRCUIT_OPEN_CONTROL_HEARTBEAT_MAX_BYTES,
    HOTSPOT_DAILY_CAP_BYTES,
    HOTSPOT_MAX_TASK_PAYLOAD_BYTES,
    HOTSPOT_VETO_OVERRIDES_SSID,
    HOTSPOT_WARN_80PCT_BYTES,
    LEGACY_CANDIDATE_DRAFT_MIB_CAP_BYTES,
    HotspotBudgetTracker,
    NetworkProbeSnapshot,
    beijing_accounting_day,
    evaluate_encrypted_backup_321_contract,
    evaluate_hotspot_guard,
    matches_ssid_allowlist,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _valid_unmetered_wifi_probe(ssid: str = "SXHZJF-5G") -> NetworkProbeSnapshot:
    return NetworkProbeSnapshot(
        is_wired_ethernet=False,
        adapter_description="Intel(R) Wi-Fi 6E AX211 160MHz",
        ssid=ssid,
        bssid="aa:bb:cc:11:22:33",
        gateway_ip="192.168.10.1",
        os_cost_type="Unrestricted",
        risk_telemetry_complete=True,
    )


def _valid_unmetered_wired_probe() -> NetworkProbeSnapshot:
    return NetworkProbeSnapshot(
        is_wired_ethernet=True,
        adapter_description="Intel(R) Ethernet Controller I225-V",
        ssid="",
        gateway_ip="192.168.10.1",
        os_cost_type="Unrestricted",
        risk_telemetry_complete=True,
    )


def _valid_hotspot_probe(ssid: str = "My5GHotspot") -> NetworkProbeSnapshot:
    return NetworkProbeSnapshot(
        is_wired_ethernet=False,
        adapter_description="Intel(R) Wi-Fi 6E AX211 160MHz",
        ssid=ssid,
        gateway_ip="172.20.10.1",
        os_cost_type="Fixed",
        risk_telemetry_complete=True,
    )


def _valid_321_backup_record() -> dict:
    digest = "a" * 64
    return {
        "backup_id": "bkp-20261220-060000z",
        "primary_anchor_host_id": "oci-161",
        "created_at": "2026-12-20T06:00:00Z",
        "ciphertext_sha256": digest,
        "included_scopes": [
            "hub_sqlite_ledger",
            "aikb_control_sqlite",
            "aikb_pgvector_index",
            "shared_vault_owner_state",
        ],
        "recovery_identity": {
            "source_commit": "b" * 40,
            "schema_revision": "v3.3.0-candidate",
            "anchor_instance_id": "oci-161",
        },
        "copies": [
            {
                "copy_id": "copy-1-primary-live",
                "host_id": "oci-161",
                "fault_domain_id": "fd-anchor-nvme",
                "media_or_tier": "live_block_volume",
                "is_offsite": False,
            },
            {
                "copy_id": "copy-2-offsite-a",
                "host_id": "oci-168",
                "fault_domain_id": "fd-offsite-repo-a",
                "media_or_tier": "encrypted_archive_store_a",
                "is_offsite": True,
            },
            {
                "copy_id": "copy-3-offsite-b",
                "host_id": "oci-140",
                "fault_domain_id": "fd-offsite-repo-b",
                "media_or_tier": "encrypted_archive_store_b",
                "is_offsite": True,
            },
        ],
        "offline_or_isolated_copy": {
            "status": "VERIFIED_PRESENT",
            "location_hint": "pc-cold-mirror-isolated-volume",
        },
        "encryption": {
            "enabled": True,
            "mode": "PUBLIC_KEY_RECIPIENT",
            "algorithm": "AGE_X25519_CHACHA20POLY1305",
            "recipient_public_key_fingerprint": "age1ql3z7hjy54pw3hyww5ayyfg7zqgvc7w3j2elw8zmrj2kg5sfn9aqmcac8p",
            "private_key_colocated_with_backup": False,
            "unprotected_private_key_on_backup_targets": False,
            "cloud_resident_private_key_required": False,
            "cloud_resident_private_key_present": False,
        },
        "backup_generation_status": "PASS",
        "restore_verification_status": "PASS",
        "overall_backup_restore_ready": True,
        "restore_drill": {
            "executed": True,
            "verified_at": "2026-12-20T06:15:00Z",
            "isolated_target_used": True,
            "live_data_overwritten": False,
            "digest_verified": True,
            "decryption_verified": True,
            "integrity_check_passed": True,
            "restored_ciphertext_sha256": digest,
        },
        "pc_cold_mirror_pull": {
            "network_cost_mode": "UNMETERED",
            "attempted": True,
            "transferred_bytes": 12_500_000,
        },
        "hardcoded_vendor_free_tier_assumed": False,
    }


class TestStd032DistributedCloudAnchorAndHotspotContract(unittest.TestCase):
    # =========================================================================
    # Section 六: Cloud Anchor, Orthogonal Decoupling & Local CPA Retirement
    # =========================================================================
    def test_section6_normative_clauses_orthogonal_decoupling_and_4layer_topology(self) -> None:
        std002 = (REPO_ROOT / "standards/00-governance/STD-002-resource-ownership.md").read_text(encoding="utf-8")
        std012 = (REPO_ROOT / "standards/10-runtime-boundary/STD-012-windows-wsl-docker-boundary.md").read_text(encoding="utf-8")
        std032 = (REPO_ROOT / "standards/13-git-release/STD-032-release-engineering-contract.md").read_text(encoding="utf-8")
        gemini = (REPO_ROOT / "GEMINI.md").read_text(encoding="utf-8")
        proposal = (
            REPO_ROOT / "docs/proposals/PROPOSAL-STD032-DISTRIBUTED-CLOUD-ANCHOR-AND-HOTSPOT-WORKER.md"
        ).read_text(encoding="utf-8")

        # Orthogonal dimensions in STD-002, STD-012, STD-032
        for token in (
            "PERSONAL_LOCAL",
            "LOCAL_WSL",
            "CLOUD_CONTROL_ANCHOR",
            "STATELESS_WORKER",
            "STATELESS_COMPUTE_WORKER",
            "UNMETERED",
            "METERED_HOTSPOT",
            "OCI-161",
            "2026-12-20",
            "127.0.0.1:8443",
            "hub_override_forbidden=true",
            "RETIRED",
            "HISTORICAL_RELEASED_TOPOLOGY",
            "MIGRATION_COMPATIBILITY",
            "CURRENT_CANDIDATE_DEFAULT_TOPOLOGY",
            "GENERAL_ALLOWED_TOPOLOGIES",
        ):
            self.assertIn(token, std002, f"STD-002 missing required Section 六 token: {token}")

        for token in ("CLOUD_CONTROL_ANCHOR", "STATELESS_WORKER", "LOCAL_WSL", "private_mesh", "127.0.0.1:8443"):
            self.assertIn(token, std012, f"STD-012 missing required Section 六 token: {token}")

        # Decimal 500,000,000 / 400,000,000 & unit migration note in STD-032, GEMINI.md, proposal
        for doc_name, text in (("STD-032", std032), ("GEMINI.md", gemini), ("PROPOSAL-STD032", proposal)):
            self.assertIn("500,000,000", text, f"{doc_name} missing decimal 500,000,000 cap")
            self.assertIn("400,000,000", text, f"{doc_name} missing decimal 400,000,000 warning threshold")
            self.assertIn("HOTSPOT_TRAFFIC_GUARD", text)
            self.assertIn("HOTSPOT_VETO_OVERRIDES_SSID", text)

        # Historical 18117/18317/18318 migration facts & v3.2.0-v3.2.2 release/lock records MUST remain intact
        for port_tok in ("18117", "18317", "18318"):
            self.assertIn(port_tok, std002)
        for rel_path in (
            "docs/release-evidence/v3.2.2.json",
            "docs/migration/MIGRATION-GUIDE-SHARED-AI-INFRA-OWNERSHIP-v3.2.0.md",
            "deprecated/CLOUD-CPA-TUNNEL-DEPRECATED.md",
        ):
            self.assertTrue((REPO_ROOT / rel_path).is_file(), f"Missing historical artifact {rel_path}")
        lock_data = json.loads((REPO_ROOT / "standards.lock.json").read_text(encoding="utf-8"))
        all_lock_tags = {lock_data.get("tag")} | {
            item.get("tag") for item in (lock_data.get("previous_locks") or [])
        }
        for tag in ("v3.2.0", "v3.2.1", "v3.2.2"):
            self.assertIn(tag, all_lock_tags, f"Missing historical lock entry {tag}")

    def test_section6_schema_orthogonal_enums_and_no_hardcoded_sole_consumer_url(self) -> None:
        manifest_schema = json.loads(
            (REPO_ROOT / "schemas/engineering-manifest.schema.json").read_text(encoding="utf-8")
        )
        gov_manifest_schema = json.loads(
            (REPO_ROOT / "governance/engineering-manifest-schema.json").read_text(encoding="utf-8")
        )
        resource_schema = json.loads((REPO_ROOT / "schemas/resource.schema.json").read_text(encoding="utf-8"))

        self.assertEqual(manifest_schema, gov_manifest_schema)
        self.assertEqual(
            manifest_schema["properties"]["project"]["properties"]["deployment_target"]["enum"],
            ["LOCAL_WSL", "CLOUD_CONTROL_ANCHOR"],
        )
        svc_props = manifest_schema["properties"]["services"]["items"]["properties"]
        self.assertEqual(svc_props["compute_role"]["enum"], ["CONTROL_PLANE", "STATELESS_WORKER"])
        self.assertEqual(svc_props["network_cost_mode"]["enum"], ["UNMETERED", "METERED_HOTSPOT"])
        self.assertIn("RETIRED", svc_props["desired_state"]["enum"])

        # Resource schema reuses desired_state/actual_state with RETIRED and allows custom private Cloud CPA URLs
        custom_cloud_cpa_resource = {
            "resource_id": "cpa-cloud",
            "name": "7x24 Cloud CPA Gateway",
            "type": "ai_inference",
            "owner": "ai-engineering-hub",
            "endpoint": "https://cpa-custom.consumer.internal/v1",
            "lifecycle_policy": "ALWAYS_ON",
            "desired_state": "RUNNING",
            "actual_state": "READY",
            "deployment_target": "CLOUD_CONTROL_ANCHOR",
            "compute_role": "CONTROL_PLANE",
        }
        jsonschema.validate(instance=custom_cloud_cpa_resource, schema=resource_schema)

        retired_local_cpa_resource = {
            "resource_id": "cpa-local",
            "name": "Retired Dual-PC Local CPA",
            "type": "ai_inference",
            "owner": "ai-engineering-hub",
            "endpoint": "http://127.0.0.1:18117",
            "lifecycle_policy": "MANUAL",
            "desired_state": "RETIRED",
            "actual_state": "RETIRED",
            "deployment_target": "LOCAL_WSL",
        }
        jsonschema.validate(instance=retired_local_cpa_resource, schema=resource_schema)

        active_ollama_worker_resource = {
            "resource_id": "ollama",
            "name": "On-Demand Stateless Worker Ollama",
            "type": "ai_inference",
            "owner": "ai-engineering-hub",
            "endpoint": "http://127.0.0.1:11434",
            "lifecycle_policy": "ON_DEMAND",
            "desired_state": "RUNNING",
            "actual_state": "READY",
            "deployment_target": "LOCAL_WSL",
            "compute_role": "STATELESS_WORKER",
            "network_cost_mode": "METERED_HOTSPOT",
        }
        jsonschema.validate(instance=active_ollama_worker_resource, schema=resource_schema)

    # =========================================================================
    # Section 七: 500 MB/day Decimal Hotspot Hard Circuit Breaker (All 16 Cases)
    # =========================================================================
    def test_section7_decimal_constants_and_evaluator_boundary(self) -> None:
        self.assertEqual(HOTSPOT_DAILY_CAP_BYTES, 500_000_000)
        self.assertEqual(HOTSPOT_WARN_80PCT_BYTES, 400_000_000)
        self.assertEqual(LEGACY_CANDIDATE_DRAFT_MIB_CAP_BYTES, 524_288_000)
        self.assertNotEqual(HOTSPOT_DAILY_CAP_BYTES, LEGACY_CANDIDATE_DRAFT_MIB_CAP_BYTES)
        self.assertEqual(HOTSPOT_MAX_TASK_PAYLOAD_BYTES, 262_144)
        self.assertTrue(HOTSPOT_VETO_OVERRIDES_SSID)
        self.assertEqual(EVALUATOR_ROLE, "REFERENCE_POLICY_EVALUATOR")
        self.assertLessEqual(HOTSPOT_CIRCUIT_OPEN_CONTROL_HEARTBEAT_MAX_BYTES, 4_096)

    def test_section7_ssid_allowlist_rules_case_insensitive_and_exact_301(self) -> None:
        for allowed in (
            "xiefeifeihu_5G",
            "HOME-XIEFEIFEIHU",
            "zhoupa1188",
            "ZhouPa1188-WiFi",
            "301",
            "301-5G",
            "301-5g",
            "SXHZ-Office",
            "sxhzjf_guest",
            "圣翔智联-5G",
        ):
            self.assertTrue(matches_ssid_allowlist(allowed), f"Expected allowlisted: {allowed}")

        for rejected in ("", None, "301_guest", "1301", "Starbucks_WiFi", "ChinaMobile-5G"):
            self.assertFalse(matches_ssid_allowlist(rejected), f"Expected rejected: {rejected}")

    def test_section7_cases_1_to_6_exact_decimal_byte_boundaries(self) -> None:
        """Cases 1-6: 0, 399999999, 400000000, 499999999, 500000000, 500000001."""
        probe = _valid_hotspot_probe()
        boundary_matrix = [
            # (used_bytes, expected_circuit_state, expected_can_claim, expected_remaining)
            (0, "CLOSED", True, 500_000_000),
            (399_999_999, "CLOSED", True, 100_000_001),
            (400_000_000, "HOTSPOT_WARN_80PCT", True, 100_000_000),
            (499_999_999, "HOTSPOT_WARN_80PCT", True, 1),
            (500_000_000, "HOTSPOT_DAILY_CAP_CIRCUIT_OPEN", False, 0),
            (500_000_001, "HOTSPOT_DAILY_CAP_CIRCUIT_OPEN", False, 0),
        ]
        for used, expected_state, expected_claim, expected_rem in boundary_matrix:
            with self.subTest(used_bytes=used):
                dec = evaluate_hotspot_guard(
                    probe,
                    daily_tx_rx_bytes=used,
                    accounting_subject_id="worker-xffhj",
                )
                self.assertEqual(dec.network_cost_mode, "METERED_HOTSPOT")
                self.assertEqual(dec.circuit_state, expected_state)
                self.assertEqual(dec.can_claim_tasks, expected_claim)
                self.assertEqual(dec.remaining_budget_bytes, expected_rem)
                self.assertEqual(dec.background_sync_budget_bytes, 0)
                self.assertFalse(dec.anomaly_detected)

        # Bidirectional tx_bytes + rx_bytes sum == 500,000,000 must also open circuit immediately
        dec_bidir = evaluate_hotspot_guard(
            probe,
            tx_bytes=200_000_000,
            rx_bytes=300_000_000,
            accounting_subject_id="worker-xffhj",
        )
        self.assertEqual(dec_bidir.used_bytes, 500_000_000)
        self.assertEqual(dec_bidir.circuit_state, "HOTSPOT_DAILY_CAP_CIRCUIT_OPEN")
        self.assertFalse(dec_bidir.can_claim_tasks)

    def test_section7_case_7_negative_bytes_never_clamped_to_zero(self) -> None:
        """Case 7: Negative bytes must NEVER be clamped to 0 and pass."""
        for probe_label, probe in (("hotspot", _valid_hotspot_probe()), ("unmetered", _valid_unmetered_wifi_probe())):
            for bad_kwargs in (
                {"daily_tx_rx_bytes": -1},
                {"daily_tx_rx_bytes": -500_000_000},
                {"tx_bytes": -1, "rx_bytes": 100},
                {"tx_bytes": 100, "rx_bytes": -1},
                {"daily_tx_rx_bytes": 100, "reserved_in_flight_bytes": -5},
                {"daily_tx_rx_bytes": 100, "estimated_task_bytes": -10},
                {"daily_tx_rx_bytes": 100, "attachment_sync_bytes": -1},
            ):
                with self.subTest(probe=probe_label, kwargs=bad_kwargs):
                    dec = evaluate_hotspot_guard(probe, **bad_kwargs)
                    self.assertTrue(dec.anomaly_detected)
                    self.assertFalse(dec.can_claim_tasks)
                    self.assertEqual(dec.circuit_state, "HOTSPOT_DAILY_CAP_CIRCUIT_OPEN")
                    self.assertEqual(dec.background_sync_budget_bytes, 0)
                    self.assertIn("FAIL_CLOSED_NEGATIVE_BYTES", dec.reason)

    def test_section7_case_8_missing_telemetry_fails_closed(self) -> None:
        """Case 8: Missing/unavailable byte or risk telemetry must fail-closed (never upgrade to UNMETERED)."""
        # 8a. Missing probe, missing byte counters, telemetry_available=False, or missing accounting subject
        for bad_call in (
            dict(probe=None, daily_tx_rx_bytes=0),
            dict(probe=_valid_hotspot_probe(), daily_tx_rx_bytes=None),
            dict(probe=_valid_hotspot_probe(), tx_bytes=100, rx_bytes=None),
            dict(probe=_valid_unmetered_wifi_probe(), daily_tx_rx_bytes=0, telemetry_available=False),
            dict(probe=_valid_unmetered_wifi_probe(), daily_tx_rx_bytes=0, accounting_subject_id="   "),
        ):
            with self.subTest(bad_call=str(bad_call)):
                dec = evaluate_hotspot_guard(**bad_call)
                self.assertEqual(dec.network_cost_mode, "METERED_HOTSPOT")
                self.assertFalse(dec.can_claim_tasks)
                self.assertTrue(dec.anomaly_detected)

        # 8b. Allowlisted SSID or wired flag with missing network risk telemetry MUST stay METERED_HOTSPOT
        incomplete_risk_probes = [
            NetworkProbeSnapshot(
                ssid="SXHZJF-5G",
                adapter_description="Intel Wi-Fi",
                gateway_ip="192.168.10.1",
                os_cost_type="Unknown",
            ),
            NetworkProbeSnapshot(
                ssid="SXHZJF-5G",
                adapter_description="Intel Wi-Fi",
                gateway_ip="",
                os_cost_type="Unrestricted",
            ),
            NetworkProbeSnapshot(
                ssid="SXHZJF-5G",
                adapter_description=None,
                gateway_ip="192.168.10.1",
                os_cost_type="Unrestricted",
            ),
            NetworkProbeSnapshot(
                is_wired_ethernet=True,
                adapter_description="",
                gateway_ip="192.168.10.1",
                os_cost_type="Unrestricted",
            ),
            NetworkProbeSnapshot(
                ssid="SXHZJF-5G",
                adapter_description="Intel Wi-Fi",
                gateway_ip="192.168.10.1",
                os_cost_type="Unrestricted",
                risk_telemetry_complete=False,
            ),
        ]
        for p in incomplete_risk_probes:
            with self.subTest(probe=p):
                dec = evaluate_hotspot_guard(p, daily_tx_rx_bytes=1000)
                self.assertEqual(dec.network_cost_mode, "METERED_HOTSPOT")
                self.assertEqual(dec.background_sync_budget_bytes, 0)

    def test_section7_case_9_colliding_ssid_veto(self) -> None:
        """Case 9: Colliding allowlisted SSID on mobile hotspot gateway/adapter must trigger veto."""
        for ssid, gw in (
            ("xiefeifeihu的iPhone", "172.20.10.1"),
            ("zhoupa1188", "192.168.43.1"),
            ("301-5G", "192.168.137.1"),
            ("圣翔-移动热点", "192.168.42.129"),
        ):
            with self.subTest(ssid=ssid, gw=gw):
                dec = evaluate_hotspot_guard(
                    NetworkProbeSnapshot(
                        is_wired_ethernet=False,
                        adapter_description="Intel(R) Wi-Fi 6E AX211",
                        ssid=ssid,
                        gateway_ip=gw,
                        os_cost_type="Unrestricted",
                    )
                )
                self.assertEqual(dec.network_cost_mode, "METERED_HOTSPOT")
                self.assertTrue(dec.veto_triggered)
                self.assertEqual(dec.background_sync_budget_bytes, 0)

    def test_section7_case_10_trusted_network_and_veto_coexisting(self) -> None:
        """Case 10: Trusted SSID + trusted router BSSID coexisting with active OS/supervisor/interface veto."""
        trusted_bssid = "aa:bb:cc:11:22:33"
        # Trusted SSID + trusted BSSID, but OS marks connection as metered/roaming
        d_cost = evaluate_hotspot_guard(
            NetworkProbeSnapshot(
                ssid="SXHZJF-5G",
                bssid=trusted_bssid,
                adapter_description="Intel(R) Wi-Fi 6E AX211",
                gateway_ip="192.168.10.1",
                os_cost_type="Roaming",
            ),
            trusted_router_bssids=[trusted_bssid],
        )
        self.assertEqual(d_cost.network_cost_mode, "METERED_HOTSPOT")
        self.assertTrue(d_cost.veto_triggered)

        # Trusted SSID + trusted BSSID, but explicit active veto flag or coexisting hotspot gateway exists
        d_coexist = evaluate_hotspot_guard(
            NetworkProbeSnapshot(
                ssid="301-5G",
                bssid=trusted_bssid,
                adapter_description="Intel(R) Wi-Fi 6E AX211",
                gateway_ip="192.168.10.1",
                os_cost_type="Unrestricted",
                coexisting_gateway_ips=("172.20.10.1",),
            ),
            trusted_router_bssids=[trusted_bssid],
        )
        self.assertEqual(d_coexist.network_cost_mode, "METERED_HOTSPOT")
        self.assertTrue(d_coexist.veto_triggered)

    def test_section7_case_11_trusted_wired_and_hotspot_adapter_risk_coexisting(self) -> None:
        """Case 11: Trusted wired Ethernet coexisting with USB RNDIS / cellular / secondary hotspot adapter."""
        # 11a. USB RNDIS tethering masquerading as wired Ethernet
        d_rndis = evaluate_hotspot_guard(
            NetworkProbeSnapshot(
                is_wired_ethernet=True,
                adapter_description="Remote NDIS based Internet Sharing Device",
                gateway_ip="192.168.42.129",
                os_cost_type="Unrestricted",
            )
        )
        self.assertEqual(d_rndis.network_cost_mode, "METERED_HOTSPOT")
        self.assertTrue(d_rndis.veto_triggered)

        # 11b. Genuine Intel RJ45 wired Ethernet coexisting with secondary active iPhone USB/Wi-Fi hotspot
        d_multihomed = evaluate_hotspot_guard(
            NetworkProbeSnapshot(
                is_wired_ethernet=True,
                adapter_description="Intel(R) Ethernet Controller I225-V",
                gateway_ip="192.168.10.1",
                os_cost_type="Unrestricted",
                coexisting_adapter_descriptions=("Apple Mobile Device Ethernet (USB RNDIS)",),
            )
        )
        self.assertEqual(d_multihomed.network_cost_mode, "METERED_HOTSPOT")
        self.assertTrue(d_multihomed.veto_triggered)
        self.assertIn("VETO_COEXISTING_TETHER_ADAPTER", d_multihomed.reason)

        d_multihomed_probe = evaluate_hotspot_guard(
            NetworkProbeSnapshot(
                is_wired_ethernet=True,
                adapter_description="Intel(R) Ethernet Controller I225-V",
                gateway_ip="192.168.10.1",
                os_cost_type="Unrestricted",
                coexisting_probes=(_valid_hotspot_probe("xiefeifeihu的iPhone"),),
            )
        )
        self.assertEqual(d_multihomed_probe.network_cost_mode, "METERED_HOTSPOT")
        self.assertTrue(d_multihomed_probe.veto_triggered)

    def test_section7_case_12_estimated_task_over_quota_hotspot_bans_and_midstream_pause(self) -> None:
        """Case 12: Reject estimated task exceeding remaining budget, ban hotspot background/large sync, pause midstream."""
        now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=BEIJING_TZ)
        probe = _valid_hotspot_probe()

        # Background high-traffic jobs and >256 KiB attachments banned even at 0 used bytes
        self.assertFalse(
            evaluate_hotspot_guard(probe, daily_tx_rx_bytes=0, is_background_high_traffic_job=True).can_claim_tasks
        )
        self.assertFalse(
            evaluate_hotspot_guard(
                probe,
                daily_tx_rx_bytes=0,
                attachment_sync_bytes=HOTSPOT_MAX_TASK_PAYLOAD_BYTES + 1,
            ).can_claim_tasks
        )

        # Remaining budget = 100,000 bytes (used = 499,900,000)
        tracker = HotspotBudgetTracker(
            "worker-xffhj",
            now,
            used_tx_bytes=200_000_000,
            used_rx_bytes=299_900_000,
        )
        over_claim = tracker.try_claim_task("run-over", 60_000, 40_001, now, probe)
        self.assertFalse(over_claim.accepted)
        self.assertIn("REJECT_ESTIMATED_TASK_OVER_REMAINING_BUDGET", over_claim.reason)

        exact_fit = tracker.try_claim_task("run-fit", 50_000, 30_000, now, probe)
        self.assertTrue(exact_fit.accepted)
        self.assertEqual(exact_fit.guard_decision.remaining_budget_bytes, 20_000)

        # Mid-stream chunk recheck: stream grows to 90,000 and next chunk is 15,000 -> projected 500,005,000 > cap -> PAUSE!
        mid_ok = tracker.recheck_midstream_transfer(
            "run-fit",
            observed_stream_tx_bytes=40_000,
            observed_stream_rx_bytes=30_000,
            next_chunk_bytes=20_000,
            now=now + timedelta(seconds=5),
            probe=probe,
        )
        self.assertTrue(mid_ok.allow_continue)
        self.assertEqual(mid_ok.action, "CONTINUE")

        mid_pause = tracker.recheck_midstream_transfer(
            "run-fit",
            observed_stream_tx_bytes=50_000,
            observed_stream_rx_bytes=40_000,
            next_chunk_bytes=15_000,
            now=now + timedelta(seconds=10),
            probe=probe,
        )
        self.assertFalse(mid_pause.allow_continue)
        self.assertEqual(mid_pause.action, "PAUSE_AND_CHECKPOINT_OUTBOX")
        self.assertEqual(mid_pause.guard_decision.circuit_state, "HOTSPOT_DAILY_CAP_CIRCUIT_OPEN")

    def test_section7_case_13_concurrent_budget_conflict_prevents_double_spend(self) -> None:
        """Case 13: Concurrent task claims cannot double-spend remaining budget."""
        now = datetime(2026, 12, 20, 11, 0, 0, tzinfo=BEIJING_TZ)
        probe = _valid_hotspot_probe()
        # 499,800,000 used -> 200,000 remaining; 4 concurrent workers each request 150,000 bytes
        tracker = HotspotBudgetTracker(
            "worker-xffhj",
            now,
            used_tx_bytes=250_000_000,
            used_rx_bytes=249_800_000,
        )

        def _attempt(idx: int):
            return tracker.try_claim_task(f"concurrent-run-{idx}", 80_000, 70_000, now, probe)

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(_attempt, range(4)))

        accepted = [r for r in results if r.accepted]
        rejected = [r for r in results if not r.accepted]
        self.assertEqual(len(accepted), 1, "Exactly one 150KB claim may succeed out of 200KB remaining")
        self.assertEqual(len(rejected), 3)
        self.assertEqual(tracker.reserved_in_flight_bytes, 150_000)

    def test_section7_case_14_cross_day_beijing_utc_plus_8_and_clock_rollback(self) -> None:
        """Case 14: Beijing natural day (UTC+8) rollover vs UTC midnight vs clock rollback."""
        probe = _valid_hotspot_probe()
        # Naive datetime must be rejected
        with self.assertRaises(ValueError):
            beijing_accounting_day(datetime(2026, 12, 20, 0, 0, 0))

        # Start at 2026-12-20 00:05:00+08:00 (which is 2026-12-19T16:05:00Z) with 500,000,000 used
        t_bj_morning = datetime(2026, 12, 19, 16, 5, 0, tzinfo=timezone.utc)
        self.assertEqual(beijing_accounting_day(t_bj_morning), "2026-12-20")
        tracker = HotspotBudgetTracker(
            "worker-xffhj",
            t_bj_morning,
            used_tx_bytes=200_000_000,
            used_rx_bytes=299_000_000,
        )
        # Active reservation of 1,000,000 bytes brings effective committed to 500,000,000 (circuit open)
        claim = tracker.try_claim_task("inflight-across-midnight", 500_000, 500_000, t_bj_morning, probe)
        self.assertTrue(claim.accepted)
        self.assertFalse(tracker.evaluate(t_bj_morning, probe).can_claim_tasks)

        # Crossing UTC midnight (2026-12-20T00:05:00Z == 2026-12-20 08:05:00+08:00) MUST NOT reset!
        t_utc_midnight = datetime(2026, 12, 20, 0, 5, 0, tzinfo=timezone.utc)
        dec_same_bj_day = tracker.evaluate(t_utc_midnight, probe)
        self.assertEqual(tracker.accounting_day_beijing, "2026-12-20")
        self.assertEqual(dec_same_bj_day.used_bytes, 499_000_000)
        self.assertFalse(dec_same_bj_day.can_claim_tasks)

        # Crossing Beijing midnight (2026-12-20T16:00:01Z == 2026-12-21 00:00:01+08:00) resets settled bytes
        # while carrying forward the still-active 1,000,000-byte in-flight reservation!
        t_next_bj_day = datetime(2026, 12, 20, 16, 0, 1, tzinfo=timezone.utc)
        dec_next_day = tracker.evaluate(t_next_bj_day, probe)
        self.assertEqual(tracker.accounting_day_beijing, "2026-12-21")
        self.assertEqual(dec_next_day.used_bytes, 0)
        self.assertEqual(dec_next_day.reserved_in_flight_bytes, 1_000_000)
        self.assertEqual(dec_next_day.remaining_budget_bytes, 499_000_000)
        self.assertTrue(dec_next_day.can_claim_tasks)

        # Clock skew/rollback MUST lock fail-closed and never pass
        t_rolled_back = t_next_bj_day - timedelta(minutes=2)
        dec_rollback = tracker.evaluate(t_rolled_back, probe)
        self.assertTrue(dec_rollback.anomaly_detected)
        self.assertFalse(dec_rollback.can_claim_tasks)
        self.assertIn("FAIL_CLOSED_CLOCK_ROLLBACK_DETECTED", dec_rollback.reason)

    def test_section7_case_15_process_restart_persistence_and_tamper_detection(self) -> None:
        """Case 15: Process restart restores settled + reserved budget; tampered snapshot fails closed."""
        now = datetime(2026, 12, 20, 14, 0, 0, tzinfo=BEIJING_TZ)
        probe = _valid_hotspot_probe()
        tracker = HotspotBudgetTracker(
            "worker-xffhj",
            now,
            used_tx_bytes=200_000_000,
            used_rx_bytes=250_000_000,
        )
        c1 = tracker.try_claim_task("persisted-run-1", 15_000_000, 15_000_000, now, probe)
        self.assertTrue(c1.accepted)

        with tempfile.TemporaryDirectory() as tmp:
            snap_path = Path(tmp) / "hotspot_meter_state.json"
            tracker.save_snapshot(snap_path)

            restored = HotspotBudgetTracker.load_snapshot(
                snap_path,
                expected_subject_id="worker-xffhj",
                fallback_now=now + timedelta(seconds=30),
            )
            dec = restored.evaluate(now + timedelta(seconds=30), probe)
            self.assertEqual(dec.used_bytes, 450_000_000)
            self.assertEqual(dec.reserved_in_flight_bytes, 30_000_000)
            self.assertEqual(dec.remaining_budget_bytes, 20_000_000)
            self.assertEqual(dec.circuit_state, "HOTSPOT_WARN_80PCT")
            # Attempting 25 MB claim after restart must fail because only 20 MB remains
            c2 = restored.try_claim_task(
                "post-restart-over",
                15_000_000,
                10_000_000,
                now + timedelta(seconds=31),
                probe,
            )
            self.assertFalse(c2.accepted)

            # Tampering with persisted used_tx_bytes without valid integrity hash MUST fail-closed
            tampered_data = json.loads(snap_path.read_text(encoding="utf-8"))
            tampered_data["used_tx_bytes"] = 0
            snap_path.write_text(json.dumps(tampered_data), encoding="utf-8")

            corrupt_restored = HotspotBudgetTracker.load_snapshot(
                snap_path,
                expected_subject_id="worker-xffhj",
                fallback_now=now + timedelta(seconds=40),
            )
            dec_corrupt = corrupt_restored.evaluate(now + timedelta(seconds=40), probe)
            self.assertTrue(dec_corrupt.anomaly_detected)
            self.assertFalse(dec_corrupt.can_claim_tasks)
            self.assertIn("FAIL_CLOSED_STATE_PERSISTENCE_ERROR", dec_corrupt.reason)

    def test_section7_case_16_network_mode_switch_and_nic_counter_rollback(self) -> None:
        """Case 16: Mode switches preserve daily hotspot ledger, pause unbounded streams, catch NIC rollback."""
        now = datetime(2026, 12, 20, 15, 0, 0, tzinfo=BEIJING_TZ)
        hotspot = _valid_hotspot_probe()
        office_wired = _valid_unmetered_wired_probe()

        tracker = HotspotBudgetTracker(
            "worker-xffhj",
            now,
            used_tx_bytes=250_000_000,
            used_rx_bytes=250_000_000,
        )
        # 1. Tripped at 500,000,000 on METERED_HOTSPOT
        d1 = tracker.evaluate(now, hotspot)
        self.assertEqual(d1.circuit_state, "HOTSPOT_DAILY_CAP_CIRCUIT_OPEN")
        self.assertFalse(d1.can_claim_tasks)

        # 2. Switch to verified UNMETERED wired Ethernet -> allowed on UNMETERED
        t2 = now + timedelta(minutes=1)
        d2 = tracker.evaluate(t2, office_wired)
        self.assertEqual(d2.network_cost_mode, "UNMETERED")
        self.assertTrue(d2.can_claim_tasks)

        # Claim an unbounded (0-estimate) task while on UNMETERED, then unplug Ethernet -> hotspot!
        unmetered_claim = tracker.try_claim_task("office-large-stream", 0, 0, t2, office_wired)
        self.assertTrue(unmetered_claim.accepted)

        t3 = now + timedelta(minutes=2)
        d3 = tracker.evaluate(t3, hotspot)
        self.assertEqual(d3.network_cost_mode, "METERED_HOTSPOT")
        self.assertEqual(d3.used_bytes, 500_000_000)
        self.assertEqual(d3.circuit_state, "HOTSPOT_DAILY_CAP_CIRCUIT_OPEN")
        self.assertFalse(d3.can_claim_tasks)

        mid_switch = tracker.recheck_midstream_transfer(
            "office-large-stream",
            observed_stream_tx_bytes=10_000,
            observed_stream_rx_bytes=20_000,
            next_chunk_bytes=4_096,
            now=t3 + timedelta(seconds=1),
            probe=hotspot,
        )
        self.assertFalse(mid_switch.allow_continue)
        self.assertEqual(mid_switch.action, "PAUSE_AND_CHECKPOINT_OUTBOX")

        # 3. NIC counter rollback without new boot epoch MUST fail-closed
        nic_tracker = HotspotBudgetTracker("worker-nic", now)
        nic_tracker.record_nic_counter_sample(now, 1_000_000, 2_000_000, hotspot, nic_boot_epoch="boot-1")
        nic_tracker.record_nic_counter_sample(
            now + timedelta(seconds=10), 1_500_000, 2_500_000, hotspot, nic_boot_epoch="boot-1"
        )
        self.assertEqual(nic_tracker.used_total_bytes, 1_000_000)

        # Verified new boot epoch preserves accumulated 1,000,000 bytes
        nic_tracker.record_nic_counter_sample(
            now + timedelta(seconds=20), 100, 200, hotspot, nic_boot_epoch="boot-2"
        )
        self.assertEqual(nic_tracker.used_total_bytes, 1_000_000)

        # Unexplained rollback within same boot epoch fails closed!
        rollback_dec = nic_tracker.record_nic_counter_sample(
            now + timedelta(seconds=30), 50, 200, hotspot, nic_boot_epoch="boot-2"
        )
        self.assertTrue(rollback_dec.anomaly_detected)
        self.assertFalse(rollback_dec.can_claim_tasks)
        self.assertIn("FAIL_CLOSED_COUNTER_ROLLBACK_ANOMALY", rollback_dec.reason)

    # =========================================================================
    # Section 八: 3-2-1 Encrypted Backup & Isolated Restore (All 11 Invariants)
    # =========================================================================
    def test_section8_321_encrypted_backup_all_11_invariants_positive_and_negative(self) -> None:
        base = _valid_321_backup_record()
        ok_eval = evaluate_encrypted_backup_321_contract(base)
        self.assertTrue(ok_eval.valid, ok_eval.violations)
        self.assertTrue(ok_eval.overall_ready)
        self.assertEqual(ok_eval.backup_generation_status, "PASS")
        self.assertEqual(ok_eval.restore_verification_status, "PASS")

        # 1. Fewer than 3 copies
        bad_2copies = copy.deepcopy(base)
        bad_2copies["copies"] = bad_2copies["copies"][:2]
        self.assertFalse(evaluate_encrypted_backup_321_contract(bad_2copies).valid)

        # 2. Fewer than 2 independent fault domains / media
        bad_1domain = copy.deepcopy(base)
        for cp in bad_1domain["copies"]:
            cp["fault_domain_id"] = "same-disk"
            cp["media_or_tier"] = "same-tier"
        self.assertFalse(evaluate_encrypted_backup_321_contract(bad_1domain).valid)

        # 3. Zero offsite copies
        bad_no_offsite = copy.deepcopy(base)
        for cp in bad_no_offsite["copies"]:
            cp["is_offsite"] = False
            cp["host_id"] = "oci-161"
        self.assertFalse(evaluate_encrypted_backup_321_contract(bad_no_offsite).valid)

        # 4. Missing or unjustified offline/isolated copy applicability
        bad_no_offline = copy.deepcopy(base)
        bad_no_offline["offline_or_isolated_copy"] = {"status": "NOT_APPLICABLE_JUSTIFIED", "justification": ""}
        self.assertFalse(evaluate_encrypted_backup_321_contract(bad_no_offline).valid)

        # 5. Missing public-key encryption
        bad_plaintext = copy.deepcopy(base)
        bad_plaintext["encryption"]["enabled"] = False
        self.assertFalse(evaluate_encrypted_backup_321_contract(bad_plaintext).valid)

        # 6. Private key co-located unprotected with backup
        bad_colocated_key = copy.deepcopy(base)
        bad_colocated_key["encryption"]["private_key_colocated_with_backup"] = True
        self.assertFalse(evaluate_encrypted_backup_321_contract(bad_colocated_key).valid)

        # 7. Backup job requiring or storing cloud-resident decryption private key
        bad_cloud_privkey = copy.deepcopy(base)
        bad_cloud_privkey["encryption"]["cloud_resident_private_key_present"] = True
        self.assertFalse(evaluate_encrypted_backup_321_contract(bad_cloud_privkey).valid)

        # 8. Missing integrity digest, timestamp, scope, or recovery identity
        for mutator in (
            lambda r: r.update(ciphertext_sha256="invalid"),
            lambda r: r.update(created_at="not-a-timestamp"),
            lambda r: r.update(included_scopes=[]),
            lambda r: r["recovery_identity"].update(source_commit="short"),
        ):
            bad_meta = copy.deepcopy(base)
            mutator(bad_meta)
            self.assertFalse(evaluate_encrypted_backup_321_contract(bad_meta).valid)

        # 9. Restore drill overwriting live production data instead of isolated target
        bad_live_overwrite = copy.deepcopy(base)
        bad_live_overwrite["restore_drill"]["live_data_overwritten"] = True
        self.assertFalse(evaluate_encrypted_backup_321_contract(bad_live_overwrite).overall_ready)

        # 10. Backup generation != restore pass (claiming restore PASS or overall ready without drill)
        bad_fake_restore = copy.deepcopy(base)
        bad_fake_restore["restore_drill"]["executed"] = False
        res_fake = evaluate_encrypted_backup_321_contract(bad_fake_restore)
        self.assertFalse(res_fake.valid)
        self.assertFalse(res_fake.overall_ready)
        self.assertIn("FAKE_RESTORE_PASS_WITHOUT_ISOLATED_DRILL", res_fake.violations)

        # Honest pending drill (backup generated PASS, restore NOT_RUN, overall_ready False) is valid generation only
        honest_pending = copy.deepcopy(base)
        honest_pending["restore_verification_status"] = "NOT_RUN"
        honest_pending["overall_backup_restore_ready"] = False
        honest_pending["restore_drill"] = {"executed": False}
        res_pending = evaluate_encrypted_backup_321_contract(honest_pending)
        self.assertTrue(res_pending.valid)
        self.assertEqual(res_pending.backup_generation_status, "PASS")
        self.assertEqual(res_pending.restore_verification_status, "NOT_RUN")
        self.assertFalse(res_pending.overall_ready)

        # 11. Cold backup pull attempted on METERED_HOTSPOT or hardcoded vendor free-tier assumption
        hotspot_decision = evaluate_hotspot_guard(_valid_hotspot_probe(), daily_tx_rx_bytes=10_000)
        res_hotspot_pull = evaluate_encrypted_backup_321_contract(
            base,
            current_hotspot_decision=hotspot_decision,
        )
        self.assertFalse(res_hotspot_pull.valid)
        self.assertIn("COLD_BACKUP_PULL_FORBIDDEN_ON_METERED_HOTSPOT", res_hotspot_pull.violations)

        bad_vendor = copy.deepcopy(base)
        bad_vendor["hardcoded_vendor_free_tier_assumed"] = True
        self.assertFalse(evaluate_encrypted_backup_321_contract(bad_vendor).valid)


if __name__ == "__main__":
    unittest.main()
