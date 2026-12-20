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

    def test_section7_d2_f03_concurrent_chunk_request_cannot_exceed_500mb_cap(self) -> None:
        """D2-F03 deterministic counterexample: settled 480MB + A/B each reserve 5MB + each observe 5MB
        + A/B concurrently request next_chunk 10MB MUST NOT both CONTINUE to 510MB."""
        import threading

        hotspot = _valid_hotspot_probe()
        now = datetime(2026, 12, 20, 14, 0, 0, tzinfo=BEIJING_TZ)

        for mode_label in ("concurrent_barrier", "deterministic_sequential"):
            with self.subTest(mode=mode_label):
                tracker = HotspotBudgetTracker(
                    "worker-f03-cap",
                    now,
                    used_tx_bytes=240_000_000,
                    used_rx_bytes=240_000_000,
                )
                c_a = tracker.try_claim_task("stream-A", 2_500_000, 2_500_000, now, hotspot)
                c_b = tracker.try_claim_task("stream-B", 2_500_000, 2_500_000, now, hotspot)
                self.assertTrue(c_a.accepted)
                self.assertTrue(c_b.accepted)
                self.assertEqual(c_b.guard_decision.effective_committed_bytes, 490_000_000)

                obs_a = tracker.recheck_midstream_transfer(
                    "stream-A", 2_500_000, 2_500_000, 0, now + timedelta(seconds=1), hotspot
                )
                obs_b = tracker.recheck_midstream_transfer(
                    "stream-B", 2_500_000, 2_500_000, 0, now + timedelta(seconds=1), hotspot
                )
                self.assertTrue(obs_a.allow_continue)
                self.assertTrue(obs_b.allow_continue)

                t_chunk = now + timedelta(seconds=2)
                if mode_label == "concurrent_barrier":
                    barrier = threading.Barrier(2)

                    def _req(run_id: str):
                        barrier.wait(timeout=5.0)
                        return tracker.recheck_midstream_transfer(
                            run_id, 2_500_000, 2_500_000, 10_000_000, t_chunk, hotspot
                        )

                    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                        f1 = pool.submit(_req, "stream-A")
                        f2 = pool.submit(_req, "stream-B")
                        results = [f1.result(), f2.result()]
                else:
                    results = [
                        tracker.recheck_midstream_transfer(
                            "stream-A", 2_500_000, 2_500_000, 10_000_000, t_chunk, hotspot
                        ),
                        tracker.recheck_midstream_transfer(
                            "stream-B", 2_500_000, 2_500_000, 10_000_000, t_chunk, hotspot
                        ),
                    ]

                continues = [r for r in results if r.allow_continue]
                paused = [r for r in results if not r.allow_continue]
                self.assertEqual(
                    len(continues),
                    1,
                    f"Both streams must NOT CONTINUE to 510MB: {[(r.allow_continue, r.action, r.projected_committed_bytes) for r in results]}",
                )
                self.assertEqual(len(paused), 1)

                winner = continues[0]
                loser = paused[0]
                self.assertEqual(winner.action, "CONTINUE")
                self.assertEqual(winner.projected_committed_bytes, HOTSPOT_DAILY_CAP_BYTES)
                self.assertEqual(winner.guard_decision.effective_committed_bytes, HOTSPOT_DAILY_CAP_BYTES)
                self.assertEqual(winner.guard_decision.remaining_budget_bytes, 0)
                self.assertEqual(winner.guard_decision.circuit_state, "HOTSPOT_DAILY_CAP_CIRCUIT_OPEN")
                self.assertFalse(winner.guard_decision.can_claim_tasks)

                self.assertEqual(loser.action, "PAUSE_AND_CHECKPOINT_OUTBOX")
                self.assertEqual(loser.projected_committed_bytes, 510_000_000)
                self.assertEqual(loser.guard_decision.circuit_state, "HOTSPOT_DAILY_CAP_CIRCUIT_OPEN")

                # Winner holds 5M observed + 10M authorized chunk = 15M; loser holds 5M observed = 5M -> total 20M in-flight
                self.assertEqual(tracker.reserved_in_flight_bytes, 20_000_000)
                post_eval = tracker.evaluate(t_chunk + timedelta(seconds=1), hotspot)
                self.assertEqual(post_eval.effective_committed_bytes, HOTSPOT_DAILY_CAP_BYTES)
                self.assertFalse(post_eval.can_claim_tasks)
                c_c = tracker.try_claim_task("stream-C", 1, 0, t_chunk + timedelta(seconds=1), hotspot)
                self.assertFalse(c_c.accepted)

    def test_section7_d2_f03_no_duplicate_chunk_auth_no_unsent_leak_and_400mb_warn(self) -> None:
        """D2-F03: Block duplicate chunk authorization on unchanged progress, release unsent chunk/initial
        reservations on partial progress or pause/abort, and enforce 400,000,000 B (80%) warning on chunk reserve."""
        hotspot = _valid_hotspot_probe()
        now = datetime(2026, 12, 20, 15, 0, 0, tzinfo=BEIJING_TZ)
        tracker = HotspotBudgetTracker("worker-f03-dup-leak", now, used_tx_bytes=192_500_000, used_rx_bytes=192_500_000)

        # 385M settled + 5M claimed = 390M (below 400M warning)
        claim = tracker.try_claim_task("stream-1", 2_500_000, 2_500_000, now, hotspot)
        self.assertTrue(claim.accepted)
        self.assertEqual(claim.guard_decision.circuit_state, "CLOSED")

        # Observe 5M and request next_chunk 10M -> effective_committed = 400,000,000 B -> HOTSPOT_WARN_80PCT!
        r1 = tracker.recheck_midstream_transfer(
            "stream-1", 2_500_000, 2_500_000, 10_000_000, now + timedelta(seconds=1), hotspot
        )
        self.assertTrue(r1.allow_continue)
        self.assertEqual(r1.guard_decision.effective_committed_bytes, HOTSPOT_WARN_80PCT_BYTES)
        self.assertEqual(r1.guard_decision.circuit_state, "HOTSPOT_WARN_80PCT")
        self.assertEqual(tracker.reserved_in_flight_bytes, 15_000_000)

        # Duplicate chunk request on the SAME task_run_id with zero observed progress MUST reject without dropping existing 15M
        dup = tracker.recheck_midstream_transfer(
            "stream-1", 2_500_000, 2_500_000, 10_000_000, now + timedelta(seconds=2), hotspot
        )
        self.assertFalse(dup.allow_continue)
        self.assertEqual(dup.action, "PAUSE_AND_CHECKPOINT_OUTBOX")
        self.assertIn("REJECT_DUPLICATE_INFLIGHT_CHUNK_AUTHORIZATION", dup.reason)
        self.assertEqual(tracker.reserved_in_flight_bytes, 15_000_000)

        # Partial chunk send: stream-1 only sent +2M (total 7M) out of 10M chunk, then requests 1M next_chunk -> footprint shrinks 15M -> 8M!
        r2 = tracker.recheck_midstream_transfer(
            "stream-1", 3_500_000, 3_500_000, 1_000_000, now + timedelta(seconds=3), hotspot
        )
        self.assertTrue(r2.allow_continue)
        self.assertEqual(tracker.reserved_in_flight_bytes, 8_000_000)

        # Claim stream-2 with large initial reservation 20M (385M + 8M + 20M = 413M), observe only 6M, then request 105M (projected 504M > 500M cap) -> paused & shrinks 20M -> 6M!
        c2 = tracker.try_claim_task("stream-2", 10_000_000, 10_000_000, now + timedelta(seconds=4), hotspot)
        self.assertTrue(c2.accepted)
        self.assertEqual(tracker.reserved_in_flight_bytes, 28_000_000)

        paused = tracker.recheck_midstream_transfer(
            "stream-2", 3_000_000, 3_000_000, 105_000_000, now + timedelta(seconds=5), hotspot
        )
        self.assertFalse(paused.allow_continue)
        self.assertEqual(paused.action, "PAUSE_AND_CHECKPOINT_OUTBOX")
        # stream-1 (8M) + stream-2 (shrunk from 20M to 6M observed) = 14M (zero unsent leak!)
        self.assertEqual(tracker.reserved_in_flight_bytes, 14_000_000)

        # Abort/release stream-2 settles only its 6M observed bytes cleanly
        aborted_dec = tracker.abort_or_release_task("stream-2", now + timedelta(seconds=6), hotspot)
        self.assertFalse(aborted_dec.anomaly_detected)
        self.assertEqual(tracker.used_total_bytes, 391_000_000)
        self.assertEqual(tracker.reserved_in_flight_bytes, 8_000_000)

    def test_section7_d2_f03_nic_counter_and_task_settlement_zero_double_attribution(self) -> None:
        """D2-F03: Reconcile NIC counter deltas and task settlement in either arrival order without 200% double-billing,
        and prevent concurrent staggered timestamps from causing false clock-rollback lockouts."""
        hotspot = _valid_hotspot_probe()
        now = datetime(2026, 12, 20, 16, 0, 0, tzinfo=BEIJING_TZ)

        # Order A: NIC counter observes 12M (10M task + 2M OS framing) BEFORE settle_task(10M)
        t_a = HotspotBudgetTracker("worker-nic-order-a", now, used_tx_bytes=190_000_000, used_rx_bytes=190_000_000)
        # Baseline NIC at 100M/100M, then 10M pre-claim non-task NIC traffic -> used becomes 390M
        t_a.record_nic_counter_sample(now, 100_000_000, 100_000_000, hotspot, nic_boot_epoch="boot-a")
        t_a.record_nic_counter_sample(
            now + timedelta(seconds=1), 105_000_000, 105_000_000, hotspot, nic_boot_epoch="boot-a"
        )
        self.assertEqual(t_a.used_total_bytes, 390_000_000)

        # Claim 10M task; pre-claim 10M NIC traffic MUST NOT be absorbed by this later task!
        self.assertTrue(t_a.try_claim_task("job-a", 5_000_000, 5_000_000, now + timedelta(seconds=2), hotspot).accepted)
        # NIC advances by +12M (6M tx + 6M rx = 10M task + 2M OS overhead) while job-a is active
        t_a.record_nic_counter_sample(
            now + timedelta(seconds=3), 111_000_000, 111_000_000, hotspot, nic_boot_epoch="boot-a"
        )
        self.assertEqual(t_a.used_total_bytes, 402_000_000)
        # Task confirms 10M midstream -> overlap deduplicated in reserved_in_flight_bytes!
        mid_a = t_a.recheck_midstream_transfer(
            "job-a", 5_000_000, 5_000_000, 0, now + timedelta(seconds=4), hotspot
        )
        self.assertEqual(mid_a.guard_decision.effective_committed_bytes, 402_000_000)
        # Settle job-a at 10M -> used_total_bytes MUST stay 402,000,000 (NOT 412,000,000)!
        fin_a = t_a.settle_task("job-a", 5_000_000, 5_000_000, now + timedelta(seconds=5), hotspot)
        self.assertFalse(fin_a.anomaly_detected)
        self.assertEqual(t_a.used_total_bytes, 402_000_000)
        self.assertEqual(fin_a.effective_committed_bytes, 402_000_000)

        # Order B: settle_task(10M) arrives BEFORE NIC counter sample (+12M)
        t_b = HotspotBudgetTracker("worker-nic-order-b", now, used_tx_bytes=195_000_000, used_rx_bytes=195_000_000)
        t_b.record_nic_counter_sample(now, 100_000_000, 100_000_000, hotspot, nic_boot_epoch="boot-b")
        self.assertTrue(t_b.try_claim_task("job-b", 5_000_000, 5_000_000, now + timedelta(seconds=1), hotspot).accepted)
        fin_b = t_b.settle_task("job-b", 5_000_000, 5_000_000, now + timedelta(seconds=2), hotspot)
        self.assertEqual(t_b.used_total_bytes, 400_000_000)
        # Now NIC sample arrives with +12M (6M tx + 6M rx): 10M already settled, only +2M OS overhead added -> 402,000,000!
        nic_b = t_b.record_nic_counter_sample(
            now + timedelta(seconds=3), 106_000_000, 106_000_000, hotspot, nic_boot_epoch="boot-b"
        )
        self.assertFalse(nic_b.anomaly_detected)
        self.assertEqual(t_b.used_total_bytes, 402_000_000)

    def test_section7_d2_f03_cross_day_restart_and_mode_switch_integrity(self) -> None:
        """D2-F03: Preserve accurate accounting across UTC+8 midnight rollover, snapshot restart / concurrent file
        transactions, and METERED_HOTSPOT <-> UNMETERED mode switches."""
        hotspot = _valid_hotspot_probe()
        office = _valid_unmetered_wired_probe()

        # 1. Cross-day UTC+8 rollover with partially observed stream (40M on Day 1, 10M on Day 2)
        day1_late = datetime(2026, 12, 20, 23, 58, 0, tzinfo=BEIJING_TZ)
        t_day = HotspotBudgetTracker("worker-cross-day", day1_late, used_tx_bytes=200_000_000, used_rx_bytes=200_000_000)
        t_day.record_nic_counter_sample(day1_late, 1_000_000, 1_000_000, hotspot, nic_boot_epoch="boot-d")
        self.assertTrue(
            t_day.try_claim_task("overnight-stream", 25_000_000, 25_000_000, day1_late, hotspot).accepted
        )
        # Observe 40M on Day 1
        r_d1 = t_day.recheck_midstream_transfer(
            "overnight-stream", 20_000_000, 20_000_000, 5_000_000, day1_late + timedelta(seconds=30), hotspot
        )
        self.assertTrue(r_d1.allow_continue)

        # Roll across Beijing midnight (00:01+08:00 Day 2): Day 1's 40M MUST NOT charge Day 2; only 10M unsent carries!
        day2_early = datetime(2026, 12, 21, 0, 1, 0, tzinfo=BEIJING_TZ)
        d2_eval = t_day.evaluate(day2_early, hotspot)
        self.assertEqual(t_day.accounting_day_beijing, "2026-12-21")
        self.assertEqual(d2_eval.used_bytes, 0)
        self.assertEqual(d2_eval.reserved_in_flight_bytes, 10_000_000)

        # Settle total 50M (25M tx + 25M rx) on Day 2 -> Day 2 used_total_bytes == 10,000,000 (NOT 50,000,000)!
        d2_fin = t_day.settle_task("overnight-stream", 25_000_000, 25_000_000, day2_early + timedelta(seconds=10), hotspot)
        self.assertFalse(d2_fin.anomaly_detected)
        self.assertEqual(t_day.used_total_bytes, 10_000_000)

        # 2. Mode switch METERED_HOTSPOT -> UNMETERED (2 GB download) -> METERED_HOTSPOT must NOT charge 2 GB to hotspot!
        t_ms = HotspotBudgetTracker("worker-modeswitch", day2_early)
        t_ms.record_nic_counter_sample(day2_early, 10_000_000, 10_000_000, hotspot, nic_boot_epoch="boot-m")
        t_ms.record_nic_counter_sample(
            day2_early + timedelta(seconds=10), 12_000_000, 13_000_000, hotspot, nic_boot_epoch="boot-m"
        )
        self.assertEqual(t_ms.used_total_bytes, 5_000_000)
        # Switch to UNMETERED office wired and transfer 2 GB
        t_ms.evaluate(day2_early + timedelta(seconds=20), office)
        t_ms.record_nic_counter_sample(
            day2_early + timedelta(seconds=30), 112_000_000, 2_013_000_000, office, nic_boot_epoch="boot-m"
        )
        self.assertEqual(t_ms.used_total_bytes, 5_000_000)
        # Switch back to METERED_HOTSPOT: first sample re-anchors baseline (+0), second sample charges only new hotspot delta (+1M)!
        t_ms.record_nic_counter_sample(
            day2_early + timedelta(seconds=40), 112_000_000, 2_013_000_000, hotspot, nic_boot_epoch="boot-m"
        )
        self.assertEqual(t_ms.used_total_bytes, 5_000_000)
        t_ms.record_nic_counter_sample(
            day2_early + timedelta(seconds=50), 112_500_000, 2_013_500_000, hotspot, nic_boot_epoch="boot-m"
        )
        self.assertEqual(t_ms.used_total_bytes, 6_000_000)

        # 3. Process restart (save_snapshot -> load_snapshot) & locked_snapshot_transaction preserve chunk occupancy
        with tempfile.TemporaryDirectory() as tmp:
            snap_file = Path(tmp) / "hotspot_state.json"
            t_p = HotspotBudgetTracker(
                "worker-persist-chunk",
                day2_early,
                used_tx_bytes=240_000_000,
                used_rx_bytes=240_000_000,
            )
            t_p.try_claim_task("p-A", 2_500_000, 2_500_000, day2_early, hotspot)
            t_p.try_claim_task("p-B", 2_500_000, 2_500_000, day2_early, hotspot)
            t_p.recheck_midstream_transfer(
                "p-A", 2_500_000, 2_500_000, 10_000_000, day2_early + timedelta(seconds=1), hotspot
            )
            t_p.save_snapshot(snap_file)

            reloaded = HotspotBudgetTracker.load_snapshot(snap_file, expected_subject_id="worker-persist-chunk")
            self.assertEqual(reloaded.reserved_in_flight_bytes, 20_000_000)
            # After restart, p-B requesting 10M MUST STILL be blocked at 500,000,000 B!
            pb_after = reloaded.recheck_midstream_transfer(
                "p-B", 2_500_000, 2_500_000, 10_000_000, day2_early + timedelta(seconds=2), hotspot
            )
            self.assertFalse(pb_after.allow_continue)
            self.assertEqual(pb_after.projected_committed_bytes, 510_000_000)

            # Cross-thread file-locked snapshot transaction check
            snap_tx_file = Path(tmp) / "tx_hotspot_state.json"
            t_init = HotspotBudgetTracker(
                "worker-tx-lock",
                day2_early,
                used_tx_bytes=240_000_000,
                used_rx_bytes=240_000_000,
            )
            t_init.try_claim_task("tx-A", 2_500_000, 2_500_000, day2_early, hotspot)
            t_init.try_claim_task("tx-B", 2_500_000, 2_500_000, day2_early, hotspot)
            t_init.save_snapshot(snap_tx_file)

            def _tx_worker(rid: str):
                with HotspotBudgetTracker.locked_snapshot_transaction(
                    snap_tx_file, expected_subject_id="worker-tx-lock"
                ) as trk:
                    ts_call = trk.last_observed_at_utc + timedelta(milliseconds=10)
                    return trk.recheck_midstream_transfer(rid, 2_500_000, 2_500_000, 10_000_000, ts_call, hotspot)

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                tx_res = [pool.submit(_tx_worker, "tx-A").result(), pool.submit(_tx_worker, "tx-B").result()]
            self.assertEqual([r.allow_continue for r in tx_res].count(True), 1)
            self.assertEqual([r.allow_continue for r in tx_res].count(False), 1)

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

    def test_section8_d2_f05_backup_321_physical_medium_fault_domain_and_offsite_separation(self) -> None:
        """D2-F05 ①: Strictly separate physical storage medium, independent fault domain, logical storage tier,
        independent host, and offsite isolation; forbid spoofing fault domains by changing logical tier labels."""
        base = _valid_321_backup_record()

        # Positive structured 5-dimension declaration -> PASS
        rich = copy.deepcopy(base)
        rich["primary_anchor_site_id"] = "site-ap-seoul-1"
        rich["copies"][0].update(
            physical_medium_id="nvme-vol-oci161-root",
            physical_medium_type="CLOUD_BLOCK_VOLUME",
            storage_tier="hot",
            site_id="site-ap-seoul-1",
            storage_path="/var/lib/hub/live",
        )
        rich["copies"][1].update(
            physical_medium_id="s3-bucket-ap-tokyo-vault",
            physical_medium_type="OBJECT_STORAGE",
            storage_tier="warm",
            site_id="site-ap-tokyo-1",
            storage_path="/backups/offsite-a",
        )
        rich["copies"][2].update(
            physical_medium_id="cold-nvme-pc-home-01",
            physical_medium_type="REMOVABLE_COLD_DRIVE",
            storage_tier="cold",
            site_id="site-cn-hz-home",
            storage_path="D:/cold-mirror/hub",
        )
        res_rich = evaluate_encrypted_backup_321_contract(rich)
        self.assertTrue(res_rich.valid, res_rich.violations)
        self.assertTrue(res_rich.overall_ready)

        # Negative 1: Same fault_domain_id across all 3 copies with DIFFERENT media_or_tier labels MUST FAIL!
        bad_same_fd_diff_labels = copy.deepcopy(base)
        for idx, cp in enumerate(bad_same_fd_diff_labels["copies"]):
            cp["fault_domain_id"] = "fd-shared-single-san"
            cp["media_or_tier"] = f"logical_volume_label_{idx}"
        res_n1 = evaluate_encrypted_backup_321_contract(bad_same_fd_diff_labels)
        self.assertFalse(res_n1.valid)
        self.assertTrue(
            any("INSUFFICIENT_INDEPENDENT_FAULT_DOMAINS" in v for v in res_n1.violations),
            res_n1.violations,
        )

        # Negative 2: Same physical_medium_id claiming two different fault_domain_id values MUST FAIL!
        bad_same_phys_diff_fd = copy.deepcopy(rich)
        bad_same_phys_diff_fd["copies"][1]["physical_medium_id"] = "nvme-vol-oci161-root"
        bad_same_phys_diff_fd["copies"][1]["fault_domain_id"] = "fd-pretend-independent"
        res_n2 = evaluate_encrypted_backup_321_contract(bad_same_phys_diff_fd)
        self.assertFalse(res_n2.valid)
        self.assertTrue(
            any("SAME_PHYSICAL_MEDIUM_CANNOT_SPAN_FAULT_DOMAINS" in v for v in res_n2.violations),
            res_n2.violations,
        )

        # Negative 3: Same host + same fault domain changing legacy media_or_tier labels to fake 3 copies MUST FAIL!
        bad_same_host_fd_spoof = copy.deepcopy(base)
        bad_same_host_fd_spoof["copies"][1]["host_id"] = "oci-161"
        bad_same_host_fd_spoof["copies"][1]["fault_domain_id"] = "fd-anchor-nvme"
        bad_same_host_fd_spoof["copies"][1]["media_or_tier"] = "different_logical_archive_folder"
        bad_same_host_fd_spoof["copies"][1]["is_offsite"] = False
        res_n3 = evaluate_encrypted_backup_321_contract(bad_same_host_fd_spoof)
        self.assertFalse(res_n3.valid)
        self.assertTrue(
            any("SAME_HOST_FAULT_DOMAIN_LOGICAL_LABEL_SPOOFING" in v for v in res_n3.violations),
            res_n3.violations,
        )

        # Negative 4: Logical tier keyword ('hot'/'cold'/'archive_dir') used as fault_domain_id or physical_medium_id MUST FAIL!
        bad_tier_as_fd = copy.deepcopy(rich)
        bad_tier_as_fd["copies"][0]["fault_domain_id"] = "hot"
        bad_tier_as_fd["copies"][1]["physical_medium_id"] = "archive_dir"
        res_n4 = evaluate_encrypted_backup_321_contract(bad_tier_as_fd)
        self.assertFalse(res_n4.valid)
        self.assertTrue(any("LOGICAL_TIER_CANNOT_BE_FAULT_DOMAIN" in v for v in res_n4.violations), res_n4.violations)
        self.assertTrue(
            any("LOGICAL_TIER_CANNOT_BE_PHYSICAL_MEDIUM" in v for v in res_n4.violations), res_n4.violations
        )

        # Negative 5: Offsite copy sharing primary host, primary fault domain, or primary site_id MUST FAIL!
        bad_offsite_same_site = copy.deepcopy(rich)
        bad_offsite_same_site["copies"][1]["site_id"] = "site-ap-seoul-1"
        bad_offsite_same_site["copies"][2]["fault_domain_id"] = "fd-anchor-nvme"
        res_n5 = evaluate_encrypted_backup_321_contract(bad_offsite_same_site)
        self.assertFalse(res_n5.valid)
        self.assertTrue(any("OFFSITE_COPY_SHARES_PRIMARY_SITE" in v for v in res_n5.violations), res_n5.violations)
        self.assertTrue(
            any("OFFSITE_COPY_SHARES_PRIMARY_FAULT_DOMAIN" in v for v in res_n5.violations), res_n5.violations
        )

        # Negative 6: Single host across all copies (even with 3 distinct disks & fault domains) cannot satisfy >= 2 hosts / offsite!
        bad_single_host = copy.deepcopy(rich)
        for cp in bad_single_host["copies"]:
            cp["host_id"] = "oci-161"
            cp["is_offsite"] = False
        res_n6 = evaluate_encrypted_backup_321_contract(bad_single_host)
        self.assertFalse(res_n6.valid)
        self.assertTrue(any("INSUFFICIENT_INDEPENDENT_HOSTS" in v for v in res_n6.violations), res_n6.violations)

    def test_section7_d2_new_03_08_cross_task_nic_ceiling_800mb_poc_and_backup_edge_hardening(self) -> None:
        """D2-NEW-03 & D2-NEW-08: Prevent cross-task pre-claim NIC delta subsidy (800 MB PoC) and fail-open backup edges."""
        t0 = datetime(2026, 12, 20, 4, 0, 0, tzinfo=timezone.utc)
        hp = _valid_hotspot_probe()
        tracker = HotspotBudgetTracker("xffhj-nic-ceiling-guard", t0)

        # Anchor initial NIC baseline at 0
        tracker.record_nic_counter_sample(t0, 0, 0, hp, nic_boot_epoch="boot-ceil-1")

        # 1. tiny-A claims 10 KB on METERED_HOTSPOT at t+1s
        c_tiny = tracker.try_claim_task("tiny-A", 5_000, 5_000, t0 + timedelta(seconds=1), hp)
        self.assertTrue(c_tiny.accepted)

        # 2. OS/non-worker process consumes 400,000,000 B on hotspot at t+2s
        d_nic = tracker.record_nic_counter_sample(
            t0 + timedelta(seconds=2), 400_000_000, 0, hp, nic_boot_epoch="boot-ceil-1"
        )
        self.assertEqual(d_nic.used_bytes, 400_000_000)

        # 3. Post-NIC-sample task big-1 claims and settles 90,000,000 B (had ZERO bytes in t+2s's NIC sample!)
        c_big1 = tracker.try_claim_task("big-1", 90_000_000, 0, t0 + timedelta(seconds=3), hp)
        self.assertTrue(c_big1.accepted)
        s_big1 = tracker.settle_task("big-1", 90_000_000, 0, t0 + timedelta(seconds=4), hp)
        # Must NOT absorb t+2s's pre-claim NIC delta; used_bytes must advance to 490,000,000 B!
        self.assertEqual(s_big1.used_bytes, 490_000_000)

        # 4. Subsequent 90 MB task big-2 MUST be rejected because 490M + 10KB + 90M > 500,000,000 B!
        c_big2 = tracker.try_claim_task("big-2", 90_000_000, 0, t0 + timedelta(seconds=5), hp)
        self.assertFalse(c_big2.accepted)
        self.assertIn("REJECT_ESTIMATED_TASK_OVER_REMAINING_BUDGET", c_big2.reason)

        # 5. Single-task idle checkpoint (`obs=0` after OS NIC delta) clamps its NIC ceiling to 0
        tracker2 = HotspotBudgetTracker("xffhj-idle-checkpoint", t0)
        tracker2.record_nic_counter_sample(t0, 0, 0, hp, nic_boot_epoch="boot-ceil-2")
        self.assertTrue(tracker2.try_claim_task("run-idle", 60_000_000, 0, t0 + timedelta(seconds=1), hp).accepted)
        tracker2.record_nic_counter_sample(
            t0 + timedelta(seconds=2), 400_000_000, 0, hp, nic_boot_epoch="boot-ceil-2"
        )
        # At t+3s, run-idle reports obs=0 (proving 0 bytes of t+2s's 400M NIC delta belonged to run-idle) and requests 50M
        rc_idle = tracker2.recheck_midstream_transfer(
            "run-idle", 0, 0, 50_000_000, t0 + timedelta(seconds=3), hp
        )
        self.assertTrue(rc_idle.allow_continue)
        s_idle = tracker2.settle_task("run-idle", 50_000_000, 0, t0 + timedelta(seconds=4), hp)
        self.assertEqual(s_idle.used_bytes, 450_000_000)

        # 6. D2-NEW-08: Missing/unknown pc_cold_mirror_pull.network_cost_mode, missing offsite site_id, wired BSSID spoof, empty Wi-Fi adapter
        bad_cold_mode = _valid_321_backup_record()
        del bad_cold_mode["pc_cold_mirror_pull"]["network_cost_mode"]
        ev_cold = evaluate_encrypted_backup_321_contract(bad_cold_mode)
        self.assertFalse(ev_cold.valid)
        self.assertTrue(
            any("INVALID_OR_MISSING_COLD_PULL_NETWORK_MODE" in v for v in ev_cold.violations),
            ev_cold.violations,
        )

        bad_offsite_no_site = _valid_321_backup_record()
        bad_offsite_no_site["copies"][0]["site_id"] = "site-primary"
        ev_site = evaluate_encrypted_backup_321_contract(bad_offsite_no_site)
        self.assertFalse(ev_site.valid)
        self.assertTrue(any("OFFSITE_COPY_MISSING_SITE_ID" in v for v in ev_site.violations), ev_site.violations)

        # Wired adapter spoofing trusted BSSID on tether gateway subnet MUST still trigger veto!
        wired_spoof = NetworkProbeSnapshot(
            is_wired_ethernet=True,
            adapter_description="Intel Ethernet Controller I225-V",
            bssid="aa:bb:cc:dd:ee:01",
            gateway_ip="172.20.10.1",
            os_cost_type="Unrestricted",
            risk_telemetry_complete=True,
        )
        dec_wired_spoof = evaluate_hotspot_guard(wired_spoof, trusted_router_bssids={"aa:bb:cc:dd:ee:01"})
        self.assertEqual(dec_wired_spoof.network_cost_mode, "METERED_HOTSPOT")
        self.assertTrue(dec_wired_spoof.veto_triggered)

        # Wi-Fi probe with whitespace-only adapter_description MUST fail closed to METERED_HOTSPOT
        wifi_blank_adapter = NetworkProbeSnapshot(
            is_wired_ethernet=False,
            adapter_description="   ",
            ssid="xiefeifeihu-5G",
            gateway_ip="192.168.1.1",
            os_cost_type="Unrestricted",
            risk_telemetry_complete=True,
        )
        dec_blank_wifi = evaluate_hotspot_guard(wifi_blank_adapter)
        self.assertEqual(dec_blank_wifi.network_cost_mode, "METERED_HOTSPOT")


if __name__ == "__main__":
    unittest.main()
