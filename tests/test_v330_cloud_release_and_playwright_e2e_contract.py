"""Section 九–十一: v3.3.0 Cloud Anchor Remote Release, Discovery-Driven Playwright E2E & v3.2.x Compatibility Tests.

Covers all 11 mandatory categories:
 1. Valid legacy v3.2.x records (zero cloud/Playwright/quota/retired-Local-CPA fields required + zero breaking schema diff)
 2. Valid new v3.3.0 Cloud Anchor 8-step remote release & STD-015 §6 Playwright real user journey E2E records
 3. Missing required fields & anti-downgrade when version/target fields are omitted
 4. Conflicting fields (false zero-downtime, unverified auto-rollback, image==DB rollback, insecure SSH host check)
 5. Fake PASS (rollback reported as release PASS, candidate port as live PASS, stale ONLINE / false OFFLINE cards,
    remote loopback dead links, bare :latest/:prev digests, UI bypass, ledger wipe / dangling quota)
 6. NOT_APPLICABLE scenarios (non-UI backend, pure local desktop/WSL, non-quota consumer)
 7. Failure recovery (precheck abort with zero cutover, post-cutover auto-rollback 3-way re-verify, failed rollback)
 8. Unauthorized auto-release (TIER_2_INFRA_OR_COST or AUTO_RELEASE_ON_VERIFY_PASS=false / omitted)
 9. Forged D2 / Owner approval (coding agent self-approval, bare booleans, fixture provenance, human_accepted=True)
10. Container UNVERIFIABLE_NO_GIT honest reporting vs release-gate protection
11. Formal vs simulated evidence confusion (SIMULATED_FIXTURE / CANDIDATE_ISOLATED / undeclared mock inference)
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.standards_sync.core import deep_diff_schema
from tools.validate_approval_contract import validate_approval_record
from tools.validate_personal_local import (
    CLOUD_ANCHOR_8_STEPS,
    REQUIRED_DISCOVERY_COUNTEREXAMPLES,
    validate,
    validate_playwright_user_journey,
    validate_release_audit_record,
)
from tools.validate_two_stage_release import validate_record as validate_two_stage_record

SHA_TARGET = "a" * 40
SHA_PREV = "b" * 40
DIG_TARGET = "sha256:" + "1" * 64
DIG_PREV = "sha256:" + "2" * 64
MAIN_V322_BASE = "91b13230e8be2866866b55f15f982ecf0c67d6fc"


def make_legacy_v32x_local_project() -> dict:
    return {
        "id": "ai-engineering-hub",
        "release_profile": "PERSONAL_LOCAL",
        "deployment_kind": "SERVICE",
    }


def make_legacy_v32x_local_record(*, ui_changed: bool = True) -> dict:
    names = ["unit", "contract", "integration", "secrets"]
    if ui_changed:
        names.append("browser")
    names.extend(["merge", "push", "rollback_ready", "deploy", "health", "live", "core"])
    rec = {
        "project_id": "ai-engineering-hub",
        "head": SHA_TARGET,
        "previous_commit": SHA_PREV,
        "tested_commit": SHA_TARGET,
        "remote_main": SHA_TARGET,
        "build_commit": SHA_TARGET,
        "live_commit": SHA_TARGET,
        "ui_changed": ui_changed,
        "read_only": True,
        "health_path": "/health",
        "runs": [
            {"name": n, "command": f"python scripts/run_{n}.py", "log_ref": f"logs/{n}.log", "exit_code": 0}
            for n in names
        ],
    }
    if not ui_changed:
        rec["diff_ref"] = "logs/git-diff-no-ui.txt"
    return rec


def make_valid_playwright_journey(*, topology: str = "REMOTE_PRIVATE_OR_CLOUD") -> dict:
    is_remote = topology == "REMOTE_PRIVATE_OR_CLOUD"
    entry_url = "https://hub.in.private" if is_remote else "http://127.0.0.1:18090"
    api_semantics = "REMOTE_SERVER_ENDPOINT" if is_remote else "LEGITIMATE_LOCAL_SERVICE"
    return {
        "applicability": "APPLICABLE",
        "access_topology": topology,
        "execution_environment": "LIVE_PRODUCTION",
        "ui_navigation_enforced": True,
        "api_usage_boundary": "SETUP_AND_INDEPENDENT_POST_VERIFY_ONLY",
        "status_cards": [
            {
                "card_id": "cloud-cpa-gateway",
                "rendered_state": "ONLINE",
                "observer": "hub-control-plane",
                "observed_at": "2026-12-20T06:10:00Z",
                "source": "/api/runtime/health",
                "underlying_condition": "HEALTHY_FRESH",
                "is_stale": False,
            },
            {
                "card_id": "vault-mtls-status",
                "rendered_state": "UNAUTHORIZED",
                "observer": "browser-unprivileged-session",
                "observed_at": "2026-12-20T06:10:01Z",
                "source": "/api/vault/diagnostics",
                "underlying_condition": "AUTH_FAILURE",
                "is_stale": False,
            },
            {
                "card_id": "pc-worker-01",
                "rendered_state": "STALE",
                "observer": "hub-lease-monitor",
                "observed_at": "2026-12-20T05:40:00Z",
                "source": "/api/workers/leases",
                "underlying_condition": "STALE_DATA",
                "is_stale": True,
            },
        ],
        "loopback_link_audit": {
            "applicability": "APPLICABLE",
            "checked_surfaces": ["nav", "links", "downloads", "assets", "apis", "websockets", "redirects"],
            "inspected_urls": [
                {"surface": "nav", "url": f"{entry_url}/dashboard", "deployment_semantics": api_semantics},
                {"surface": "apis", "url": f"{entry_url}/api/models", "deployment_semantics": api_semantics},
                {"surface": "apis", "url": "https://127.0.0.1:8443/v1/health", "deployment_semantics": "LOOPBACK_MTLS"},
                {"surface": "websockets", "url": "ws://127.0.0.1:19400/companion", "deployment_semantics": "BROWSER_LOCAL_AGENT"},
            ],
            "dead_loopback_links": [],
        },
        "quota_lifecycle_audit": {
            "applicability": "APPLICABLE",
            "normal_settlement_verified": True,
            "fail_or_cancel_release_verified": True,
            "timeout_reclamation_verified": True,
            "duplicate_callback_idempotent": True,
            "worker_offline_lease_recovered": True,
            "ui_matches_authoritative_ledger": True,
            "orphaned_pending_reservations": 0,
            "manual_ledger_wipe_or_db_edit_used": False,
        },
        "discovery_counterexamples": [
            {
                "category": cat,
                "status": "PASS",
                "justification_or_evidence": f"Playwright discovery trace verified {cat} cleanly",
            }
            for cat in REQUIRED_DISCOVERY_COUNTEREXAMPLES
        ],
        "production_safety": {
            "isolated_recoverable_test_data": True,
            "formal_knowledge_approved": False,
            "real_user_records_mutated": False,
            "unauthorized_paid_model_calls": 0,
            "inference_mode": "READ_ONLY_NO_INFERENCE",
        },
        "scenarios": [
            {
                "scenario_id": "E2E-CLOUD-HUB-01",
                "user_goal": "Navigate dashboard menus, filter routes, verify status cards & quota ledger persistence across reload/back",
                "entry_and_runtime_identity": f"{entry_url} | LIVE_COMMIT={SHA_TARGET} | DIGEST={DIG_TARGET}",
                "setup_actions": ["Seed isolated sandbox tenant quota via controlled setup API"],
                "core_actions": [
                    "Click visible Routing Console menu item",
                    "Search and filter active Cloud CPA route",
                    "Trigger duplicate-click idempotent sandbox probe button",
                    "Reload browser page and use browser Back/Forward navigation",
                ],
                "independent_post_verifications": ["Query authoritative quota ledger read API to confirm zero orphaned reservations"],
                "assertions": [
                    "Business route object displays accurate latency/status without NaN",
                    "Persisted state survives hard page reload and Back navigation",
                    "UI quota balance equals authoritative ledger with 0 pending reservations",
                ],
                "actual_result": "PASS",
                "failure_or_trace_ref": "traces/e2e-cloud-hub-01.zip",
                "cleanup_result": "Sandbox test reservation cleanly released and verified",
            }
        ],
    }


def make_valid_cloud_anchor_block() -> dict:
    return {
        "release_steps": [
            {
                "step": step_name,
                "executed": True,
                "status": "PASS",
                "exit_code": 0,
                "command": f"python scripts/cloud_release.py --step {step_name}",
                "log_ref": f"logs/cloud/{idx:02d}-{step_name}.log",
                "started_at": "2026-12-20T06:00:00Z",
                "finished_at": "2026-12-20T06:01:00Z",
            }
            for idx, step_name in enumerate(CLOUD_ANCHOR_8_STEPS, start=1)
        ],
        "release_identity": {
            "source_commit": SHA_TARGET,
            "tested_commit": SHA_TARGET,
            "artifact_kind": "OCI_MANIFEST_DIGEST",
            "artifact_digest": DIG_TARGET,
            "deployment_target": "CLOUD_CONTROL_ANCHOR",
            "previous_running_version": f"v0.22.0@{SHA_PREV[:12]}",
            "candidate_running_version": f"v0.23.0@{SHA_TARGET[:12]}",
            "final_running_version": f"v0.23.0@{SHA_TARGET[:12]}",
        },
        "release_mutex": {
            "deployment_target": "CLOUD_CONTROL_ANCHOR",
            "lock_holder": "oci-161-release-writer-20261220-01",
            "single_active_writer": True,
            "lock_timeout_seconds": 300,
            "crash_recovery_supported": True,
            "idempotent_retry": True,
            "preserve_verified_rollback_point": True,
            "concurrent_overwrite_detected": False,
        },
        "remote_connection": {
            "network_plane": "CONTROLLED_PRIVATE_NETWORK",
            "public_exposure_required": False,
            "host_identity_verified": True,
            "strict_host_key_checking_disabled": False,
            "least_privilege": True,
            "logs_desensitized": True,
            "connect_timeout_seconds": 15,
            "command_timeout_seconds": 120,
            "fail_exit_enforced": True,
        },
        "cutover_strategy": {
            "strategy": "SINGLE_INSTANCE_ATOMIC_CUTOVER",
            "multi_instance_capable": False,
            "candidate_precheck_passed": True,
            "cutover_executed": True,
            "zero_downtime_claimed": False,
            "brief_downtime_declared": True,
            "expected_downtime_seconds": 4,
            "service_impact_declaration": "Single-instance atomic container switch (~4s brief private control-plane pause)",
        },
        "rollback_point": {
            "convenience_alias": ":prev",
            "previous_commit": SHA_PREV,
            "previous_image_digest": DIG_PREV,
            "previous_config_revision": "compose-sha256:9f8e7d6c5b4a",
            "data_compatibility_conclusion": "BACKWARD_COMPATIBLE",
            "rollback_point_verified": True,
            "auto_rollback_claimed": True,
        },
        "data_migration_guard": {
            "has_schema_or_data_migration": False,
            "reversible": True,
            "image_rollback_equals_db_rollback": False,
            "independent_assessment_ref": None,
            "owner_authorization_status": "NOT_REQUIRED",
            "backup_restore_verified": True,
            "auto_progression_blocked": False,
        },
        "online_acceptance": {
            "candidate_entry_status": "PASS",
            "live_production_entry_status": "PASS",
            "live_entry_url": "https://hub.in.private/health",
            "is_candidate_port_substituted": False,
            "runtime_identity_verified": True,
            "observed_live_commit": SHA_TARGET,
            "rollback_triggered": False,
            "evidence_origin": "LIVE_PRODUCTION",
            "terminal_state": "RELEASE_SUCCEEDED",
        },
    }


def make_valid_v330_cloud_record() -> tuple[dict, dict]:
    project = {
        "id": "ai-engineering-hub",
        "release_profile": "PERSONAL_LOCAL",
        "deployment_kind": "SERVICE",
        "deployment_target": "CLOUD_CONTROL_ANCHOR",
        "has_web_ui": True,
        "has_quota_or_dispatch": True,
    }
    record = {
        "project_id": "ai-engineering-hub",
        "deployment_target": "CLOUD_CONTROL_ANCHOR",
        "terminal_release_state": "RELEASE_SUCCEEDED",
        "head": SHA_TARGET,
        "previous_commit": SHA_PREV,
        "tested_commit": SHA_TARGET,
        "remote_main": SHA_TARGET,
        "build_commit": SHA_TARGET,
        "live_commit": SHA_TARGET,
        "ui_changed": True,
        "read_only": True,
        "health_path": "/health",
        "entry_kind": "LIVE_PRODUCTION_ENTRY",
        "evidence_origin": "LIVE_PRODUCTION",
        "task_header": {
            "TASK_ID": "HUB-CLOUD-PATCH-01",
            "CHANGE_TIER": "TIER_1_APP_PATCH",
            "AUTO_RELEASE_ON_VERIFY_PASS": "true",
        },
        "auto_released": True,
        "cloud_anchor_release": make_valid_cloud_anchor_block(),
        "playwright_user_journey_acceptance": make_valid_playwright_journey(topology="REMOTE_PRIVATE_OR_CLOUD"),
    }
    return project, record


class TestV330CloudReleaseAndPlaywrightE2EContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rel_eng_schema = json.loads((ROOT / "schemas" / "release-engineering.schema.json").read_text(encoding="utf-8"))
        cls.runtime_acc_schema = json.loads((ROOT / "schemas" / "runtime-acceptance.schema.json").read_text(encoding="utf-8"))
        rel_val = jsonschema.validators.validator_for(cls.rel_eng_schema)(cls.rel_eng_schema)
        run_val = jsonschema.validators.validator_for(cls.runtime_acc_schema)(cls.runtime_acc_schema)
        cls.rel_v330_gate = rel_val.evolve(schema={"$ref": "#/$defs/v330_release_gate"})
        cls.run_v330_gate = run_val.evolve(schema={"$ref": "#/$defs/v330_runtime_acceptance_gate"})

    def test_00_normative_docs_and_cross_references_present(self) -> None:
        std032 = (ROOT / "standards" / "13-git-release" / "STD-032-release-engineering-contract.md").read_text(encoding="utf-8")
        std015 = (ROOT / "standards" / "12-acceptance" / "STD-015-playwright-acceptance.md").read_text(encoding="utf-8")
        std031 = (ROOT / "standards" / "12-acceptance" / "STD-031-runtime-acceptance-contract.md").read_text(encoding="utf-8")

        for state in (
            "RELEASE_SUCCEEDED",
            "RELEASE_FAILED_ROLLED_BACK",
            "RELEASE_FAILED_ROLLBACK_FAILED",
            "RUNTIME_IDENTITY_UNVERIFIABLE",
            "ACCEPTANCE_INCOMPLETE",
        ):
            self.assertIn(state, std032)
            self.assertIn(state, std031)

        self.assertIn('<a id="personal-local-cloud-anchor-remote-release"></a>', std032)
        self.assertIn("StrictHostKeyChecking=no", std032)
        self.assertIn("STD-015 §6", std032)

        self.assertIn('<a id="discovery-driven-real-user-journey"></a>', std015)
        for token in (
            "ZERO_FALSE_OFFLINE_CARDS",
            "ZERO_CROSS_MACHINE_LOOPBACK_DEAD_LINKS",
            "ZERO_UNCLOSED_DANGLING_QUOTA",
            "scenario_id",
            "cleanup_result",
        ):
            self.assertIn(token, std015)

        self.assertIn("UNVERIFIABLE_NO_GIT", std031)
        self.assertIn('<a id="cloud-anchor-and-user-journey-runtime-alignment"></a>', std031)

    # 1. Category 1: Valid legacy v3.2.x record & non-breaking schema diff
    def test_01_valid_legacy_v32x_records_and_zero_breaking_schema_diff(self) -> None:
        proj = make_legacy_v32x_local_project()
        validate(proj, make_legacy_v32x_local_record(ui_changed=True))
        validate(proj, make_legacy_v32x_local_record(ui_changed=False))

        # CLI compatibility check on v3.2.x receipt
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "engineering-manifest.yaml").write_text(
                "project:\n  id: ai-engineering-hub\n  release_profile: PERSONAL_LOCAL\n  deployment_kind: SERVICE\n",
                encoding="utf-8",
            )
            rec_path = tmp_path / "v32x-receipt.json"
            rec_path.write_text(json.dumps(make_legacy_v32x_local_record(ui_changed=False)), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "validate_personal_local.py"), str(rec_path), "--project-root", str(tmp_path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("VALID_CONTRACT", proc.stdout)

        # Verify zero breaking JSON Schema changes against v3.2.2 baseline commit (91b1323)
        for schema_rel in ("schemas/release-engineering.schema.json", "schemas/runtime-acceptance.schema.json"):
            old_raw = subprocess.check_output(
                ["git", "-C", str(ROOT), "show", f"{MAIN_V322_BASE}:{schema_rel}"],
                text=True,
                encoding="utf-8",
            )
            old_schema = json.loads(old_raw)
            new_schema = json.loads((ROOT / schema_rel).read_text(encoding="utf-8"))
            breaking, _ = deep_diff_schema(old_schema, new_schema)
            self.assertEqual(breaking, [], f"Breaking schema diff detected in {schema_rel}: {breaking}")

        # Legacy two-stage release record remains valid
        legacy_two_stage = {
            "schema_version": "1.0.0",
            "repository": "xiefeifeihu/AI-Engineering-Hub",
            "release_version": "v0.22.0",
            "target_commit": SHA_TARGET,
            "deployment_kind": "SERVICE",
            "release_task_id": "legacy-task-01",
            "pre_release": {
                "status": "PASS",
                "run_id": "pre-001",
                "tested_commit": SHA_TARGET,
                "evidence_ref": "evidence/pre/logs",
                "finished_at": "2026-12-17T08:00:00Z",
            },
            "deployment": {
                "status": "PASS",
                "run_id": "dep-001",
                "live_commit": SHA_TARGET,
                "build_commit": SHA_TARGET,
                "deployed_at": "2026-12-17T08:05:00Z",
                "identity_evidence_ref": "evidence/live/id",
                "artifact_kind": "LOCAL_DOCKER_IMAGE_ID",
                "artifact_value": DIG_TARGET,
            },
            "post_deploy": {
                "status": "PASS",
                "run_id": "post-001",
                "observed_live_commit": SHA_TARGET,
                "started_at": "2026-12-17T08:06:00Z",
                "finished_at": "2026-12-17T08:10:00Z",
                "coverage_plan_ref": "docs/TEST-ACCEPTANCE.md",
                "required_journey_ids": ["j-01"],
                "journeys": [
                    {
                        "journey_id": "j-01",
                        "status": "PASS",
                        "execution_mode": "LIVE_BROWSER",
                        "real_endpoint": "http://127.0.0.1:80",
                        "expected_outcome_ref": "docs/expected",
                        "actual_outcome_ref": "evidence/actual",
                        "evidence_ref": "evidence/trace",
                    }
                ],
                "evidence_ref": "evidence/post/report",
            },
            "tag_commit": SHA_TARGET,
            "overall_status": "PASS",
        }
        self.assertEqual(validate_two_stage_record(legacy_two_stage), [])

    # 2. Category 2: Valid new v3.3.0 Cloud Anchor + Playwright E2E record
    def test_02_valid_v330_cloud_anchor_and_playwright_e2e_record(self) -> None:
        proj, rec = make_valid_v330_cloud_record()
        validate(proj, rec)
        self.assertEqual(validate_release_audit_record(proj, rec), "RELEASE_SUCCEEDED")

        # Multi-instance rolling/blue-green zero-downtime variant also passes
        proj_bg, rec_bg = make_valid_v330_cloud_record()
        rec_bg["cloud_anchor_release"]["cutover_strategy"] = {
            "strategy": "ROLLING_OR_BLUE_GREEN",
            "multi_instance_capable": True,
            "candidate_precheck_passed": True,
            "cutover_executed": True,
            "zero_downtime_claimed": True,
            "brief_downtime_declared": False,
            "expected_downtime_seconds": 0,
        }
        validate(proj_bg, rec_bg)

    # 3. Category 3: Missing required fields & anti-downgrade when version/target omitted
    def test_03_missing_required_fields_and_anti_downgrade_protection(self) -> None:
        proj, rec = make_valid_v330_cloud_record()

        # Missing each required release_identity / rollback_point field
        for section, key in (
            ("release_identity", "source_commit"),
            ("release_identity", "tested_commit"),
            ("release_identity", "artifact_digest"),
            ("rollback_point", "previous_image_digest"),
            ("rollback_point", "previous_config_revision"),
            ("release_mutex", "lock_holder"),
        ):
            bad = copy.deepcopy(rec)
            bad["cloud_anchor_release"][section].pop(key)
            with self.subTest(missing=f"{section}.{key}"), self.assertRaises(ValueError):
                validate(proj, bad)

        # Missing observer / observed_at / source on status card
        for card_key in ("observer", "observed_at", "source"):
            bad = copy.deepcopy(rec)
            bad["playwright_user_journey_acceptance"]["status_cards"][0].pop(card_key)
            with self.subTest(missing=f"status_card.{card_key}"), self.assertRaises(ValueError):
                validate(proj, bad)

        # Missing any of the 8 scenario evidence fields
        for sc_key in (
            "scenario_id",
            "user_goal",
            "entry_and_runtime_identity",
            "core_actions",
            "assertions",
            "actual_result",
            "failure_or_trace_ref",
            "cleanup_result",
        ):
            bad = copy.deepcopy(rec)
            bad["playwright_user_journey_acceptance"]["scenarios"][0].pop(sc_key)
            with self.subTest(missing=f"scenario.{sc_key}"), self.assertRaises(ValueError):
                validate(proj, bad)

        # Anti-downgrade 1: project targets CLOUD_CONTROL_ANCHOR, record omits deployment_target & cloud_anchor_release
        downgraded_cloud = make_legacy_v32x_local_record(ui_changed=False)
        with self.assertRaises(ValueError):
            validate(proj, downgraded_cloud)

        # Anti-downgrade 2: local project manifest omits deployment_target, but runs smuggle remote ssh deploy without cloud_anchor_release
        smuggled_ssh = make_legacy_v32x_local_record(ui_changed=False)
        smuggled_ssh["runs"][7]["command"] = "ssh deploy@oci-161.private 'docker compose up -d'"
        with self.assertRaises(ValueError):
            validate(make_legacy_v32x_local_project(), smuggled_ssh)

        # Anti-downgrade 3: Cloud Anchor UI change omits playwright_user_journey_acceptance
        missing_pw = copy.deepcopy(rec)
        missing_pw.pop("playwright_user_journey_acceptance")
        with self.assertRaises(ValueError):
            validate(proj, missing_pw)

    # 4. Category 4: Conflicting fields
    def test_04_conflicting_fields_rejected(self) -> None:
        proj, rec = make_valid_v330_cloud_record()

        # Single-instance brief downtime vs false zero-downtime claim
        bad_zd = copy.deepcopy(rec)
        bad_zd["cloud_anchor_release"]["cutover_strategy"]["zero_downtime_claimed"] = True
        with self.assertRaises(ValueError):
            validate(proj, bad_zd)

        # Rolling/blue-green claimed on single-instance-only target
        bad_rolling = copy.deepcopy(rec)
        bad_rolling["cloud_anchor_release"]["cutover_strategy"]["strategy"] = "ROLLING_OR_BLUE_GREEN"
        bad_rolling["cloud_anchor_release"]["cutover_strategy"]["multi_instance_capable"] = False
        with self.assertRaises(ValueError):
            validate(proj, bad_rolling)

        # Unverified rollback point claiming auto-rollback capability
        bad_rb = copy.deepcopy(rec)
        bad_rb["cloud_anchor_release"]["rollback_point"]["rollback_point_verified"] = False
        bad_rb["cloud_anchor_release"]["rollback_point"]["auto_rollback_claimed"] = True
        with self.assertRaises(ValueError):
            validate(proj, bad_rb)

        # Schema/data migration claiming switching image equals DB rollback
        bad_mig = copy.deepcopy(rec)
        bad_mig["cloud_anchor_release"]["data_migration_guard"]["has_schema_or_data_migration"] = True
        bad_mig["cloud_anchor_release"]["data_migration_guard"]["image_rollback_equals_db_rollback"] = True
        with self.assertRaises(ValueError):
            validate(proj, bad_mig)

        # Host identity verified claimed while SSH command disables StrictHostKeyChecking
        bad_ssh = copy.deepcopy(rec)
        bad_ssh["cloud_anchor_release"]["release_steps"][2]["command"] = (
            "ssh -o StrictHostKeyChecking=no deploy@oci-161.private verify"
        )
        with self.assertRaises(ValueError):
            validate(proj, bad_ssh)

        # Concurrent writer overwrote verified rollback point
        bad_mutex = copy.deepcopy(rec)
        bad_mutex["cloud_anchor_release"]["release_mutex"]["concurrent_overwrite_detected"] = True
        with self.assertRaises(ValueError):
            validate(proj, bad_mutex)

    # 5. Category 5: Fake PASS (rollback as PASS, candidate port, stale/false-offline card, remote loopback, bare :latest/:prev, UI/quota fake)
    def test_05_fake_pass_counterexamples_rejected(self) -> None:
        proj, rec = make_valid_v330_cloud_record()

        # 5a. Rollback succeeded MUST NEVER be accepted as release PASS
        rolled_back = copy.deepcopy(rec)
        rolled_back["terminal_release_state"] = "RELEASE_FAILED_ROLLED_BACK"
        rolled_back["overall_status"] = "PASS"
        with self.assertRaises(ValueError):
            validate(proj, rolled_back)
        with self.assertRaises(ValueError):
            validate_release_audit_record(proj, rolled_back)

        # 5b. Candidate port (:8000 / :8080 / :3000) or precheck domain (*-next.in) or CANDIDATE_PRECHECK_ENTRY substituted for live PASS
        for bad_url in (
            "http://127.0.0.1:8000/health",
            "https://hub.in.private:8080/health",
            "https://hub-next.in.private/health",
        ):
            bad_live = copy.deepcopy(rec)
            bad_live["cloud_anchor_release"]["online_acceptance"]["live_entry_url"] = bad_url
            with self.subTest(bad_live_url=bad_url), self.assertRaises(ValueError):
                validate(proj, bad_live)

        bad_entry_kind = copy.deepcopy(rec)
        bad_entry_kind["entry_kind"] = "CANDIDATE_PRECHECK_ENTRY"
        with self.assertRaises(ValueError):
            validate(proj, bad_entry_kind)

        # 5c. Stale status card rendered as ONLINE; auth/CORS/probe error rendered as OFFLINE
        stale_online = copy.deepcopy(rec)
        stale_online["playwright_user_journey_acceptance"]["status_cards"][0]["is_stale"] = True
        stale_online["playwright_user_journey_acceptance"]["status_cards"][0]["rendered_state"] = "ONLINE"
        with self.assertRaises(ValueError):
            validate(proj, stale_online)

        for cond in ("AUTH_FAILURE", "CORS_BLOCKED", "STALE_DATA", "PROBE_ERROR", "BROWSER_UNREACHABLE"):
            false_offline = copy.deepcopy(rec)
            false_offline["playwright_user_journey_acceptance"]["status_cards"][1]["underlying_condition"] = cond
            false_offline["playwright_user_journey_acceptance"]["status_cards"][1]["rendered_state"] = "OFFLINE"
            with self.subTest(false_offline_condition=cond), self.assertRaises(ValueError):
                validate(proj, false_offline)

        # 5d. Remote page loopback dead link (127.0.0.1 / localhost / [::1])
        for dead_url in (
            "http://127.0.0.1:18090/api/kb",
            "ws://localhost:8000/ws",
            "http://[::1]:8799/health",
        ):
            bad_lb = copy.deepcopy(rec)
            bad_lb["playwright_user_journey_acceptance"]["loopback_link_audit"]["inspected_urls"].append(
                {"surface": "apis", "url": dead_url, "deployment_semantics": "REMOTE_SERVER_ENDPOINT"}
            )
            with self.subTest(dead_loopback_url=dead_url), self.assertRaises(ValueError):
                validate(proj, bad_lb)

        # 5e. Bare :latest or :prev as sole digest or version proof
        for bad_digest in ("ai-hub:latest", ":latest", "ai-hub:prev", ":prev"):
            bad_dig = copy.deepcopy(rec)
            bad_dig["cloud_anchor_release"]["release_identity"]["artifact_digest"] = bad_digest
            with self.subTest(bad_digest=bad_digest), self.assertRaises(ValueError):
                validate(proj, bad_dig)

        # 5f. UI bypass & manual quota ledger wipe / dangling pending reservations
        bad_ui_bypass = copy.deepcopy(rec)
        bad_ui_bypass["playwright_user_journey_acceptance"]["api_usage_boundary"] = "CORE_JOURNEY_BYPASSED"
        with self.assertRaises(ValueError):
            validate(proj, bad_ui_bypass)

        bad_quota_wipe = copy.deepcopy(rec)
        bad_quota_wipe["playwright_user_journey_acceptance"]["quota_lifecycle_audit"]["manual_ledger_wipe_or_db_edit_used"] = True
        with self.assertRaises(ValueError):
            validate(proj, bad_quota_wipe)

        bad_dangling = copy.deepcopy(rec)
        bad_dangling["playwright_user_journey_acceptance"]["quota_lifecycle_audit"]["orphaned_pending_reservations"] = 1
        with self.assertRaises(ValueError):
            validate(proj, bad_dangling)

    # 6. Category 6: NOT_APPLICABLE scenarios (non-UI, pure local, non-quota)
    def test_06_not_applicable_scenarios_valid_and_guarded(self) -> None:
        # 6a. Non-UI backend service on Cloud Anchor
        proj_non_ui = {
            "id": "headless-dispatcher",
            "release_profile": "PERSONAL_LOCAL",
            "deployment_kind": "SERVICE",
            "deployment_target": "CLOUD_CONTROL_ANCHOR",
            "has_web_ui": False,
            "has_quota_or_dispatch": False,
        }
        _, rec_non_ui = make_valid_v330_cloud_record()
        rec_non_ui["project_id"] = "headless-dispatcher"
        rec_non_ui["ui_changed"] = False
        rec_non_ui["diff_ref"] = "logs/git-diff-backend-only.log"
        rec_non_ui["playwright_user_journey_acceptance"] = {
            "applicability": "NOT_APPLICABLE",
            "not_applicable_reason": "Headless RPC service without any Web UI console",
        }
        validate(proj_non_ui, rec_non_ui)

        # Unjustified NOT_APPLICABLE or NOT_APPLICABLE when ui_changed=True MUST fail
        bad_na = copy.deepcopy(rec_non_ui)
        bad_na["playwright_user_journey_acceptance"]["not_applicable_reason"] = "  "
        with self.assertRaises(ValueError):
            validate(proj_non_ui, bad_na)

        # 6b. Pure local desktop/WSL service with legitimate local 127.0.0.1 URLs & non-quota read-only catalog
        local_journey = make_valid_playwright_journey(topology="LOCAL_LOOPBACK")
        local_journey["quota_lifecycle_audit"] = {
            "applicability": "NOT_APPLICABLE",
            "not_applicable_reason": "Read-only catalog service without quota reservation or billing ledger",
        }
        for entry in local_journey["discovery_counterexamples"]:
            if entry["category"] == "worker_offline":
                entry["status"] = "NOT_APPLICABLE"
                entry["justification_or_evidence"] = "Monolithic local service has no stateless worker pool"
        validate_playwright_user_journey(
            local_journey,
            ui_changed=True,
            has_web_ui=True,
            has_quota_or_dispatch=False,
            deployment_target="LOCAL_WSL",
            require_live_production=True,
        )

        # Quota consumer trying to mark quota_lifecycle_audit NOT_APPLICABLE MUST fail
        with self.assertRaises(ValueError):
            validate_playwright_user_journey(
                local_journey,
                ui_changed=True,
                has_web_ui=True,
                has_quota_or_dispatch=True,
                deployment_target="LOCAL_WSL",
                require_live_production=True,
            )

    # 7. Category 7: Failure recovery & all 5 terminal states
    def test_07_failure_recovery_precheck_abort_and_post_cutover_rollback(self) -> None:
        proj, rec = make_valid_v330_cloud_record()

        # 7a. Precheck failure aborts BEFORE cutover (cutover_executed=False)
        precheck_abort = copy.deepcopy(rec)
        precheck_abort["overall_status"] = "BLOCK"
        precheck_abort["terminal_release_state"] = "RELEASE_FAILED_ROLLED_BACK"
        steps = precheck_abort["cloud_anchor_release"]["release_steps"]
        steps[4]["status"] = "FAIL"  # private_entry_precheck failed
        steps[4]["exit_code"] = 1
        for idx in (5, 6):
            steps[idx]["executed"] = False
            steps[idx]["status"] = "SKIPPED_ON_UPSTREAM_FAILURE"
            steps[idx]["exit_code"] = None
        precheck_abort["cloud_anchor_release"]["cutover_strategy"]["candidate_precheck_passed"] = False
        precheck_abort["cloud_anchor_release"]["cutover_strategy"]["cutover_executed"] = False
        precheck_abort["cloud_anchor_release"]["release_identity"]["final_running_version"] = (
            precheck_abort["cloud_anchor_release"]["release_identity"]["previous_running_version"]
        )
        precheck_abort["cloud_anchor_release"]["online_acceptance"].update(
            {
                "candidate_entry_status": "FAIL",
                "live_production_entry_status": "NOT_RUN",
                "observed_live_commit": SHA_PREV,
                "rollback_triggered": False,
                "terminal_state": "RELEASE_FAILED_ROLLED_BACK",
            }
        )
        self.assertEqual(validate_release_audit_record(proj, precheck_abort), "RELEASE_FAILED_ROLLED_BACK")

        # Illegal cutover after precheck failure MUST fail closed!
        illegal_cutover = copy.deepcopy(precheck_abort)
        illegal_cutover["cloud_anchor_release"]["release_steps"][5]["executed"] = True
        illegal_cutover["cloud_anchor_release"]["release_steps"][5]["status"] = "PASS"
        illegal_cutover["cloud_anchor_release"]["release_steps"][5]["exit_code"] = 0
        illegal_cutover["cloud_anchor_release"]["cutover_strategy"]["cutover_executed"] = True
        with self.assertRaises(ValueError):
            validate_release_audit_record(proj, illegal_cutover)

        # 7b. Post-cutover failure triggers auto-rollback + 3-way re-verification (live entry, old identity, business)
        post_rb = copy.deepcopy(rec)
        post_rb["overall_status"] = "FAIL"
        post_rb["terminal_release_state"] = "RELEASE_FAILED_ROLLED_BACK"
        post_rb["cloud_anchor_release"]["release_steps"][6]["status"] = "FAIL"
        post_rb["cloud_anchor_release"]["release_steps"][6]["exit_code"] = 1
        post_rb["cloud_anchor_release"]["release_identity"]["final_running_version"] = (
            post_rb["cloud_anchor_release"]["release_identity"]["previous_running_version"]
        )
        post_rb["cloud_anchor_release"]["online_acceptance"].update(
            {
                "live_production_entry_status": "FAIL",
                "observed_live_commit": SHA_PREV,
                "rollback_triggered": True,
                "post_rollback_live_entry_verified": True,
                "post_rollback_identity_verified": True,
                "post_rollback_business_verified": True,
                "terminal_state": "RELEASE_FAILED_ROLLED_BACK",
            }
        )
        self.assertEqual(validate_release_audit_record(proj, post_rb), "RELEASE_FAILED_ROLLED_BACK")
        # Must NEVER pass release success validator!
        with self.assertRaises(ValueError):
            validate(proj, post_rb)

        # 7c. Post-cutover failure where rollback verification fails -> RELEASE_FAILED_ROLLBACK_FAILED
        rb_failed = copy.deepcopy(post_rb)
        rb_failed["terminal_release_state"] = "RELEASE_FAILED_ROLLBACK_FAILED"
        rb_failed["cloud_anchor_release"]["online_acceptance"]["terminal_state"] = "RELEASE_FAILED_ROLLBACK_FAILED"
        rb_failed["cloud_anchor_release"]["online_acceptance"]["post_rollback_business_verified"] = False
        self.assertEqual(validate_release_audit_record(proj, rb_failed), "RELEASE_FAILED_ROLLBACK_FAILED")

    # 8. Category 8: Unauthorized auto-release (TIER_2 or AUTO_RELEASE_ON_VERIFY_PASS=false / omitted)
    def test_08_unauthorized_auto_release_blocked(self) -> None:
        proj, rec = make_valid_v330_cloud_record()

        # TIER_2 declaring AUTO_RELEASE_ON_VERIFY_PASS=true MUST block
        tier2_auto = copy.deepcopy(rec)
        tier2_auto["task_header"]["CHANGE_TIER"] = "TIER_2_INFRA_OR_COST"
        tier2_auto["task_header"]["AUTO_RELEASE_ON_VERIFY_PASS"] = "true"
        with self.assertRaises(ValueError):
            validate(proj, tier2_auto)

        # Hidden TIER_2 trigger (host_systemd_modified / paid model call / irreversible migration) claiming TIER_1 auto-release MUST block
        for trigger_field, trigger_val in (
            ("host_systemd_modified", True),
            ("host_network_modified", True),
            ("cross_repo_modified", True),
            ("real_paid_model_calls", 1),
        ):
            escalated = copy.deepcopy(rec)
            escalated[trigger_field] = trigger_val
            with self.subTest(trigger=trigger_field), self.assertRaises(ValueError):
                validate(proj, escalated)

        # TIER_1 with AUTO_RELEASE_ON_VERIFY_PASS=false (or omitted) attempting auto_released=True MUST block
        auto_false = copy.deepcopy(rec)
        auto_false["task_header"]["AUTO_RELEASE_ON_VERIFY_PASS"] = "false"
        auto_false["auto_released"] = True
        with self.assertRaises(ValueError):
            validate(proj, auto_false)

        auto_omitted = copy.deepcopy(rec)
        auto_omitted["task_header"].pop("AUTO_RELEASE_ON_VERIFY_PASS")
        auto_omitted["auto_released"] = True
        with self.assertRaises(ValueError):
            validate(proj, auto_omitted)

    # 9. Category 9: Forged D2 / Owner approval rejected
    def test_09_forged_d2_and_owner_approvals_rejected(self) -> None:
        proj, rec = make_valid_v330_cloud_record()

        for forged in (
            {"human_accepted": True},
            {"owner_approved": True},
            {"d2_approved": True},
            {
                "d2_approval": {
                    "reviewer": "Antigravity",
                    "reviewer_type": "CODING_AGENT",
                    "status": "AI_APPROVED",
                    "evidence_ref": "docs/reviews/d2.json",
                }
            },
            {
                "owner_approval": {
                    "approver": "Codex",
                    "status": "OWNER_APPROVED",
                    "evidence_ref": "docs/reviews/owner.json",
                }
            },
            {
                "owner_approval": {
                    "approver": "xiefeifeihu",
                    "status": "OWNER_APPROVED",
                    "provenance": "SIMULATED_FIXTURE",
                    "evidence_ref": "docs/reviews/owner.json",
                }
            },
            {
                "owner_approval": {
                    "approver": "xiefeifeihu",
                    "status": "OWNER_APPROVED",
                    "evidence_ref": ".artifacts/tmp/forged-owner.json",
                }
            },
        ):
            bad = copy.deepcopy(rec)
            bad.update(forged)
            with self.subTest(forged=list(forged.keys())[0]), self.assertRaises(ValueError):
                validate(proj, bad)

        # Cross-check official validate_approval_contract.py rejects coding agent self-approval as well
        ok, errs = validate_approval_record(
            {
                "schema_version": "1.0.0",
                "task_id": "Std-033-TEST",
                "repository": "xiefeifeihu/AI-Engineering-Standards",
                "candidate_commit": SHA_TARGET,
                "content_sha256": DIG_TARGET,
                "decision_scope": "OWNER_MANDATORY",
                "approval_scope": "OWNER_MANDATORY",
                "reviewer_type": "CODING_AGENT",
                "review_result": "OWNER_APPROVED",
                "approval_status": "OWNER_APPROVED",
                "approved_at": "2026-12-20T06:00:00Z",
                "approval_reference": "agent://self-approved",
            }
        )
        self.assertFalse(ok)
        self.assertTrue(errs)

    # 10. Category 10: Container UNVERIFIABLE_NO_GIT honest observation vs release-gate protection
    def test_10_container_unverifiable_no_git_honest_status_and_release_gate(self) -> None:
        # Honest no-Git slim container runtime acceptance observation passes root schema
        no_git_obs = {
            "runtime_acceptance": False,
            "service": "AI-Hub",
            "version": "v0.23.0",
            "commit": "UNVERIFIED",
            "build_commit": SHA_TARGET,
            "stage": "RUNTIME_VERIFY",
            "checks_total": 5,
            "checks_pass": 5,
            "checks_fail": 0,
            "failed_components": [],
            "terminal_release_state": "RUNTIME_IDENTITY_UNVERIFIABLE",
            "runtime_identity": {
                "source_commit": SHA_TARGET,
                "build_commit": SHA_TARGET,
                "live_commit": "UNVERIFIED",
                "docker_bound": False,
                "locked_standards_commit": SHA_PREV,
                "standards_source": "CONTAINER_MOUNT_READONLY",
                "standards_actual_commit": "UNVERIFIED",
                "standards_verification_status": "UNVERIFIABLE_NO_GIT",
                "standards_verification_reason": "CONTAINER_GIT_UNAVAILABLE",
                "worktree_relation": "UNKNOWN",
                "drift_verification_status": "UNKNOWN",
            },
        }
        jsonschema.validate(instance=no_git_obs, schema=self.runtime_acc_schema)

        # Claiming runtime_acceptance=True with UNVERIFIABLE_NO_GIT and NO trusted_artifact_digest MUST fail v330 gate & validator!
        bad_no_git_pass = copy.deepcopy(no_git_obs)
        bad_no_git_pass["runtime_acceptance"] = True
        bad_no_git_pass["terminal_release_state"] = "RELEASE_SUCCEEDED"
        self.assertFalse(self.run_v330_gate.is_valid(bad_no_git_pass))

        proj, rec = make_valid_v330_cloud_record()
        rec_no_git = copy.deepcopy(rec)
        rec_no_git["runtime_identity"] = copy.deepcopy(no_git_obs["runtime_identity"])
        with self.assertRaises(ValueError):
            validate(proj, rec_no_git)

        # With verified immutable trusted_artifact_digest, container identity gate passes cleanly!
        rec_no_git_trusted = copy.deepcopy(rec_no_git)
        rec_no_git_trusted["runtime_identity"]["trusted_artifact_digest"] = DIG_TARGET
        validate(proj, rec_no_git_trusted)

    # 11. Category 11: Formal vs simulated evidence confusion
    def test_11_formal_vs_simulated_evidence_confusion_rejected(self) -> None:
        proj, rec = make_valid_v330_cloud_record()

        # Root evidence_origin = SIMULATED_FIXTURE or CANDIDATE_ISOLATED rejected for live release PASS
        for bad_origin in ("SIMULATED_FIXTURE", "CANDIDATE_ISOLATED"):
            bad = copy.deepcopy(rec)
            bad["evidence_origin"] = bad_origin
            with self.subTest(evidence_origin=bad_origin), self.assertRaises(ValueError):
                validate(proj, bad)

        # Playwright execution_environment = SIMULATED_FIXTURE or CANDIDATE_ISOLATED rejected for live release PASS
        for bad_env in ("SIMULATED_FIXTURE", "CANDIDATE_ISOLATED"):
            bad_pw = copy.deepcopy(rec)
            bad_pw["playwright_user_journey_acceptance"]["execution_environment"] = bad_env
            with self.subTest(playwright_env=bad_env), self.assertRaises(ValueError):
                validate(proj, bad_pw)

        # Mock inference declared in Playwright safety block trying to claim live_inference_claimed=True
        bad_mock_claim = copy.deepcopy(rec)
        bad_mock_claim["playwright_user_journey_acceptance"]["production_safety"]["inference_mode"] = "MOCK_DECLARED"
        bad_mock_claim["playwright_user_journey_acceptance"]["live_inference_claimed"] = True
        with self.assertRaises(ValueError):
            validate(proj, bad_mock_claim)

        # Schema v330_runtime_acceptance_gate also rejects SIMULATED_FIXTURE when runtime_acceptance=True
        sim_runtime = {
            "runtime_acceptance": True,
            "service": "AI-Hub",
            "version": "v0.23.0",
            "commit": SHA_TARGET,
            "build_commit": SHA_TARGET,
            "checks_total": 3,
            "checks_pass": 3,
            "checks_fail": 0,
            "failed_components": [],
            "evidence_origin": "SIMULATED_FIXTURE",
            "terminal_release_state": "RELEASE_SUCCEEDED",
        }
        self.assertFalse(self.run_v330_gate.is_valid(sim_runtime))


if __name__ == "__main__":
    unittest.main()
