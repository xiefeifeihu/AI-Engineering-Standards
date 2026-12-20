"""Std-033 v3.3.0 Consolidated Candidate Cross-Track & Release Isolation Contract Tests."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestStd033V330ConsolidatedCandidateContract(unittest.TestCase):
    """Cross-track consolidation invariants across Std-030, Std-031, Std-032, and Std-033."""

    def test_01_all_33_schemas_indexed_and_manifest_mirrors_identical(self) -> None:
        schema_files = sorted(p.name for p in (ROOT / "schemas").glob("*.schema.json"))
        self.assertEqual(len(schema_files), 33)
        readme_text = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("33 个标准 JSON Schema", readme_text)
        for sf in schema_files:
            self.assertIn(f"`schemas/{sf}`", readme_text, f"Missing schema in README.md index: {sf}")

        primary_manifest_schema = (ROOT / "schemas" / "engineering-manifest.schema.json").read_bytes()
        mirror_manifest_schema = (ROOT / "governance" / "engineering-manifest-schema.json").read_bytes()
        self.assertEqual(primary_manifest_schema, mirror_manifest_schema)

    def test_02_candidate_release_isolation_and_historical_tag_immutability(self) -> None:
        version_text = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        lock_data = json.loads((ROOT / "standards.lock.json").read_text(encoding="utf-8"))
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")

        # Historical immutable v3.2.0..v3.2.2 annotated tags when present in local clone
        expected_tags = {
            "v3.2.0": (
                "dc4d2e088a539a057113d6f11de50cbb867c265c",
                "837a2f00756905aceb902afb47dc36e248578bc3",
            ),
            "v3.2.1": (
                "23b3bfa41b42c4510e5be4b39537c4dbda896400",
                "51aeb136148af831503d9d8fcf0a74730fb9632a",
            ),
            "v3.2.2": (
                "2586c2f2a7eced61d52f03f5084c8a616b5da5ee",
                "badff33154eab0c3ad32f6fe5f83aff3c3c79624",
            ),
        }
        for tag_name, (exp_obj, exp_peel) in expected_tags.items():
            res_obj = subprocess.run(
                ["git", "-C", str(ROOT), "rev-parse", "--verify", f"refs/tags/{tag_name}"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            if res_obj.returncode == 0:
                self.assertEqual(res_obj.stdout.strip(), exp_obj, f"Tag object mutated for {tag_name}")
                res_peel = subprocess.run(
                    ["git", "-C", str(ROOT), "rev-parse", f"{tag_name}^{{commit}}"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=True,
                )
                self.assertEqual(res_peel.stdout.strip(), exp_peel, f"Peeled commit mutated for {tag_name}")

        # While VERSION is still locked at 3.2.2 (Std-033 candidate review boundary):
        if version_text == "3.2.2":
            self.assertEqual(lock_data["version"], "3.2.2")
            self.assertEqual(lock_data["tag"], "v3.2.2")
            self.assertEqual(lock_data["tag_object_sha"], "2586c2f2a7eced61d52f03f5084c8a616b5da5ee")
            self.assertEqual(lock_data["peeled_commit"], "badff33154eab0c3ad32f6fe5f83aff3c3c79624")
            self.assertFalse((ROOT / "docs" / "release-evidence" / "v3.3.0.json").exists())
            res_v330_tag = subprocess.run(
                ["git", "-C", str(ROOT), "rev-parse", "--verify", "refs/tags/v3.3.0"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertNotEqual(res_v330_tag.returncode, 0, "Forged local v3.3.0 tag must not exist in candidate phase")
            unreleased_block = changelog.split("## [3.2.2]", 1)[0]
            self.assertIn("TARGET_CANDIDATE_VERSION=3.3.0", unreleased_block)
            self.assertIn("RELEASE_STATUS=CANDIDATE", unreleased_block)
        elif version_text == "3.3.0":
            self.assertIn("## [3.3.0]", changelog)
            v330_ev_path = ROOT / "docs" / "release-evidence" / "v3.3.0.json"
            if not v330_ev_path.exists():
                # Pre-tag Release Commit 1: lock still points to immutable v3.2.2 until main CI mints v3.3.0 tag
                self.assertEqual(lock_data["version"], "3.2.2")
                self.assertEqual(lock_data["tag"], "v3.2.2")
            else:
                # Post-tag Reconciliation Commit 2: self-lock and official v3.3.0 annotated tag reconciled
                ev_data = json.loads(v330_ev_path.read_text(encoding="utf-8"))
                self.assertEqual(lock_data["version"], "3.3.0")
                self.assertEqual(lock_data["tag"], "v3.3.0")
                self.assertEqual(ev_data["release_tag"], "v3.3.0")
                self.assertEqual(ev_data["tag_object_sha"], lock_data["tag_object_sha"])
                self.assertEqual(ev_data["peeled_commit"], lock_data["peeled_commit"])
                res_v330_tag = subprocess.run(
                    ["git", "-C", str(ROOT), "rev-parse", "--verify", "refs/tags/v3.3.0"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                if res_v330_tag.returncode == 0:
                    self.assertEqual(res_v330_tag.stdout.strip(), lock_data["tag_object_sha"])

    def test_03_source_commit_ancestry_and_zero_mib_hotspot_regression(self) -> None:
        from tools import hotspot_traffic_guard as htg

        self.assertEqual(htg.HOTSPOT_DAILY_CAP_BYTES, 500_000_000)
        self.assertEqual(htg.HOTSPOT_WARN_80PCT_BYTES, 400_000_000)
        self.assertTrue(htg.HOTSPOT_VETO_OVERRIDES_SSID)
        self.assertEqual(htg.EVALUATOR_ROLE, "REFERENCE_POLICY_EVALUATOR")

        htg_src = (ROOT / "tools" / "hotspot_traffic_guard.py").read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r"^\s*HOTSPOT_DAILY_CAP_BYTES\s*=\s*500\s*\*\s*1024\s*\*\s*1024\b", htg_src, re.M),
            "Active HOTSPOT_DAILY_CAP_BYTES assignment must use decimal 500_000_000, not binary 500*1024*1024",
        )

        # Verify all three source HEADs are ancestors of HEAD when present in the repository object store
        for label, sha in (
            ("MAIN_BASE", "91b13230e8be2866866b55f15f982ecf0c67d6fc"),
            ("STD030_HEAD", "9303b51f77cb7b8a9c50218979039bb9bb5fef01"),
            ("STD031_HEAD", "c4ecf11ace8ea4f3d9706d535c39e5b44d9d8478"),
            ("STD032_HEAD", "bed6265fec60eec7c5b55a3961e96f4640b28c90"),
        ):
            cat = subprocess.run(
                ["git", "-C", str(ROOT), "cat-file", "-t", sha],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            if cat.returncode == 0 and cat.stdout.strip() == "commit":
                anc = subprocess.run(
                    ["git", "-C", str(ROOT), "merge-base", "--is-ancestor", sha, "HEAD"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                self.assertEqual(anc.returncode, 0, f"{label} ({sha}) must be an ancestor of consolidated HEAD")

    def test_04_cross_track_integration_guidance_tools_and_docs_consistency(self) -> None:
        from tools.standards_sync.core import resolve_runtime_standards_identity, scan_consumer_guidance_files
        from tools import hotspot_traffic_guard as htg
        from tools import validate_personal_local as vpl

        # 1. Guidance scan across AGENTS.md, CLAUDE.md, README.md must report zero hardcoded pins or machine paths
        guidance_report = scan_consumer_guidance_files(ROOT)
        self.assertEqual(guidance_report["missing"], [])
        self.assertEqual(guidance_report["findings"], [])

        # 2. Tools index & consumer protocol document all consolidated capabilities
        tools_readme = (ROOT / "tools" / "README.md").read_text(encoding="utf-8")
        self.assertIn("hotspot_traffic_guard.py", tools_readme)
        self.assertIn("validate_personal_local.py", tools_readme)
        self.assertIn("validate_shared_infra_cutover.py", tools_readme)

        consumer_proto = (ROOT / "docs" / "Standards消费端接入与工具使用协议.md").read_text(encoding="utf-8")
        self.assertIn("500,000,000", consumer_proto)
        self.assertIn("CLOUD_CONTROL_ANCHOR", consumer_proto)
        self.assertIn("STD-015 §6", consumer_proto)

        # 3. End-to-end cross-module check: no-Git container runtime identity + Tier-2 block + Hotspot decimal cap
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            proj = tmp_root / "consumer"
            proj.mkdir()
            (proj / "standards.lock.json").write_text(
                (ROOT / "standards.lock.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            lock_data = json.loads((ROOT / "standards.lock.json").read_text(encoding="utf-8"))
            std_mount = tmp_root / "readonly-standards"
            std_mount.mkdir()
            (std_mount / "VERSION").write_text(f"{lock_data['version']}\n", encoding="utf-8")

            # Host with git installed but non-git directory -> NOT_VERIFIABLE; slim container without git CLI -> UNVERIFIABLE_NO_GIT
            ri_host_nongit = resolve_runtime_standards_identity(project_root=proj, standards_root=std_mount)
            self.assertEqual(ri_host_nongit["standards_verification_status"], "NOT_VERIFIABLE")
            self.assertFalse(ri_host_nongit["release_gate_satisfied"])

            from unittest.mock import patch

            (std_mount / ".git").mkdir()
            with patch("subprocess.run", side_effect=FileNotFoundError("git binary not installed in slim container")):
                ri = resolve_runtime_standards_identity(project_root=proj, standards_root=std_mount)
            self.assertEqual(ri["standards_verification_status"], "UNVERIFIABLE_NO_GIT")
            self.assertEqual(ri["standards_verification_reason"], "CONTAINER_GIT_UNAVAILABLE")
            self.assertFalse(ri["release_gate_satisfied"])

            with self.assertRaises(ValueError):
                vpl.validate_tiered_auto_release(
                    {"id": "hub", "release_profile": "PERSONAL_LOCAL", "deployment_kind": "SERVICE"},
                    {
                        "change_tier": "TIER_2_INFRA_OR_COST",
                        "auto_release_on_verify_pass": True,
                        "auto_release_executed": True,
                    },
                )

            missing_probe = htg.evaluate_hotspot_guard(
                None,
                tx_bytes=0,
                rx_bytes=0,
                accounting_subject_id="worker-pc-01",
            )
            self.assertEqual(missing_probe.network_cost_mode, "METERED_HOTSPOT")

            hotspot_probe = htg.NetworkProbeSnapshot(
                is_wired_ethernet=False,
                adapter_description="Intel Wi-Fi 6E AX211",
                ssid="PhoneHotspot",
                gateway_ip="172.20.10.1",
                os_cost_type="Variable",
                risk_telemetry_complete=True,
            )
            denied = htg.evaluate_hotspot_guard(
                hotspot_probe,
                tx_bytes=499_999_999,
                rx_bytes=0,
                estimated_task_bytes=2,
                accounting_subject_id="worker-pc-01",
            )
            self.assertFalse(denied.can_claim_tasks)
            allowed = htg.evaluate_hotspot_guard(
                hotspot_probe,
                tx_bytes=499_999_999,
                rx_bytes=0,
                estimated_task_bytes=1,
                accounting_subject_id="worker-pc-01",
            )
            self.assertTrue(allowed.can_claim_tasks)
            self.assertEqual(allowed.remaining_budget_bytes, 1)


if __name__ == "__main__":
    unittest.main()
