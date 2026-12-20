"""Std-030: Shared AI Infrastructure Ownership & Transition Contract Tests (STD-002 v2.0.0 / v3.2.0)."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "shared-infra-ownership-transition.schema.json"
STD_002_PATH = ROOT / "standards" / "00-governance" / "STD-002-resource-ownership.md"
DEPRECATED_TUNNEL_PATH = ROOT / "deprecated" / "CLOUD-CPA-TUNNEL-DEPRECATED.md"
MIGRATION_GUIDE_PATH = ROOT / "docs" / "migration" / "MIGRATION-GUIDE-SHARED-AI-INFRA-OWNERSHIP-v3.2.0.md"
LOCK_PATH = ROOT / "standards.lock.json"


def _make_transition_payload() -> dict:
    return {
        "schema_version": "1.0.0",
        "contract_standard": "STD-002",
        "target_standards_version": "3.2.0",
        "ownership_state": "TRANSITION",
        "evaluated_at": "2026-12-16T12:00:00Z",
        "shared_ai_infrastructure": {
            "cpa-local": {
                "owner_repo": "ai-engineering-hub",
                "lifecycle_authority": "STAGED_TAKEOVER",
                "legacy_aikb_writes_disabled": True,
                "endpoint": "http://127.0.0.1:18117",
            },
            "cpa-cloud": {
                "owner_repo": "ai-engineering-hub",
                "lifecycle_authority": "STAGED_TAKEOVER",
                "legacy_aikb_writes_disabled": True,
                "endpoint": "https://cpa.in.ecarx.eu.org/v1",
            },
            "ollama": {
                "owner_repo": "ai-engineering-hub",
                "lifecycle_authority": "STAGED_TAKEOVER",
                "legacy_aikb_writes_disabled": True,
                "endpoint": "http://127.0.0.1:11434",
            },
            "shared-vault-owner": {
                "owner_repo": "ai-engineering-hub",
                "lifecycle_authority": "STAGED_TAKEOVER",
                "legacy_aikb_writes_disabled": True,
                "endpoint": "https://127.0.0.1:8443",
            },
            "shared-quota-governance": {
                "owner_repo": "ai-engineering-hub",
                "lifecycle_authority": "STAGED_TAKEOVER",
                "legacy_aikb_writes_disabled": True,
            },
        },
        "personal_knowledge_services": {
            "ai-kb-control": {
                "owner_repo": "ai-kb-infra",
                "lifecycle_authority": "EXCLUSIVE_PERSONAL_KNOWLEDGE_OWNER",
                "endpoint": "http://127.0.0.1:18090",
            },
            "ai-kb-ragflow": {
                "owner_repo": "ai-kb-infra",
                "lifecycle_authority": "EXCLUSIVE_PERSONAL_KNOWLEDGE_OWNER",
                "endpoint": "http://127.0.0.1:18080",
                "private_data_services": ["elasticsearch", "minio", "mysql", "redis"],
            },
            "personal_knowledge_assets": {
                "owner_repo": "ai-kb-infra",
                "lifecycle_authority": "EXCLUSIVE_PERSONAL_KNOWLEDGE_OWNER",
            },
            "external_ai_policy": {
                "owner_repo": "ai-kb-infra",
                "lifecycle_authority": "EXCLUSIVE_PERSONAL_KNOWLEDGE_OWNER",
                "hub_override_forbidden": True,
            },
        },
        "cloud_cpa_policy": {
            "official_endpoint": "https://cpa.in.ecarx.eu.org/v1",
            "transport_mode": "PRIVATE_DIRECT_HTTPS",
            "legacy_tunnel_status": "PERMANENTLY_DEPRECATED",
            "legacy_tunnel_restoration_forbidden": True,
            "deprecated_scripts": [
                "scripts/cpa/cloud-cpa-tunnel.cmd",
                "scripts/tunnel/cloud-cpa-tunnel.cmd",
                "scripts/tunnel/cloud-cpa-tunnel.sh",
            ],
            "forbidden_tunnel_ports": [18317, 18318],
            "active_tunnel_ports": [],
        },
        "vault_isolation": {
            "service_id": "shared-vault-owner",
            "deployment_mode": "STANDALONE_LOOPBACK_SERVICE",
            "bind_address": "127.0.0.1",
            "port": 8443,
            "mtls_required": True,
            "monotonic_revocation_enabled": True,
            "audit_log_append_only": True,
            "hub_app_plaintext_credential_mount": False,
            "symlink_privilege_expansion_detected": False,
            "compatibility_aliases": {
                "aikb_env_prefix": "AIKB_VAULT_*",
                "aikb_uri_scheme": "aikb-vault://",
                "readonly_fallback_active": True,
            },
        },
        "migration_red_lines": {
            "no_directory_relocation": True,
            "preserved_host_paths": [
                "D:\\AI-KB\\Models\\",
                "D:\\AI-KB\\Runtime\\",
                "D:\\AI-KB\\Backup\\",
                "D:\\AI-KB\\LocalConfig\\",
            ],
            "no_d_ai_infra_directory": True,
            "no_plaintext_localconfig_zip": True,
            "no_hub_plaintext_credential_mount": True,
            "no_symlink_privilege_expansion": True,
            "downstream_lock_official_annotated_tag_only": True,
        },
        "transition_criteria": {
            "owner_approvals": {
                "DECISION-STD": "IN_REVIEW",
                "DECISION-M2": "PENDING",
                "DECISION-M3": "PENDING",
                "DECISION-M4": "PENDING",
                "DECISION-M5": "PENDING",
            },
            "decoupling_tests": {
                "suite_id": "shared-infra-decoupling-t01-t10",
                "status": "NOT_RUN",
                "required_case_ids": [f"T{i:02d}" for i in range(1, 11)],
                "tests_passed": 0,
                "tests_failed": 0,
                "tests_skipped": 0,
                "evidence_ref": None,
            },
            "legacy_aikb_ops_writers_stopped": True,
            "vault_standalone_handover_verified": False,
            "no_hub_plaintext_credential_mount_verified": True,
            "cloud_cpa_direct_https_verified": True,
        },
    }


def _make_effective_payload() -> dict:
    payload = _make_transition_payload()
    payload["ownership_state"] = "EFFECTIVE"
    for entry in payload["shared_ai_infrastructure"].values():
        entry["lifecycle_authority"] = "SOLE_AUTHORITATIVE_OWNER"
    payload["vault_isolation"]["compatibility_aliases"]["readonly_fallback_active"] = False
    payload["transition_criteria"] = {
        "owner_approvals": {
            "DECISION-STD": "OWNER_APPROVED",
            "DECISION-M2": "OWNER_APPROVED",
            "DECISION-M3": "OWNER_APPROVED",
            "DECISION-M3-CPA": "OWNER_APPROVED",
            "DECISION-M3-OLLAMA": "OWNER_APPROVED",
            "DECISION-M4-VAULT": "OWNER_APPROVED",
            "DECISION-M4": "OWNER_APPROVED",
            "DECISION-M5": "OWNER_APPROVED",
        },
        "decoupling_tests": {
            "suite_id": "shared-infra-decoupling-t01-t10",
            "status": "PASS",
            "required_case_ids": [f"T{i:02d}" for i in range(1, 11)],
            "tests_passed": 10,
            "tests_failed": 0,
            "tests_skipped": 0,
            "evidence_ref": "evidence/std-030/m5/decoupling-t01-t10.json",
        },
        "legacy_aikb_ops_writers_stopped": True,
        "vault_standalone_handover_verified": True,
        "no_hub_plaintext_credential_mount_verified": True,
        "cloud_cpa_direct_https_verified": True,
        "component_smoke_evidence": {
            "cpa": {"status": "PASS", "evidence_ref": "evidence/std-030/m5/smoke-cpa.json"},
            "ollama": {"status": "PASS", "evidence_ref": "evidence/std-030/m5/smoke-ollama.json"},
            "vault": {"status": "PASS", "evidence_ref": "evidence/std-030/m5/smoke-vault.json"},
        },
    }
    return payload


class SharedInfraOwnershipContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.validators.validator_for(cls.schema).check_schema(cls.schema)

    def test_cutover_checks_components_and_snapshot(self):
        validator = jsonschema.validators.validator_for(self.schema)(self.schema)
        gate = validator.evolve(schema={"$ref": "#/$defs/effective_gate"})
        gate.validate(_make_effective_payload())
        # TRANSITION must never pass effective_gate
        self.assertFalse(gate.is_valid(_make_transition_payload()))
        # Missing/PENDING/IN_REVIEW/APPROVED_CONDITIONAL sub-decisions while composite M3/M4 is OWNER_APPROVED
        for key in ("DECISION-M3-CPA", "DECISION-M3-OLLAMA", "DECISION-M4-VAULT"):
            for status in (None, "PENDING", "IN_REVIEW", "APPROVED_CONDITIONAL"):
                with self.subTest(key=key, status=status):
                    snapshot = _make_effective_payload()
                    approvals = snapshot["transition_criteria"]["owner_approvals"]
                    if status is None:
                        del approvals[key]
                    else:
                        approvals[key] = status
                    validator.validate(snapshot)  # Historical root schema remains readable.
                    self.assertFalse(gate.is_valid(snapshot))
        # APPROVED_CONDITIONAL on DECISION-STD is traceable in TRANSITION, strictly rejected in EFFECTIVE
        cond_trans = _make_transition_payload()
        cond_trans["transition_criteria"]["owner_approvals"]["DECISION-STD"] = "APPROVED_CONDITIONAL"
        validator.validate(cond_trans)
        self.assertFalse(gate.is_valid(cond_trans))
        cond_eff = _make_effective_payload()
        cond_eff["transition_criteria"]["owner_approvals"]["DECISION-STD"] = "APPROVED_CONDITIONAL"
        self.assertFalse(validator.is_valid(cond_eff))
        self.assertFalse(gate.is_valid(cond_eff))
        # Missing or non-PASS component_smoke_evidence passes root for historical readability, fails effective_gate
        no_smoke = _make_effective_payload()
        del no_smoke["transition_criteria"]["component_smoke_evidence"]
        validator.validate(no_smoke)
        self.assertFalse(gate.is_valid(no_smoke))
        for comp in ("cpa", "ollama", "vault"):
            with self.subTest(smoke_component=comp):
                bad_smoke = _make_effective_payload()
                bad_smoke["transition_criteria"]["component_smoke_evidence"][comp]["status"] = "NOT_RUN"
                validator.validate(bad_smoke)
                self.assertFalse(gate.is_valid(bad_smoke))
        # Legacy SSH tunnel restoration rejected
        bad = _make_effective_payload()
        bad["cloud_cpa_policy"]["active_tunnel_ports"] = [18318]
        self.assertFalse(gate.is_valid(bad))

    def test_verified_docker_bridge_18318_distinguished_from_legacy_ssh_tunnel(self) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "check_shared_inference", ROOT / "tools" / "check-shared-inference.py"
        )
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)

        # Official Cloud CPA HTTPS passes; legacy tunnel endpoints rejected
        self.assertTrue(mod.validate_cloud_cpa_endpoint("https://cpa.in.ecarx.eu.org/v1")[0])
        self.assertFalse(mod.validate_cloud_cpa_endpoint("http://127.0.0.1:18317/v1")[0])
        self.assertFalse(mod.validate_cloud_cpa_endpoint("http://host.docker.internal:18318/v1")[0])

        # Verified non-SSH docker-inference-gateway.py bridge on 18318 is NOT misclassified as forbidden SSH tunnel
        cls, _ = mod.classify_port_18318_binding(
            port=18318,
            process_name="python.exe",
            cmdline="python D:\\Projects\\AI-Engineering-Hub\\scripts\\docker-inference-gateway.py --listen 18318",
            forwarding_target="127.0.0.1:18117",
            is_ssh_tunnel=False,
        )
        self.assertEqual(cls, "VERIFIED_DOCKER_BRIDGE")

        # Filename alone without verified process/target is NOT trusted (UNVERIFIED_SOURCE)
        cls_unv, _ = mod.classify_port_18318_binding(
            port=18318,
            process_name="",
            cmdline="docker-inference-gateway.py",
            forwarding_target="",
            is_ssh_tunnel=False,
        )
        self.assertEqual(cls_unv, "UNVERIFIED_SOURCE")

        # Confirmed SSH tunnel on 18318 or 18317 is FORBIDDEN_LEGACY_SSH_TUNNEL
        cls_ssh, _ = mod.classify_port_18318_binding(
            port=18318,
            process_name="ssh.exe",
            cmdline="ssh -L 18318:127.0.0.1:8317 user@vps",
            forwarding_target="vps:8317",
            is_ssh_tunnel=True,
        )
        self.assertEqual(cls_ssh, "FORBIDDEN_LEGACY_SSH_TUNNEL")

        # Verified non-SSH Docker bridge 18318 passes effective_gate when active_tunnel_ports is empty
        validator = jsonschema.validators.validator_for(self.schema)(self.schema)
        gate = validator.evolve(schema={"$ref": "#/$defs/effective_gate"})
        with_bridge = _make_effective_payload()
        with_bridge["cloud_cpa_policy"]["verified_non_ssh_docker_bridges"] = [
            {
                "port": 18318,
                "script_name": "docker-inference-gateway.py",
                "process_verified": True,
                "cmdline_verified": True,
                "traffic_target_verified": True,
                "is_ssh_tunnel": False,
                "used_as_cloud_cpa_official_endpoint": False,
            }
        ]
        gate.validate(with_bridge)

        # Unverified bridge (cmdline_verified=False) fails schema
        bad_bridge = copy.deepcopy(with_bridge)
        bad_bridge["cloud_cpa_policy"]["verified_non_ssh_docker_bridges"][0]["cmdline_verified"] = False
        self.assertFalse(gate.is_valid(bad_bridge))

    def test_legacy_owner_field_cannot_authorize_shared_infra_ops(self) -> None:
        autopilot_schema = json.loads((ROOT / "schemas" / "model-ops-autopilot.schema.json").read_text(encoding="utf-8"))
        exec_schema = json.loads((ROOT / "schemas" / "owner-action-execution.schema.json").read_text(encoding="utf-8"))

        req_legacy = {
            "record_type": "OWNER_ACTION_REQUEST",
            "request_id": "req-legacy-01",
            "action_type": "CPA_RESTART",
            "owner": "AI-KB",
            "target_resource": "cpa-local",
            "requested_by": "AI-Engineering-Hub",
            "requested_at": "2026-12-17T00:00:00Z",
            "execution_implemented": False,
            "parameters": {"resource_id": "cpa-local", "reason": "test"},
            "status": "REQUESTED",
            "reason": "legacy compatibility record",
        }
        req_hub = dict(req_legacy, owner="AI-HUB")
        req_tunnel = dict(req_hub, target_resource="cloud-cpa-tunnel")

        ap_val = jsonschema.validators.validator_for(autopilot_schema)(autopilot_schema)
        ap_gate = ap_val.evolve(schema={"$ref": "#/definitions/shared_infra_owner_authorization"})
        ap_val.validate(req_legacy)  # Historical record remains readable at root
        ap_val.validate(req_hub)
        ap_gate.validate(req_hub)
        self.assertFalse(ap_gate.is_valid(req_legacy))
        self.assertFalse(ap_gate.is_valid(req_tunnel))

        rec_legacy = {
            "record_type": "OWNER_ACTION_RECORD",
            "request_id": "rec-legacy-01",
            "action_type": "OLLAMA_PULL_MODEL",
            "safety_class": "RESOURCE_MUTATION",
            "target_resource": "ollama",
            "owner": "AI-KB",
            "requested_by": "AI-Engineering-Hub",
            "requested_at": "2026-12-17T00:00:00Z",
            "approval_state": "APPROVED",
            "idempotency_key": "idem-01",
            "execution_mode": "APPROVAL_REQUIRED",
            "attempt": 1,
            "status": "APPROVED",
            "reason_code": "MODEL_PULL",
        }
        rec_hub = dict(rec_legacy, owner="AI-HUB")
        ex_val = jsonschema.validators.validator_for(exec_schema)(exec_schema)
        ex_gate = ex_val.evolve(schema={"$ref": "#/definitions/shared_infra_owner_authorization"})
        ex_val.validate(rec_legacy)  # Historical record remains readable at root
        ex_val.validate(rec_hub)
        ex_gate.validate(rec_hub)
        self.assertFalse(ex_gate.is_valid(rec_legacy))

    def test_vault_compatibility_aliases_never_grant_aikb_ownership(self) -> None:
        bad_vault_owner = _make_transition_payload()
        bad_vault_owner["shared_ai_infrastructure"]["shared-vault-owner"]["owner_repo"] = "ai-kb-infra"
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_vault_owner, schema=self.schema)

        bad_vault_writes = _make_transition_payload()
        bad_vault_writes["shared_ai_infrastructure"]["shared-vault-owner"]["legacy_aikb_writes_disabled"] = False
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_vault_writes, schema=self.schema)

    def test_personal_local_release_facts_never_fabricate_draft_pr_untagged_or_ci_pass(self) -> None:
        from tools.generate_engineering_baseline import build_engineering_baseline
        from tools.generate_handoff import build_handoff_payload
        from tools.release_evidence import (
            detect_local_annotated_tag,
            is_verified_released_evidence,
            verify_candidate_pr_section,
        )

        current_ver = (ROOT / "VERSION").read_text(encoding="utf-8-sig").strip().lstrip("v")
        current_tag = f"v{current_ver}"
        current_tag_exists = detect_local_annotated_tag(ROOT, current_tag) is not None
        release_ev_path = ROOT / "docs" / "release-evidence" / f"v{current_ver}.json"
        has_verified_release_evidence = (
            release_ev_path.is_file()
            and is_verified_released_evidence(
                ROOT,
                release_ev_path,
                expected_version=current_ver,
                verify_local_git_tag=True,
            )[0]
        )

        ok_b, errs_b, payload_b, md_b = build_engineering_baseline(
            project_root=ROOT,
            scope="standards-release",
            allow_offline=True,
        )
        self.assertTrue(ok_b, errs_b)
        assert payload_b is not None and md_b is not None
        # No fabricated DRAFT PR in PERSONAL_LOCAL without PR
        cand_pr = payload_b["recent_ci_facts"]["details"]["candidate_pr"]
        self.assertEqual(cand_pr["candidate_pr_status"], "NO_PR")
        self.assertEqual(cand_pr["pr_state"], "NO_PR")
        self.assertFalse(cand_pr["pr_draft"])
        # CI verification status must be PASS only when verified release evidence exists, else NOT_VERIFIABLE
        expected_ci_status = "PASS" if has_verified_release_evidence else "NOT_VERIFIABLE"
        self.assertEqual(payload_b["recent_ci_facts"]["verification_status"], expected_ci_status)
        # Already-released annotated tag must NOT be described as not yet created
        self.assertIn(current_tag, md_b)
        if current_tag_exists:
            self.assertNotIn(f"尚未创建正式 `{current_tag}` Tag", md_b)
            self.assertNotIn(f"尚未合入 main 并由官方工作流签发 `{current_tag}` Tag", md_b)

            # Negative: misdescribing already-tagged current version as not created must be rejected
            tampered = md_b.replace(
                f"正式 Annotated Tag `{current_tag}` 已存在",
                f"尚未创建正式 `{current_tag}` Tag",
            )
            if tampered == md_b:
                tampered = md_b + f"\n尚未创建正式 `{current_tag}` Tag\n"
            sec_errs, _, _ = verify_candidate_pr_section(
                content=tampered,
                version_str=current_ver,
                repository="xiefeifeihu/AI-Engineering-Standards",
                project_root=ROOT,
                verify_live_pr=False,
            )
            self.assertTrue(
                any("CANDIDATE_PR_TAG_ALREADY_EXISTS_MISDESCRIBED" in e for e in sec_errs),
                f"Expected tag-misdescribed error for {current_tag}, got: {sec_errs}",
            )

        # Negative: misdescribing already-tagged immutable v3.2.0 as not created must always be rejected
        tampered_v320 = md_b + "\n尚未创建正式 `v3.2.0` Tag\n"
        sec_errs_320, _, _ = verify_candidate_pr_section(
            content=tampered_v320,
            version_str="3.2.0",
            repository="xiefeifeihu/AI-Engineering-Standards",
            project_root=ROOT,
            verify_live_pr=False,
        )
        self.assertTrue(
            any("CANDIDATE_PR_TAG_ALREADY_EXISTS_MISDESCRIBED" in e for e in sec_errs_320),
            f"Expected tag-misdescribed error for v3.2.0, got: {sec_errs_320}",
        )

        # Handoff also stays NO_PR, reflects verified release evidence or NOT_VERIFIABLE, and recognizes released tag
        ok_h, errs_h, payload_h, md_h = build_handoff_payload(
            project_root=ROOT,
            task_id="Std-030-SHARED-AI-INFRASTRUCTURE-OWNERSHIP-CONTRACT",
            allow_offline=True,
        )
        self.assertTrue(ok_h, errs_h)
        assert payload_h is not None and md_h is not None
        self.assertEqual(payload_h["version"], current_tag)
        self.assertEqual(payload_h["ci_run"]["verification_status"], expected_ci_status)
        if has_verified_release_evidence:
            self.assertIn(f"(`release_tag`)**：`{current_tag}`", md_h)
            self.assertIn("**PR 状态**：`NO_PR`", md_h)
        else:
            self.assertIn("(`candidate_pr_status`)**：`NO_PR`", md_h)
            if current_tag_exists:
                self.assertIn(f"(`LATEST_RELEASED_TAG`)**：`{current_tag}`", md_h)
                self.assertNotIn(f"尚未创建正式 `{current_tag}` Tag", md_h)

    def test_a02_invalid_release_evidence_file_never_marks_ci_pass(self) -> None:
        import shutil
        from tools.generate_engineering_baseline import build_engineering_baseline
        from tools.generate_handoff import build_handoff_payload
        from tools.release_evidence import is_verified_released_evidence

        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp) / "standards_copy"
            fake_root.mkdir(parents=True)
            for item in ("VERSION", "standards.lock.json", "engineering-manifest.yaml", "AGENTS.md", "CLAUDE.md", "GEMINI.md"):
                shutil.copy2(ROOT / item, fake_root / item)
            shutil.copytree(ROOT / "docs", fake_root / "docs")
            shutil.copytree(ROOT / "schemas", fake_root / "schemas")
            shutil.copytree(ROOT / "handoff", fake_root / "handoff")

            # Use a fresh version 3.9.9 with ONLY an invalid/unverified release-evidence file (no git tag, FAIL ci_status)
            (fake_root / "VERSION").write_text("3.9.9\n", encoding="utf-8")
            rev_dir = fake_root / "docs" / "release-evidence"
            # Remove historical evidence files so only the invalid current-version evidence exists
            for old_ev in rev_dir.glob("*.json"):
                old_ev.unlink()

            invalid_cases = [
                ("corrupt_json", "{not valid json"),
                ("candidate_not_released", json.dumps({
                    "repository": "xiefeifeihu/AI-Engineering-Standards",
                    "version": "3.9.9",
                    "release_flow_status": "CANDIDATE",
                    "ci_status": "PASS",
                })),
                ("failed_ci_status", json.dumps({
                    "repository": "xiefeifeihu/AI-Engineering-Standards",
                    "version": "3.9.9",
                    "pr_status": "NO_PR",
                    "pr_number": None,
                    "pr_run_id": None,
                    "pr_merged": False,
                    "pr_merged_by": None,
                    "release_profile": "PERSONAL_LOCAL",
                    "release_flow_status": "RELEASED",
                    "ci_status": "FAIL",
                    "windows_status": "FAIL",
                    "ubuntu_status": "PASS",
                    "main_head": "a" * 40,
                    "candidate_commit": "a" * 40,
                    "snapshot_commit": "a" * 40,
                    "last_verified_ci_commit": "a" * 40,
                    "release_tag": "v3.9.9",
                    "tag_object_sha": "b" * 40,
                    "peeled_commit": "a" * 40,
                    "push_run_id": "12345",
                    "main_ci_run_id": "12345",
                    "push_head_branch": "main",
                    "windows_job": "101",
                    "ubuntu_job": "102",
                    "tag_publish_job": "103",
                    "tag_publish_status": "PASS",
                    "test_count": 406,
                    "test_failed": 1,
                    "test_skipped": 0,
                })),
            ]

            for label, content in invalid_cases:
                with self.subTest(invalid_evidence=label):
                    ev_file = rev_dir / "v3.9.9.json"
                    ev_file.write_text(content, encoding="utf-8")
                    ok_ev, _, _ = is_verified_released_evidence(
                        fake_root, ev_file, expected_version="3.9.9", verify_local_git_tag=True
                    )
                    self.assertFalse(ok_ev, f"Invalid evidence '{label}' must never pass is_verified_released_evidence")
                    ok_b, _, payload_b, _ = build_engineering_baseline(
                        project_root=fake_root,
                        scope="standards-release",
                        allow_offline=True,
                    )
                    if ok_b and payload_b is not None:
                        self.assertNotEqual(
                            payload_b["recent_ci_facts"]["verification_status"],
                            "PASS",
                            f"Invalid release evidence file '{label}' must NEVER cause baseline CI PASS",
                        )
                    ok_h, _, payload_h, _ = build_handoff_payload(
                        project_root=fake_root,
                        task_id="Std-030-SHARED-AI-INFRASTRUCTURE-OWNERSHIP-CONTRACT",
                        allow_offline=True,
                    )
                    if ok_h and payload_h is not None:
                        self.assertNotEqual(
                            payload_h["ci_run"]["verification_status"],
                            "PASS",
                            f"Invalid release evidence file '{label}' must NEVER cause handoff CI PASS",
                        )

    def test_thin_reference_and_active_templates_forbid_legacy_shared_ops_restoration(self) -> None:
        for rel in (
            "AGENTS.md",
            "CLAUDE.md",
            "GEMINI.md",
            "docs/Standards消费端接入与工具使用协议.md",
            "templates/VIBE-CODING-TASK-PREAMBLE.md",
        ):
            txt = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("AIKB_VAULT_*", txt, f"{rel} missing Vault compatibility alias boundary")
            self.assertIn("aikb-vault://", txt, f"{rel} missing Vault URI compatibility boundary")
            self.assertNotIn("cpa-cloud: 18317", txt, f"{rel} still recommends legacy 18317 tunnel")

        tpl = (ROOT / "resources" / "PROJECT-AI-RESOURCE-PROFILE.template.md").read_text(encoding="utf-8")
        self.assertIn("https://cpa.in.ecarx.eu.org/v1", tpl)
        self.assertNotIn("127.0.0.1:18317", tpl)

        hub_reg = (ROOT / "hub" / "AI-Hub资源注册规范.md").read_text(encoding="utf-8")
        self.assertIn("https://cpa.in.ecarx.eu.org/v1", hub_reg)
        self.assertNotIn('owner: "ai-kb-infra"\n    endpoint: "http://127.0.0.1:18318"', hub_reg)

    def test_valid_transition_state_passes(self) -> None:
        payload = _make_transition_payload()
        jsonschema.validate(instance=payload, schema=self.schema)

    def test_valid_effective_state_passes(self) -> None:
        payload = _make_effective_payload()
        jsonschema.validate(instance=payload, schema=self.schema)

    def test_transition_requires_readonly_fallback_and_legacy_writes_disabled(self) -> None:
        bad_fallback = _make_transition_payload()
        bad_fallback["vault_isolation"]["compatibility_aliases"]["readonly_fallback_active"] = False
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_fallback, schema=self.schema)

        bad_writes = _make_transition_payload()
        bad_writes["shared_ai_infrastructure"]["cpa-local"]["legacy_aikb_writes_disabled"] = False
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_writes, schema=self.schema)

    def test_effective_blocks_missing_owner_approvals_or_incomplete_t01_t10(self) -> None:
        for decision_key in ("DECISION-STD", "DECISION-M2", "DECISION-M3", "DECISION-M4", "DECISION-M5"):
            with self.subTest(decision=decision_key):
                bad = _make_effective_payload()
                bad["transition_criteria"]["owner_approvals"][decision_key] = "IN_REVIEW"
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.validate(instance=bad, schema=self.schema)

        for field, bad_val in (
            ("status", "IN_PROGRESS"),
            ("tests_passed", 9),
            ("tests_failed", 1),
            ("tests_skipped", 1),
            ("evidence_ref", None),
            ("required_case_ids", [f"T{i:02d}" for i in range(1, 10)]),
        ):
            with self.subTest(decoupling_field=field):
                bad = _make_effective_payload()
                bad["transition_criteria"]["decoupling_tests"][field] = bad_val
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.validate(instance=bad, schema=self.schema)

    def test_effective_blocks_unstopped_legacy_writers_or_unverified_vault_handover(self) -> None:
        for gate_key in (
            "legacy_aikb_ops_writers_stopped",
            "vault_standalone_handover_verified",
            "no_hub_plaintext_credential_mount_verified",
            "cloud_cpa_direct_https_verified",
        ):
            with self.subTest(gate=gate_key):
                bad = _make_effective_payload()
                bad["transition_criteria"][gate_key] = False
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.validate(instance=bad, schema=self.schema)

        for vault_flag in ("monotonic_revocation_enabled", "audit_log_append_only"):
            with self.subTest(vault_flag=vault_flag):
                bad = _make_effective_payload()
                bad["vault_isolation"][vault_flag] = False
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.validate(instance=bad, schema=self.schema)

    def test_ownership_boundary_strictly_separates_hub_and_aikb(self) -> None:
        bad_hub_claims_ragflow = _make_effective_payload()
        bad_hub_claims_ragflow["personal_knowledge_services"]["ai-kb-ragflow"]["owner_repo"] = "ai-engineering-hub"
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_hub_claims_ragflow, schema=self.schema)

        bad_hub_overrides_policy = _make_effective_payload()
        bad_hub_overrides_policy["personal_knowledge_services"]["external_ai_policy"]["hub_override_forbidden"] = False
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_hub_overrides_policy, schema=self.schema)

        bad_aikb_keeps_ollama = _make_effective_payload()
        bad_aikb_keeps_ollama["shared_ai_infrastructure"]["ollama"]["owner_repo"] = "ai-kb-infra"
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_aikb_keeps_ollama, schema=self.schema)

        bad_staged_in_effective = _make_effective_payload()
        bad_staged_in_effective["shared_ai_infrastructure"]["shared-vault-owner"]["lifecycle_authority"] = "STAGED_TAKEOVER"
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_staged_in_effective, schema=self.schema)

    def test_cloud_cpa_official_endpoint_enforced_and_legacy_tunnels_rejected(self) -> None:
        for bad_endpoint in (
            "http://127.0.0.1:18317/v1",
            "http://host.docker.internal:18318/v1",
            "https://legacy-public.example.com/v1",
        ):
            with self.subTest(endpoint=bad_endpoint):
                bad = _make_effective_payload()
                bad["cloud_cpa_policy"]["official_endpoint"] = bad_endpoint
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.validate(instance=bad, schema=self.schema)

        for tunnel_ports in ([18317], [18318], [18317, 18318]):
            with self.subTest(active_tunnel_ports=tunnel_ports):
                bad = _make_transition_payload()
                bad["cloud_cpa_policy"]["active_tunnel_ports"] = tunnel_ports
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.validate(instance=bad, schema=self.schema)

        bad_restore = _make_transition_payload()
        bad_restore["cloud_cpa_policy"]["legacy_tunnel_restoration_forbidden"] = False
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_restore, schema=self.schema)

        bad_cpa_resource_ep = _make_effective_payload()
        bad_cpa_resource_ep["shared_ai_infrastructure"]["cpa-cloud"]["endpoint"] = "http://127.0.0.1:18317"
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_cpa_resource_ep, schema=self.schema)

    def test_vault_isolation_and_six_migration_red_lines_enforced(self) -> None:
        vault_violations = [
            ("bind_address", "0.0.0.0"),
            ("port", 8080),
            ("deployment_mode", "EMBEDDED_IN_HUB_APP"),
            ("mtls_required", False),
            ("hub_app_plaintext_credential_mount", True),
            ("symlink_privilege_expansion_detected", True),
        ]
        for key, bad_val in vault_violations:
            with self.subTest(vault_key=key):
                bad = _make_transition_payload()
                bad["vault_isolation"][key] = bad_val
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.validate(instance=bad, schema=self.schema)

        red_line_booleans = (
            "no_directory_relocation",
            "no_d_ai_infra_directory",
            "no_plaintext_localconfig_zip",
            "no_hub_plaintext_credential_mount",
            "no_symlink_privilege_expansion",
            "downstream_lock_official_annotated_tag_only",
        )
        for rl_key in red_line_booleans:
            with self.subTest(red_line=rl_key):
                bad = _make_effective_payload()
                bad["migration_red_lines"][rl_key] = False
                with self.assertRaises(jsonschema.ValidationError):
                    jsonschema.validate(instance=bad, schema=self.schema)

        bad_paths = copy.deepcopy(_make_effective_payload())
        bad_paths["migration_red_lines"]["preserved_host_paths"].remove("D:\\AI-KB\\LocalConfig\\")
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_paths, schema=self.schema)

    def test_normative_documents_and_lock_consistency(self) -> None:
        std002_text = STD_002_PATH.read_text(encoding="utf-8")
        for required_token in (
            "TRANSITION",
            "EFFECTIVE",
            "https://cpa.in.ecarx.eu.org/v1",
            "127.0.0.1:8443",
            "shared-vault-owner",
            "AIKB_VAULT_*",
            "aikb-vault://",
            "external_ai_policy",
            "DECISION-STD",
            "DECISION-M2",
            "DECISION-M5",
            "T01",
            "T10",
            "PERMANENTLY_DEPRECATED",
            "D:\\AI-KB\\Models\\",
            "D:\\AI-KB\\Runtime\\",
            "D:\\AI-KB\\Backup\\",
            "D:\\AI-KB\\LocalConfig\\",
            "D:\\AI-Infra\\",
            "standards.lock.json",
        ):
            self.assertIn(required_token, std002_text, f"STD-002 missing required normative token: {required_token}")

        # Ensure historical active row for cloud-cpa-tunnel.cmd is removed from STD-002
        self.assertNotIn(
            "| `cpa-cloud` | `ai-kb-infra` | `D:\\AI-KB\\Repo\\ai-kb-infra` | `scripts/cpa/cloud-cpa-tunnel.cmd` |",
            std002_text,
        )

        dep_text = DEPRECATED_TUNNEL_PATH.read_text(encoding="utf-8")
        self.assertIn("STATUS=PERMANENTLY_DEPRECATED", dep_text)
        self.assertIn("https://cpa.in.ecarx.eu.org/v1", dep_text)

        mig_text = MIGRATION_GUIDE_PATH.read_text(encoding="utf-8")
        self.assertIn("PROGRAM_ID=SHARED-AI-INFRASTRUCTURE-OWNERSHIP-MIGRATION", mig_text)
        self.assertIn("https://cpa.in.ecarx.eu.org/v1", mig_text)
        self.assertIn("127.0.0.1:8443", mig_text)

        self.assertNotIn("official locked release remains", std002_text)
        self.assertIn("docker-inference-gateway.py", std002_text)
        self.assertIn("RELEASE_STATUS=RELEASED", std002_text)
        lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
        from tools.standards_sync.core import parse_semver

        self.assertGreaterEqual(parse_semver(lock["version"]), (3, 2, 0))
        self.assertEqual(lock["tag"], f"v{lock['version']}")
        # Preserve exact immutable v3.2.0 quad either as current lock or in previous_locks
        all_locks = [lock] + list(lock.get("previous_locks") or [])
        v320_entries = [entry for entry in all_locks if entry.get("tag") == "v3.2.0"]
        self.assertEqual(len(v320_entries), 1, "Immutable v3.2.0 lock record must be preserved")
        self.assertEqual(v320_entries[0]["version"], "3.2.0")
        self.assertEqual(v320_entries[0]["tag_object_sha"], "dc4d2e088a539a057113d6f11de50cbb867c265c")
        self.assertEqual(v320_entries[0]["peeled_commit"], "837a2f00756905aceb902afb47dc36e248578bc3")

    def _load_check_shared_inference(self):
        spec = importlib.util.spec_from_file_location(
            "check_shared_inference_f02", ROOT / "tools" / "check-shared-inference.py"
        )
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        return mod

    def _make_listener_observation_envelope(
        self,
        listeners: list[dict] | None = None,
        *,
        collected_at: str = "2026-12-17T03:04:00Z",
        collector: str = "synthetic-host-listener-collector",
        scan_scope: dict | None = None,
        collection_status: str = "COMPLETE",
    ) -> dict:
        return {
            "collected_at": collected_at,
            "collector": collector,
            "scan_scope": scan_scope if scan_scope is not None else {"ports": [18317, 18318], "scope_complete": True},
            "collection_status": collection_status,
            "listeners": listeners if listeners is not None else [],
        }

    def _make_valid_bridge_observation(self) -> dict:
        return self._make_listener_observation_envelope(
            listeners=[
                {
                    "port": 18318,
                    "process_name": "python.exe",
                    "cmdline": "python D:\\Projects\\AI-Engineering-Hub\\scripts\\docker-inference-gateway.py --listen 18318",
                    "forwarding_target": "127.0.0.1:18117",
                    "is_ssh_tunnel": False,
                }
            ]
        )

    def _write_synthetic_cutover_fixture(
        self,
        evidence_root: Path,
        *,
        shared_bundle: bool = False,
        include_supplement: bool = False,
    ) -> tuple[dict, dict[str, str], dict | None, Path | None]:
        base = evidence_root / "evidence" / "std-030" / "m5"
        base.mkdir(parents=True, exist_ok=True)
        decoupling_data = {
            "suite_id": "shared-infra-decoupling-t01-t10",
            "executed_at": "2026-12-17T03:00:00Z",
            "result": "PASS",
            "status": "PASS",
            "cases": [
                {
                    "case_id": f"T{i:02d}",
                    "test_id": f"std030-decoupling-case-t{i:02d}",
                    "executed_at": "2026-12-17T03:00:00Z",
                    "result": "PASS",
                    "status": "PASS",
                }
                for i in range(1, 11)
            ],
        }
        dec_path = base / "decoupling-t01-t10.json"
        dec_path.write_text(json.dumps(decoupling_data, indent=2), encoding="utf-8")

        def _sha(p: Path) -> str:
            return hashlib.sha256(p.read_bytes()).hexdigest()

        digests: dict[str, str] = {
            "evidence/std-030/m5/decoupling-t01-t10.json": _sha(dec_path),
        }
        snapshot = _make_effective_payload()

        smoke_specs = {
            "cpa": {
                "component": "cpa",
                "test_id": "smoke-cpa-001",
                "executed_at": "2026-12-17T03:01:00Z",
                "result": "PASS",
                "status": "PASS",
                "verification_level": "FORMAL_INVARIANT_VERIFICATION",
                "checked_invariants": ["direct_https_endpoint_verified", "auth_boundary_enforced", "hub_owner_control_plane"],
            },
            "ollama": {
                "component": "ollama",
                "test_id": "smoke-ollama-001",
                "executed_at": "2026-12-17T03:02:00Z",
                "result": "PASS",
                "status": "PASS",
                "verification_level": "FORMAL_INVARIANT_VERIFICATION",
                "checked_invariants": ["service_health_verified", "model_catalog_readable", "hub_owner_boundary"],
            },
            "vault": {
                "component": "vault",
                "test_id": "smoke-vault-001",
                "executed_at": "2026-12-17T03:03:00Z",
                "result": "PASS",
                "status": "PASS",
                "verification_level": "FORMAL_INVARIANT_VERIFICATION",
                "checked_invariants": [
                    "loopback_8443_only",
                    "mtls_enforced",
                    "monotonic_revocation_verified",
                    "audit_log_append_only_verified",
                ],
            },
        }

        if shared_bundle:
            bundle_data = {
                "bundle_id": "std030-m5-smoke-bundle-001",
                "records": copy.deepcopy(smoke_specs),
            }
            bundle_path = base / "smoke-bundle.json"
            bundle_path.write_text(json.dumps(bundle_data, indent=2), encoding="utf-8")
            digests["evidence/std-030/m5/smoke-bundle.json"] = _sha(bundle_path)
            snapshot["transition_criteria"]["component_smoke_evidence"] = {
                "cpa": {"status": "PASS", "evidence_ref": "evidence/std-030/m5/smoke-bundle.json#cpa"},
                "ollama": {"status": "PASS", "evidence_ref": "evidence/std-030/m5/smoke-bundle.json#ollama"},
                "vault": {"status": "PASS", "evidence_ref": "evidence/std-030/m5/smoke-bundle.json#vault"},
            }
        else:
            for comp in ("cpa", "ollama", "vault"):
                p = base / f"smoke-{comp}.json"
                p.write_text(json.dumps(smoke_specs[comp], indent=2), encoding="utf-8")
                digests[f"evidence/std-030/m5/smoke-{comp}.json"] = _sha(p)

        # Controlled synthetic Owner approval entity (never auto-generated, full provenance + all 8 formal decisions)
        approval_doc = {
            "record_type": "SYNTHETIC_OWNER_APPROVAL_ENTITY",
            "approver": "synthetic-owner-xiefeifeihu",
            "approval_source": "synthetic-controlled-decision-ledger",
            "approved_at": "2026-12-17T02:50:00Z",
            "auto_generated": False,
            "decisions": dict(snapshot["transition_criteria"]["owner_approvals"]),
        }
        appr_path = base / "owner-approvals.json"
        appr_path.write_text(json.dumps(approval_doc, indent=2), encoding="utf-8")
        digests["evidence/std-030/m5/owner-approvals.json"] = _sha(appr_path)

        supplement = None
        orig_m5_path = None
        if include_supplement:
            # Original M5 historical snapshot without component_smoke_evidence (immutable, passes root schema)
            orig_m5 = _make_effective_payload()
            del orig_m5["transition_criteria"]["component_smoke_evidence"]
            orig_m5["transition_criteria"]["decoupling_tests"]["evidence_ref"] = ".artifacts/acceptance/Std-030/legacy.json"
            orig_m5_path = base / "original-m5-record.json"
            orig_m5_path.write_text(json.dumps(orig_m5, indent=2), encoding="utf-8")
            canonical_snap = json.dumps(
                snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
            ).encode("utf-8")
            supplement = {
                "record_type": "M5_APPEND_ONLY_SUPPLEMENT",
                "original_m5_ref": "evidence/std-030/m5/original-m5-record.json",
                "original_m5_sha256": _sha(orig_m5_path),
                "original_m5_immutable": True,
                "retroactive_backfill_claimed": False,
                "reverified_at": "2026-12-17T03:05:00Z",
                "code_identity": {
                    "repository": "xiefeifeihu/AI-Engineering-Standards",
                    "commit_sha": "79b89ee9b76913d46cda1b255003aa28a5aa41cc",
                },
                "owner_approval_traceability": {
                    "verification_mode": "LOCAL_CONTROLLED_REF",
                    "original_approval_ref": "evidence/std-030/m5/owner-approvals.json",
                    "original_approval_sha256": digests["evidence/std-030/m5/owner-approvals.json"],
                    "auto_generated": False,
                },
                "verification_snapshot_sha256": hashlib.sha256(canonical_snap).hexdigest(),
                "evidence_sha256": dict(digests),
            }

        return snapshot, digests, supplement, orig_m5_path

    def test_f01_strict_gate_rejects_whitespace_ephemeral_and_traversal_refs_while_preserving_root_compat(self) -> None:
        validator = jsonschema.validators.validator_for(self.schema)(self.schema)
        gate = validator.evolve(schema={"$ref": "#/$defs/effective_gate"})

        # Exact reviewer repro #1: three spaces for cpa/ollama/vault evidence_ref MUST fail effective_gate
        spaces_payload = _make_effective_payload()
        for comp in ("cpa", "ollama", "vault"):
            spaces_payload["transition_criteria"]["component_smoke_evidence"][comp]["evidence_ref"] = "   "
        self.assertFalse(gate.is_valid(spaces_payload))

        # Exact reviewer repro #2: ephemeral .artifacts/tmp.json MUST fail effective_gate,
        # while remaining readable by historical root schema
        ephemeral_payload = _make_effective_payload()
        for comp in ("cpa", "ollama", "vault"):
            ephemeral_payload["transition_criteria"]["component_smoke_evidence"][comp]["evidence_ref"] = ".artifacts/tmp.json"
        validator.validate(ephemeral_payload)  # Historical root schema compatibility preserved
        self.assertFalse(gate.is_valid(ephemeral_payload))

        # Additional invalid durable_evidence_ref cases on both component_smoke_evidence and decoupling_tests
        bad_refs = (
            "",
            "   ",
            "\t\n ",
            ".artifacts/acceptance/Std-030/decoupling-t01-t10.json",
            "sub/.artifacts/out.json",
            "../outside/smoke.json",
            "evidence/../outside/smoke.json",
            "/abs/path/smoke.json",
            "C:\\Windows\\win.ini",
            "evidence/smoke.json ",
            " evidence/smoke.json",
        )
        for bad_ref in bad_refs:
            with self.subTest(smoke_bad_ref=bad_ref):
                p = _make_effective_payload()
                p["transition_criteria"]["component_smoke_evidence"]["cpa"]["evidence_ref"] = bad_ref
                self.assertFalse(gate.is_valid(p))
            with self.subTest(decoupling_bad_ref=bad_ref):
                p2 = _make_effective_payload()
                p2["transition_criteria"]["decoupling_tests"]["evidence_ref"] = bad_ref
                self.assertFalse(gate.is_valid(p2))

    def test_f01_physical_evidence_validator_separates_schema_and_physical_checks(self) -> None:
        from tools.validate_shared_infra_cutover import validate_cutover_evidence

        with tempfile.TemporaryDirectory() as tmp:
            evidence_root = Path(tmp) / "controlled_evidence"
            snapshot, digests, _, _ = self._write_synthetic_cutover_fixture(evidence_root, shared_bundle=False)

            # Without evidence_root: schema+strict PASS, physical NOT_RUN, overall NOT certified
            schema_only = validate_cutover_evidence(snapshot=snapshot)
            self.assertEqual(schema_only["root_schema_status"], "PASS")
            self.assertEqual(schema_only["strict_gate_status"], "PASS")
            self.assertEqual(schema_only["physical_evidence_status"], "NOT_RUN")
            self.assertFalse(schema_only["overall_cutover_certified"])

            # With full controlled evidence + matching SHA-256 + controlled approval + formal listener observation: all PASS
            appr_trace = {
                "verification_mode": "LOCAL_CONTROLLED_REF",
                "original_approval_ref": "evidence/std-030/m5/owner-approvals.json",
                "original_approval_sha256": digests["evidence/std-030/m5/owner-approvals.json"],
                "auto_generated": False,
            }
            full_ok = validate_cutover_evidence(
                snapshot=snapshot,
                evidence_root=evidence_root,
                evidence_digests=digests,
                approval_traceability=appr_trace,
                listener_observations=self._make_valid_bridge_observation(),
            )
            self.assertEqual(full_ok["root_schema_status"], "PASS")
            self.assertEqual(full_ok["strict_gate_status"], "PASS")
            self.assertEqual(full_ok["physical_evidence_status"], "PASS")
            self.assertEqual(full_ok["listener_classification_status"], "PASS")
            self.assertEqual(full_ok["formal_cutover_certification_status"], "PASS")
            self.assertTrue(full_ok["overall_cutover_certified"])

            # Single controlled bundle with distinct per-component `#cpa/#ollama/#vault` locators is ALLOWED
            evidence_root_bundle = Path(tmp) / "controlled_bundle"
            snap_b, digests_b, _, _ = self._write_synthetic_cutover_fixture(evidence_root_bundle, shared_bundle=True)
            bundle_ok = validate_cutover_evidence(
                snapshot=snap_b,
                evidence_root=evidence_root_bundle,
                evidence_digests=digests_b,
                approval_traceability={
                    "verification_mode": "LOCAL_CONTROLLED_REF",
                    "original_approval_ref": "evidence/std-030/m5/owner-approvals.json",
                    "original_approval_sha256": digests_b["evidence/std-030/m5/owner-approvals.json"],
                    "auto_generated": False,
                },
                listener_observations=self._make_listener_observation_envelope(listeners=[]),
            )
            self.assertTrue(bundle_ok["overall_cutover_certified"], bundle_ok["physical_evidence_errors"])

            # Same unpartitioned file/result reused to spoof all three components MUST FAIL
            spoof_same = copy.deepcopy(snapshot)
            spoof_same["transition_criteria"]["component_smoke_evidence"]["ollama"]["evidence_ref"] = (
                "evidence/std-030/m5/smoke-cpa.json"
            )
            spoof_res = validate_cutover_evidence(
                snapshot=spoof_same,
                evidence_root=evidence_root,
                evidence_digests=digests,
            )
            self.assertEqual(spoof_res["strict_gate_status"], "PASS")
            self.assertEqual(spoof_res["physical_evidence_status"], "FAIL")
            self.assertFalse(spoof_res["overall_cutover_certified"])
            self.assertTrue(any("DUPLICATE_UNPARTITIONED" in e or "COMPONENT_MISMATCH" in e for e in spoof_res["physical_evidence_errors"]))

            # SHA-256 mismatch MUST FAIL physical verification
            bad_digests = dict(digests)
            bad_digests["evidence/std-030/m5/smoke-vault.json"] = "0" * 64
            sha_fail = validate_cutover_evidence(
                snapshot=snapshot,
                evidence_root=evidence_root,
                evidence_digests=bad_digests,
            )
            self.assertEqual(sha_fail["physical_evidence_status"], "FAIL")
            self.assertTrue(any("SHA256_MISMATCH" in e for e in sha_fail["physical_evidence_errors"]))

            # Missing evidence file MUST FAIL physical verification
            (evidence_root / "evidence" / "std-030" / "m5" / "smoke-ollama.json").unlink()
            missing_fail = validate_cutover_evidence(
                snapshot=snapshot,
                evidence_root=evidence_root,
                evidence_digests=digests,
            )
            self.assertEqual(missing_fail["physical_evidence_status"], "FAIL")
            self.assertTrue(any("EVIDENCE_FILE_NOT_FOUND" in e for e in missing_fail["physical_evidence_errors"]))

            # Ephemeral .artifacts evidence_root MUST FAIL even if relative refs look clean
            ephemeral_root = Path(tmp) / ".artifacts" / "ephemeral_ev"
            snap_e, digests_e, _, _ = self._write_synthetic_cutover_fixture(ephemeral_root, shared_bundle=False)
            eph_fail = validate_cutover_evidence(
                snapshot=snap_e,
                evidence_root=ephemeral_root,
                evidence_digests=digests_e,
            )
            self.assertEqual(eph_fail["physical_evidence_status"], "FAIL")
            self.assertTrue(any("EPHEMERAL_ARTIFACTS" in e for e in eph_fail["physical_evidence_errors"]))

    def test_f01_symlink_escape_rejected_when_supported(self) -> None:
        from tools.validate_shared_infra_cutover import resolve_controlled_evidence_path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "controlled_root"
            outside = Path(tmp) / "outside_secret.json"
            root.mkdir(parents=True)
            outside.write_text('{"component":"cpa","test_id":"x","executed_at":"2026-12-17T03:00:00Z","result":"PASS"}', encoding="utf-8")
            link_path = root / "escape.json"
            try:
                os.symlink(outside, link_path)
            except (OSError, NotImplementedError):
                # Windows without SeCreateSymbolicLinkPrivilege: test path traversal escape instead
                ok_trav, _, _, reason_trav = resolve_controlled_evidence_path(root, "../outside_secret.json")
                self.assertFalse(ok_trav)
                self.assertIn("TRAVERSAL", reason_trav)
                return

            ok_link, _, _, reason_link = resolve_controlled_evidence_path(root, "escape.json")
            self.assertFalse(ok_link)
            self.assertIn("SYMLINK", reason_link)

    def test_f02_port_18317_18318_strict_classification_and_cutover_integration(self) -> None:
        from tools.validate_shared_infra_cutover import validate_cutover_evidence

        mod = self._load_check_shared_inference()

        # 1. Exact reviewer repro #1: invalid port in forwarding_target MUST NOT be VERIFIED_DOCKER_BRIDGE
        cls_bad_target, _ = mod.classify_port_18318_binding(
            port=18318,
            process_name="python",
            cmdline="python docker-inference-gateway.py",
            forwarding_target="127.0.0.1:invalid",
            is_ssh_tunnel=False,
        )
        self.assertEqual(cls_bad_target, "UNVERIFIED_SOURCE")

        # 2. Exact reviewer repro #2: port=18317, is_ssh_tunnel=False MUST NOT claim FORBIDDEN_LEGACY_SSH_TUNNEL
        cls_18317_unconfirmed, _ = mod.classify_port_18318_binding(
            port=18317,
            process_name=None,
            cmdline=None,
            forwarding_target=None,
            is_ssh_tunnel=False,
        )
        self.assertNotEqual(cls_18317_unconfirmed, "FORBIDDEN_LEGACY_SSH_TUNNEL")
        self.assertEqual(cls_18317_unconfirmed, "UNVERIFIED_SOURCE")

        # 3. 18317 non-SSH known process -> FORBIDDEN_RESERVED_LEGACY_PORT (never falsely claims SSH tunnel)
        cls_18317_non_ssh, _ = mod.classify_port_18318_binding(
            port=18317,
            process_name="node.exe",
            cmdline="node dev-server.js --port 18317",
            forwarding_target="127.0.0.1:3000",
            is_ssh_tunnel=False,
        )
        self.assertEqual(cls_18317_non_ssh, "FORBIDDEN_RESERVED_LEGACY_PORT")

        # 4. Confirmed 18317 and 18318 SSH tunnels -> FORBIDDEN_LEGACY_SSH_TUNNEL
        for p in (18317, 18318):
            with self.subTest(confirmed_ssh_port=p):
                cls_ssh, _ = mod.classify_port_18318_binding(
                    port=p,
                    process_name="ssh.exe",
                    cmdline=f"ssh -N -L {p}:127.0.0.1:8317 user@remote",
                    forwarding_target="remote:8317",
                    is_ssh_tunnel=True,
                )
                self.assertEqual(cls_ssh, "FORBIDDEN_LEGACY_SSH_TUNNEL")

        # 5. Valid docker-inference-gateway.py bridges (both local CPA 18117 and Ollama 11434)
        for tgt in ("127.0.0.1:18117", "http://127.0.0.1:11434", "[::1]:18117", "localhost:11434"):
            with self.subTest(valid_target=tgt):
                cls_ok, _ = mod.classify_port_18318_binding(
                    port=18318,
                    process_name="python3.12",
                    cmdline="python3.12 -u /opt/hub/docker-inference-gateway.py --listen 18318",
                    forwarding_target=tgt,
                    is_ssh_tunnel=False,
                )
                self.assertEqual(cls_ok, "VERIFIED_DOCKER_BRIDGE")

        # 6. Disguised script names, flags, unknown processes, and contradictory evidence MUST be UNVERIFIED_SOURCE
        disguised_cases = [
            ("substring_script", "python.exe", "python evil-docker-inference-gateway.py", "127.0.0.1:18117", False),
            ("arg_only_script", "python.exe", "python proxy.py --note docker-inference-gateway.py", "127.0.0.1:18117", False),
            ("inline_dash_c", "python.exe", "python -c 'print(\"docker-inference-gateway.py\")'", "127.0.0.1:18117", False),
            ("mismatched_listen_port", "python.exe", "python docker-inference-gateway.py --listen 18317", "127.0.0.1:18117", False),
            ("non_python_proc", "nginx.exe", "python docker-inference-gateway.py", "127.0.0.1:18117", False),
            ("unknown_proc_target", "mystery.exe", "mystery.exe --run", "127.0.0.1:18117", False),
            ("contradictory_ssh_flag", "ssh.exe", "ssh -L 18318:127.0.0.1:8317 vps", "127.0.0.1:18117", False),
            ("missing_ssh_flag", "python.exe", "python docker-inference-gateway.py", "127.0.0.1:18117", None),
        ]
        for label, proc, cmd, tgt, ssh_flag in disguised_cases:
            with self.subTest(disguised=label):
                cls_d, _ = mod.classify_port_18318_binding(
                    port=18318,
                    process_name=proc,
                    cmdline=cmd,
                    forwarding_target=tgt,
                    is_ssh_tunnel=ssh_flag,
                )
                self.assertEqual(cls_d, "UNVERIFIED_SOURCE")

        # 7. Invalid ports: non-numeric, empty, 0, 65536, negative, bool
        for bad_port in ("abc", "", "   ", 0, -1, 65536, "65536", "0", True):
            with self.subTest(bad_listener_port=bad_port):
                cls_bp, _ = mod.classify_port_18318_binding(
                    port=bad_port,
                    process_name="python",
                    cmdline="python docker-inference-gateway.py",
                    forwarding_target="127.0.0.1:18117",
                    is_ssh_tunnel=False,
                )
                self.assertEqual(cls_bp, "UNVERIFIED_SOURCE")

        # 8. Invalid / non-loopback / out-of-range / Cloud CPA forwarding targets
        for bad_target in (
            "127.0.0.1:",
            "127.0.0.1:0",
            "127.0.0.1:65536",
            "127.0.0.1:invalid",
            "127.0.0.1:9999",
            "0.0.0.0:18117",
            "192.168.1.10:18117",
            "10.0.0.5:11434",
            "https://cpa.in.ecarx.eu.org/v1",
            "http://cpa.in.ecarx.eu.org:443",
            "http://127.0.0.1:18317",
            "http://127.0.0.1:18318",
            "ssh://127.0.0.1:18117",
            "127.0.0.1:18117/extra/path",
            "user@127.0.0.1:18117",
        ):
            with self.subTest(bad_target=bad_target):
                cls_bt, _ = mod.classify_port_18318_binding(
                    port=18318,
                    process_name="python.exe",
                    cmdline="python docker-inference-gateway.py",
                    forwarding_target=bad_target,
                    is_ssh_tunnel=False,
                )
                self.assertEqual(cls_bt, "UNVERIFIED_SOURCE")

        # 9. Existing valid endpoints regression (official Cloud CPA + non-legacy ports)
        self.assertTrue(mod.validate_cloud_cpa_endpoint("https://cpa.in.ecarx.eu.org/v1")[0])
        self.assertFalse(mod.validate_cloud_cpa_endpoint("http://127.0.0.1:18318/v1")[0])
        self.assertEqual(
            mod.classify_port_18318_binding(
                port=18117,
                process_name="cpa.exe",
                cmdline="cpa.exe",
                forwarding_target="127.0.0.1:18117",
                is_ssh_tunnel=False,
            )[0],
            "NOT_APPLICABLE",
        )

        # 10. Verify cutover validator calls classify_port_18318_binding and blocks on unverified 18318 listener
        with tempfile.TemporaryDirectory() as tmp:
            evidence_root = Path(tmp) / "controlled"
            snap, digests, _, _ = self._write_synthetic_cutover_fixture(evidence_root)
            blocked = validate_cutover_evidence(
                snapshot=snap,
                evidence_root=evidence_root,
                evidence_digests=digests,
                listener_observations=[
                    {
                        "port": 18318,
                        "process_name": "python",
                        "cmdline": "python docker-inference-gateway.py",
                        "forwarding_target": "127.0.0.1:invalid",
                        "is_ssh_tunnel": False,
                    }
                ],
            )
            self.assertEqual(blocked["listener_classification_status"], "FAIL")
            self.assertFalse(blocked["overall_cutover_certified"])

    def test_m5_append_only_supplement_contract_positive_and_negative(self) -> None:
        from tools.validate_shared_infra_cutover import validate_cutover_evidence

        with tempfile.TemporaryDirectory() as tmp:
            evidence_root = Path(tmp) / "controlled_m5"
            snap, digests, supplement, orig_m5_path = self._write_synthetic_cutover_fixture(
                evidence_root, shared_bundle=True, include_supplement=True
            )
            assert supplement is not None and orig_m5_path is not None

            # Positive: original M5 remains untouched/immutable, supplement links original SHA-256 + verification snapshot + approval entity + listeners
            res_ok = validate_cutover_evidence(
                snapshot=snap,
                evidence_root=evidence_root,
                evidence_digests=digests,
                supplement_record=supplement,
                original_m5_path=orig_m5_path,
                listener_observations=self._make_listener_observation_envelope(listeners=[]),
            )
            self.assertEqual(res_ok["root_schema_status"], "PASS")
            self.assertEqual(res_ok["strict_gate_status"], "PASS")
            self.assertEqual(res_ok["physical_evidence_status"], "PASS")
            self.assertEqual(res_ok["listener_classification_status"], "PASS")
            self.assertEqual(res_ok["formal_cutover_certification_status"], "PASS")
            self.assertTrue(res_ok["overall_cutover_certified"], res_ok["physical_evidence_errors"])

            # Negative 1: tampered original M5 SHA-256 MUST fail
            bad_sha_supp = copy.deepcopy(supplement)
            bad_sha_supp["original_m5_sha256"] = "f" * 64
            res_bad_sha = validate_cutover_evidence(
                snapshot=snap,
                evidence_root=evidence_root,
                evidence_digests=digests,
                supplement_record=bad_sha_supp,
                original_m5_path=orig_m5_path,
            )
            self.assertEqual(res_bad_sha["physical_evidence_status"], "FAIL")
            self.assertTrue(any("M5_ORIGINAL_SHA256_MISMATCH" in e for e in res_bad_sha["physical_evidence_errors"]))

            # Negative 2: claiming retroactive historical backfill MUST fail
            retro_supp = copy.deepcopy(supplement)
            retro_supp["retroactive_backfill_claimed"] = True
            res_retro = validate_cutover_evidence(
                snapshot=snap,
                evidence_root=evidence_root,
                evidence_digests=digests,
                supplement_record=retro_supp,
                original_m5_path=orig_m5_path,
            )
            self.assertEqual(res_retro["physical_evidence_status"], "FAIL")
            self.assertTrue(any("RETROACTIVE_BACKFILL_FORBIDDEN" in e for e in res_retro["physical_evidence_errors"]))

            # Negative 3: auto-generated owner approval MUST fail
            auto_appr_supp = copy.deepcopy(supplement)
            auto_appr_supp["owner_approval_traceability"]["auto_generated"] = True
            res_auto = validate_cutover_evidence(
                snapshot=snap,
                evidence_root=evidence_root,
                evidence_digests=digests,
                supplement_record=auto_appr_supp,
                original_m5_path=orig_m5_path,
            )
            self.assertEqual(res_auto["physical_evidence_status"], "FAIL")
            self.assertTrue(any("AUTO_GENERATED_APPROVAL_FORBIDDEN" in e for e in res_auto["physical_evidence_errors"]))

            # Negative 4: non-40-char commit SHA MUST fail
            bad_commit_supp = copy.deepcopy(supplement)
            bad_commit_supp["code_identity"]["commit_sha"] = "HEAD"
            res_commit = validate_cutover_evidence(
                snapshot=snap,
                evidence_root=evidence_root,
                evidence_digests=digests,
                supplement_record=bad_commit_supp,
                original_m5_path=orig_m5_path,
            )
            self.assertEqual(res_commit["physical_evidence_status"], "FAIL")
            self.assertTrue(any("INVALID_CODE_IDENTITY" in e for e in res_commit["physical_evidence_errors"]))

    def test_r01_to_r05_independent_reviewer_repro_regressions(self) -> None:
        """Permanent regressions for R01–R05: each counterexample gets an isolated fixture with recomputed SHA-256 digests."""
        from tools.validate_shared_infra_cutover import validate_cutover_evidence

        def _sha_file(p: Path) -> str:
            return hashlib.sha256(p.read_bytes()).hexdigest()

        # R01: listener_observations omitted (None) -> listener_classification_status=NOT_RUN, overall_cutover_certified=False
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "r01"
            snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
            res = validate_cutover_evidence(
                snapshot=snap,
                evidence_root=ev_root,
                evidence_digests=digests,
                supplement_record=supp,
                original_m5_path=orig,
                listener_observations=None,
            )
            self.assertEqual(res["listener_classification_status"], "NOT_RUN")
            self.assertFalse(res["overall_cutover_certified"])
            self.assertEqual(res["formal_cutover_certification_status"], "NOT_RUN")

        # R02: supplement verification_snapshot_sha256='INVALID' -> rejected (never silently skipped!)
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "r02"
            snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
            assert supp is not None
            supp["verification_snapshot_sha256"] = "INVALID"
            res = validate_cutover_evidence(
                snapshot=snap,
                evidence_root=ev_root,
                evidence_digests=digests,
                supplement_record=supp,
                original_m5_path=orig,
                listener_observations=self._make_listener_observation_envelope(listeners=[]),
            )
            self.assertEqual(res["physical_evidence_status"], "FAIL")
            self.assertFalse(res["overall_cutover_certified"])
            self.assertTrue(
                any("M5_VERIFICATION_SNAPSHOT_SHA256_INVALID" in e for e in res["physical_evidence_errors"]),
                res["physical_evidence_errors"],
            )

        # R03: approval reference original_approval_ref='missing.json' -> rejected
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "r03"
            snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
            assert supp is not None
            supp["owner_approval_traceability"]["original_approval_ref"] = "missing.json"
            res = validate_cutover_evidence(
                snapshot=snap,
                evidence_root=ev_root,
                evidence_digests=digests,
                supplement_record=supp,
                original_m5_path=orig,
                listener_observations=self._make_listener_observation_envelope(listeners=[]),
            )
            self.assertEqual(res["physical_evidence_status"], "FAIL")
            self.assertFalse(res["overall_cutover_certified"])
            self.assertEqual(res["approval_verification"]["approval_evidence_status"], "FAIL")
            self.assertTrue(
                any("APPROVAL_EVIDENCE_PATH_INVALID" in e for e in res["physical_evidence_errors"]),
                res["physical_evidence_errors"],
            )

        # R04: CPA smoke result='FAIL', status='PASS' (with recomputed digest) -> rejected
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "r04"
            snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
            assert supp is not None
            cpa_file = ev_root / "evidence" / "std-030" / "m5" / "smoke-cpa.json"
            cpa_data = json.loads(cpa_file.read_text(encoding="utf-8"))
            cpa_data["result"] = "FAIL"
            cpa_data["status"] = "PASS"
            cpa_file.write_text(json.dumps(cpa_data, indent=2), encoding="utf-8")
            new_sha = _sha_file(cpa_file)
            digests["evidence/std-030/m5/smoke-cpa.json"] = new_sha
            supp["evidence_sha256"]["evidence/std-030/m5/smoke-cpa.json"] = new_sha
            res = validate_cutover_evidence(
                snapshot=snap,
                evidence_root=ev_root,
                evidence_digests=digests,
                supplement_record=supp,
                original_m5_path=orig,
                listener_observations=self._make_listener_observation_envelope(listeners=[]),
            )
            self.assertEqual(res["physical_evidence_status"], "FAIL")
            self.assertFalse(res["overall_cutover_certified"])
            self.assertTrue(
                any("CONFLICTING_RESULT_AND_STATUS" in e for e in res["physical_evidence_errors"]),
                res["physical_evidence_errors"],
            )

        # R05: duplicate T01 (first FAIL, second PASS, recomputed digest) -> rejected
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "r05"
            snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
            assert supp is not None
            dec_file = ev_root / "evidence" / "std-030" / "m5" / "decoupling-t01-t10.json"
            dec_data = json.loads(dec_file.read_text(encoding="utf-8"))
            dec_data["cases"].insert(
                0,
                {
                    "case_id": "T01",
                    "test_id": "std030-decoupling-case-t01-failed-first",
                    "executed_at": "2026-12-17T02:59:00Z",
                    "result": "FAIL",
                    "status": "FAIL",
                },
            )
            dec_file.write_text(json.dumps(dec_data, indent=2), encoding="utf-8")
            new_sha = _sha_file(dec_file)
            digests["evidence/std-030/m5/decoupling-t01-t10.json"] = new_sha
            supp["evidence_sha256"]["evidence/std-030/m5/decoupling-t01-t10.json"] = new_sha
            res = validate_cutover_evidence(
                snapshot=snap,
                evidence_root=ev_root,
                evidence_digests=digests,
                supplement_record=supp,
                original_m5_path=orig,
                listener_observations=self._make_listener_observation_envelope(listeners=[]),
            )
            self.assertEqual(res["physical_evidence_status"], "FAIL")
            self.assertFalse(res["overall_cutover_certified"])
            self.assertTrue(
                any("DECOUPLING_DUPLICATE_CASE_ID" in e for e in res["physical_evidence_errors"]),
                res["physical_evidence_errors"],
            )

    def test_f04_five_gate_verdicts_and_all_eight_listener_observation_states(self) -> None:
        import subprocess
        import sys
        from tools.validate_shared_infra_cutover import validate_cutover_evidence

        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "f04"
            snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
            assert supp is not None and orig is not None

            # 1. NOT_COLLECTED (None)
            r1 = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig, listener_observations=None,
            )
            self.assertEqual(r1["listener_classification"]["observation_state"], "NOT_COLLECTED")
            self.assertEqual(r1["listener_classification_status"], "NOT_RUN")
            self.assertFalse(r1["overall_cutover_certified"])
            for g in (
                "ROOT_SCHEMA_VALIDATION",
                "STRICT_SCHEMA_GATE",
                "PHYSICAL_EVIDENCE_VALIDATION",
                "LISTENER_CLASSIFICATION",
                "FORMAL_CUTOVER_CERTIFICATION",
            ):
                self.assertIn(g, r1["gates"])

            # 2. UNPROVEN_EMPTY_LIST (bare [] or dict with empty listeners lacking provenance)
            for unproven in ([], {"listeners": []}):
                with self.subTest(unproven=unproven):
                    r2 = validate_cutover_evidence(
                        snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                        supplement_record=supp, original_m5_path=orig, listener_observations=unproven,
                    )
                    self.assertEqual(r2["listener_classification"]["observation_state"], "UNPROVEN_EMPTY_LIST")
                    self.assertEqual(r2["listener_classification_status"], "NOT_VERIFIABLE")
                    self.assertFalse(r2["overall_cutover_certified"])

            # 3. VERIFIED_ZERO_LISTENERS (proven complete zero-listener observation -> PASS & certified)
            r3 = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig,
                listener_observations=self._make_listener_observation_envelope(listeners=[]),
            )
            self.assertEqual(r3["listener_classification"]["observation_state"], "VERIFIED_ZERO_LISTENERS")
            self.assertTrue(r3["listener_classification"]["zero_legacy_listeners_verified"])
            self.assertEqual(r3["listener_classification_status"], "PASS")
            self.assertTrue(r3["overall_cutover_certified"], r3)

            # 4. PARTIAL_COLLECTION (collection_status=PARTIAL or scan_scope missing 18318)
            for partial_obs in (
                self._make_listener_observation_envelope(listeners=[], collection_status="PARTIAL"),
                self._make_listener_observation_envelope(listeners=[], scan_scope={"ports": [18317]}),
                self._make_listener_observation_envelope(listeners=[], scan_scope={"ports": [18317, 18318], "scope_complete": False}),
            ):
                with self.subTest(partial=partial_obs):
                    r4 = validate_cutover_evidence(
                        snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                        supplement_record=supp, original_m5_path=orig, listener_observations=partial_obs,
                    )
                    self.assertEqual(r4["listener_classification"]["observation_state"], "PARTIAL_COLLECTION")
                    self.assertEqual(r4["listener_classification_status"], "NOT_VERIFIABLE")
                    self.assertFalse(r4["overall_cutover_certified"])

            # 4b. Partial collection containing a confirmed SSH tunnel MUST still FAIL as CONFIRMED_SSH_TUNNEL (never downgraded to NOT_VERIFIABLE)
            r4_tunnel = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig,
                listener_observations=self._make_listener_observation_envelope(
                    listeners=[{
                        "port": 18317,
                        "process_name": "ssh.exe",
                        "cmdline": "ssh -N -L 18317:127.0.0.1:8317 user@remote",
                        "forwarding_target": "remote:8317",
                        "is_ssh_tunnel": True,
                    }],
                    collection_status="PARTIAL",
                ),
            )
            self.assertEqual(r4_tunnel["listener_classification"]["observation_state"], "CONFIRMED_SSH_TUNNEL")
            self.assertEqual(r4_tunnel["listener_classification_status"], "FAIL")
            self.assertFalse(r4_tunnel["overall_cutover_certified"])

            # 5. COLLECTION_FAILED
            r5 = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig,
                listener_observations=self._make_listener_observation_envelope(listeners=[], collection_status="FAILED"),
            )
            self.assertEqual(r5["listener_classification"]["observation_state"], "COLLECTION_FAILED")
            self.assertEqual(r5["listener_classification_status"], "FAIL")
            self.assertFalse(r5["overall_cutover_certified"])

            # 6. VERIFIED_LEGACY_DOCKER_BRIDGE
            r6 = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig,
                listener_observations=self._make_valid_bridge_observation(),
            )
            self.assertEqual(r6["listener_classification"]["observation_state"], "VERIFIED_LEGACY_DOCKER_BRIDGE")
            self.assertEqual(r6["listener_classification_status"], "PASS")
            self.assertTrue(r6["overall_cutover_certified"])

            # 7. CONFIRMED_SSH_TUNNEL
            r7 = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig,
                listener_observations=self._make_listener_observation_envelope(
                    listeners=[{
                        "port": 18317,
                        "process_name": "ssh.exe",
                        "cmdline": "ssh -N -L 18317:127.0.0.1:8317 user@remote",
                        "forwarding_target": "remote:8317",
                        "is_ssh_tunnel": True,
                    }]
                ),
            )
            self.assertEqual(r7["listener_classification"]["observation_state"], "CONFIRMED_SSH_TUNNEL")
            self.assertEqual(r7["listener_classification_status"], "FAIL")
            self.assertFalse(r7["overall_cutover_certified"])

            # 8. UNVERIFIED_OR_INVALID_TARGET (18318 -> 18317 retired mapping)
            r8 = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig,
                listener_observations=self._make_listener_observation_envelope(
                    listeners=[{
                        "port": 18318,
                        "process_name": "python.exe",
                        "cmdline": "python docker-inference-gateway.py --listen 18318",
                        "forwarding_target": "127.0.0.1:18317",
                        "is_ssh_tunnel": False,
                    }]
                ),
            )
            self.assertEqual(r8["listener_classification"]["observation_state"], "UNVERIFIED_OR_INVALID_TARGET")
            self.assertEqual(r8["listener_classification_status"], "FAIL")
            self.assertFalse(r8["overall_cutover_certified"])

            # CLI verification: schema precheck never claims formal certification; formal CLI fails without listeners; passes with complete controlled evidence
            cli_dir = ev_root / "evidence" / "std-030" / "m5"
            snap_file = cli_dir / "snap.json"
            supp_file = cli_dir / "supp.json"
            list_file = cli_dir / "listeners.json"
            snap_file.write_text(json.dumps(snap), encoding="utf-8")
            supp_file.write_text(json.dumps(supp), encoding="utf-8")
            list_file.write_text(json.dumps(self._make_listener_observation_envelope(listeners=[])), encoding="utf-8")

            p_pre = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "validate_shared_infra_cutover.py"), str(snap_file), "--schema-precheck-only", "--json"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p_pre.returncode, 0, p_pre.stderr)
            pre_data = json.loads(p_pre.stdout)
            self.assertTrue(pre_data["schema_precheck_passed"])
            self.assertFalse(pre_data["overall_cutover_certified"])

            p_nolist = subprocess.run(
                [
                    sys.executable, str(ROOT / "tools" / "validate_shared_infra_cutover.py"), str(snap_file),
                    "--evidence-root", str(ev_root), "--supplement", str(supp_file), "--original-m5", str(orig), "--json",
                ],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertNotEqual(p_nolist.returncode, 0)
            self.assertFalse(json.loads(p_nolist.stdout)["overall_cutover_certified"])

            p_ok = subprocess.run(
                [
                    sys.executable, str(ROOT / "tools" / "validate_shared_infra_cutover.py"), str(snap_file),
                    "--evidence-root", str(ev_root), "--supplement", str(supp_file), "--original-m5", str(orig),
                    "--listeners-json", str(list_file), "--json",
                ],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p_ok.returncode, 0, p_ok.stdout + p_ok.stderr)
            self.assertTrue(json.loads(p_ok.stdout)["overall_cutover_certified"])

    def test_f05_result_status_conflict_matrix_duplicates_and_controlled_retries(self) -> None:
        from tools.validate_shared_infra_cutover import (
            evaluate_result_status_pair,
            validate_cutover_evidence,
        )

        # Direct matrix check for evaluate_result_status_pair
        self.assertTrue(evaluate_result_status_pair({"result": "PASS", "status": "PASS"}, "X")[0])
        bad_pairs = [
            {"result": "FAIL", "status": "PASS"},
            {"result": "PASS", "status": "FAIL"},
            {"result": "BLOCK", "status": "PASS"},
            {"result": "PASS", "status": "SKIPPED"},
            {"result": "UNKNOWN", "status": "PASS"},
            {},
            {"result": None, "status": "PASS"},
            {"result": "", "status": "PASS"},
            {"result": "   ", "status": "PASS"},
            {"result": True, "status": "PASS"},
            {"result": 200, "status": "PASS"},
            {"result": ["PASS"], "status": "PASS"},
            {"result": "PASS", "status": None},
            {"result": "PASS", "status": ""},
        ]
        for pair in bad_pairs:
            with self.subTest(pair=pair):
                ok, _, errs = evaluate_result_status_pair(pair, "MATRIX")
                self.assertFalse(ok)
                self.assertTrue(errs)

        # End-to-end check across suite, case, and component layers + duplicate orderings + controlled retries
        def _sha_file(p: Path) -> str:
            return hashlib.sha256(p.read_bytes()).hexdigest()

        for layer in ("suite", "case", "component"):
            for pair in (
                {"result": "FAIL", "status": "PASS"},
                {"result": "PASS", "status": "FAIL"},
                {"result": "BLOCK", "status": "PASS"},
                {"result": "PASS", "status": "SKIPPED"},
                {"result": "UNKNOWN", "status": "PASS"},
            ):
                with self.subTest(layer=layer, pair=pair), tempfile.TemporaryDirectory() as tmp:
                    ev_root = Path(tmp) / "f05"
                    snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
                    assert supp is not None
                    if layer in ("suite", "case"):
                        target_rel = "evidence/std-030/m5/decoupling-t01-t10.json"
                        f = ev_root / target_rel
                        data = json.loads(f.read_text(encoding="utf-8"))
                        if layer == "suite":
                            data.update(pair)
                        else:
                            data["cases"][0].update(pair)
                        f.write_text(json.dumps(data, indent=2), encoding="utf-8")
                    else:
                        target_rel = "evidence/std-030/m5/smoke-cpa.json"
                        f = ev_root / target_rel
                        data = json.loads(f.read_text(encoding="utf-8"))
                        data.update(pair)
                        f.write_text(json.dumps(data, indent=2), encoding="utf-8")
                    new_sha = _sha_file(f)
                    digests[target_rel] = new_sha
                    supp["evidence_sha256"][target_rel] = new_sha
                    res = validate_cutover_evidence(
                        snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                        supplement_record=supp, original_m5_path=orig,
                        listener_observations=self._make_listener_observation_envelope(listeners=[]),
                    )
                    self.assertFalse(res["overall_cutover_certified"])
                    self.assertEqual(res["physical_evidence_status"], "FAIL")

        # Duplicate T01 in BOTH orders (FAIL->PASS and PASS->FAIL and PASS->PASS) MUST all be rejected
        for dup_order in (("FAIL", "PASS"), ("PASS", "FAIL"), ("PASS", "PASS")):
            with self.subTest(dup_order=dup_order), tempfile.TemporaryDirectory() as tmp:
                ev_root = Path(tmp) / "dup"
                snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
                assert supp is not None
                f = ev_root / "evidence" / "std-030" / "m5" / "decoupling-t01-t10.json"
                data = json.loads(f.read_text(encoding="utf-8"))
                data["cases"][0]["result"] = dup_order[0]
                data["cases"][0]["status"] = dup_order[0]
                data["cases"].append({
                    "case_id": "T01",
                    "test_id": "std030-decoupling-case-t01-dup",
                    "executed_at": "2026-12-17T03:00:30Z",
                    "result": dup_order[1],
                    "status": dup_order[1],
                })
                f.write_text(json.dumps(data, indent=2), encoding="utf-8")
                new_sha = _sha_file(f)
                digests["evidence/std-030/m5/decoupling-t01-t10.json"] = new_sha
                supp["evidence_sha256"]["evidence/std-030/m5/decoupling-t01-t10.json"] = new_sha
                res = validate_cutover_evidence(
                    snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                    supplement_record=supp, original_m5_path=orig,
                    listener_observations=self._make_listener_observation_envelope(listeners=[]),
                )
                self.assertFalse(res["overall_cutover_certified"])
                self.assertTrue(any("DECOUPLING_DUPLICATE_CASE_ID" in e for e in res["physical_evidence_errors"]))

        # Controlled retry inside unique T01: FAIL->PASS passes; PASS->FAIL with top-level PASS fails
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "retry_ok"
            snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
            assert supp is not None
            f = ev_root / "evidence" / "std-030" / "m5" / "decoupling-t01-t10.json"
            data = json.loads(f.read_text(encoding="utf-8"))
            data["cases"][0]["retry_policy"] = "LATEST_ATTEMPT_AUTHORITATIVE"
            data["cases"][0]["attempts"] = [
                {"attempt": 1, "test_id": "t01-a1", "executed_at": "2026-12-17T02:58:00Z", "result": "FAIL", "status": "FAIL"},
                {"attempt": 2, "test_id": "t01-a2", "executed_at": "2026-12-17T03:00:00Z", "result": "PASS", "status": "PASS"},
            ]
            f.write_text(json.dumps(data, indent=2), encoding="utf-8")
            new_sha = _sha_file(f)
            digests["evidence/std-030/m5/decoupling-t01-t10.json"] = new_sha
            supp["evidence_sha256"]["evidence/std-030/m5/decoupling-t01-t10.json"] = new_sha
            res_ok = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig,
                listener_observations=self._make_listener_observation_envelope(listeners=[]),
            )
            self.assertTrue(res_ok["overall_cutover_certified"], res_ok["physical_evidence_errors"])

            # Flip attempts so latest is FAIL while top-level claims PASS -> MUST FAIL
            data["cases"][0]["attempts"][0]["result"] = "PASS"
            data["cases"][0]["attempts"][0]["status"] = "PASS"
            data["cases"][0]["attempts"][1]["result"] = "FAIL"
            data["cases"][0]["attempts"][1]["status"] = "FAIL"
            f.write_text(json.dumps(data, indent=2), encoding="utf-8")
            new_sha2 = _sha_file(f)
            digests["evidence/std-030/m5/decoupling-t01-t10.json"] = new_sha2
            supp["evidence_sha256"]["evidence/std-030/m5/decoupling-t01-t10.json"] = new_sha2
            res_bad = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig,
                listener_observations=self._make_listener_observation_envelope(listeners=[]),
            )
            self.assertFalse(res_bad["overall_cutover_certified"])
            self.assertTrue(any("DECOUPLING_RETRY_FINAL_CONTRADICTION" in e for e in res_bad["physical_evidence_errors"]))

    def test_f06_sha256_classification_conflicts_and_approval_entity_verification(self) -> None:
        from tools.validate_shared_infra_cutover import (
            canonical_json_sha256,
            classify_sha256,
            validate_cutover_evidence,
        )

        # SHA-256 4-way classification
        self.assertEqual(classify_sha256(None), ("MISSING", None))
        self.assertEqual(classify_sha256("INVALID"), ("INVALID", None))
        self.assertEqual(classify_sha256("0" * 63), ("INVALID", None))
        self.assertEqual(classify_sha256(12345), ("INVALID", None))
        self.assertEqual(classify_sha256("sha256:" + "A" * 64), ("VALID", "a" * 64))
        self.assertEqual(canonical_json_sha256({"b": 1, "a": 2}), canonical_json_sha256({"a": 2, "b": 1}))

        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "f06"
            snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
            assert supp is not None and orig is not None
            zero_obs = self._make_listener_observation_envelope(listeners=[])

            # 1. Missing verification_snapshot_sha256 MUST fail
            supp_missing_snap = copy.deepcopy(supp)
            del supp_missing_snap["verification_snapshot_sha256"]
            r_miss = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp_missing_snap, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertFalse(r_miss["overall_cutover_certified"])
            self.assertEqual(r_miss["supplement_verification"]["verification_snapshot_sha256_state"], "MISSING")

            # 2. Valid-format but mismatched verification_snapshot_sha256 MUST fail
            supp_mismatch = copy.deepcopy(supp)
            supp_mismatch["verification_snapshot_sha256"] = "e" * 64
            r_mm = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp_mismatch, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertFalse(r_mm["overall_cutover_certified"])
            self.assertEqual(r_mm["supplement_verification"]["verification_snapshot_sha256_state"], "VALID_MISMATCH")

            # 3. Conflicting digests between evidence_digests and supplement.evidence_sha256 MUST fail (no silent overwrite!)
            conflict_digests = dict(digests)
            conflict_digests["evidence/std-030/m5/smoke-cpa.json"] = "1" * 64
            r_conf = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=conflict_digests,
                supplement_record=supp, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertFalse(r_conf["overall_cutover_certified"])
            self.assertTrue(any("EVIDENCE_DIGEST_CONFLICT" in e for e in r_conf["physical_evidence_errors"]))

            # 4. External approval ref WITHOUT trusted_export_ref -> NOT_VERIFIABLE, not certified
            supp_ext_unv = copy.deepcopy(supp)
            supp_ext_unv["owner_approval_traceability"] = {
                "original_approval_ref": "approval://external-system/decisions/m5-001",
                "auto_generated": False,
            }
            r_ext_unv = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp_ext_unv, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertFalse(r_ext_unv["overall_cutover_certified"])
            self.assertTrue(r_ext_unv["approval_verification"]["approval_ref_declared"])
            self.assertEqual(r_ext_unv["approval_verification"]["approval_evidence_status"], "NOT_VERIFIABLE")

            # 5. External approval ref WITH controlled trusted_export_ref -> VERIFIED & certified
            ext_export = {
                "record_type": "EXTERNAL_APPROVAL_TRUSTED_EXPORT",
                "external_source": "synthetic-governance-ledger",
                "approver": "synthetic-owner-xiefeifeihu",
                "exported_at": "2026-12-17T03:04:30Z",
                "approved_at": "2026-12-17T02:50:00Z",
                "auto_generated": False,
                "decisions": dict(snap["transition_criteria"]["owner_approvals"]),
            }
            ext_file = ev_root / "evidence" / "std-030" / "m5" / "external-approval-export.json"
            ext_file.write_text(json.dumps(ext_export, indent=2), encoding="utf-8")
            ext_sha = hashlib.sha256(ext_file.read_bytes()).hexdigest()
            supp_ext_ok = copy.deepcopy(supp)
            supp_ext_ok["owner_approval_traceability"] = {
                "verification_mode": "EXTERNAL_TRUSTED_EXPORT",
                "original_approval_ref": "approval://external-system/decisions/m5-001",
                "trusted_export_ref": "evidence/std-030/m5/external-approval-export.json",
                "trusted_export_sha256": ext_sha,
                "auto_generated": False,
            }
            r_ext_ok = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp_ext_ok, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertTrue(r_ext_ok["overall_cutover_certified"], r_ext_ok["physical_evidence_errors"])
            self.assertEqual(r_ext_ok["approval_verification"]["approval_evidence_status"], "VERIFIED")

            # 6. Local approval file missing provenance metadata (e.g. bare snapshot without approver/source) -> NOT_VERIFIABLE
            supp_bare = copy.deepcopy(supp)
            supp_bare["owner_approval_traceability"] = {
                "verification_mode": "LOCAL_CONTROLLED_REF",
                "original_approval_ref": "evidence/std-030/m5/original-m5-record.json#owner_approvals",
                "auto_generated": False,
            }
            r_bare = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp_bare, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertFalse(r_bare["overall_cutover_certified"])
            self.assertEqual(r_bare["approval_verification"]["approval_evidence_status"], "NOT_VERIFIABLE")

    def test_f07_docker_bridge_lifecycle_retired_18318_to_18317_and_zero_listener_terminal_state(self) -> None:
        from tools.validate_shared_infra_cutover import validate_cutover_evidence

        mod = self._load_check_shared_inference()

        # 1. Retired 18318 -> 18317 mapping MUST be rejected across all loopback representations
        for bad_retired in ("127.0.0.1:18317", "localhost:18317", "[::1]:18317", "http://127.0.0.1:18317"):
            with self.subTest(retired_target=bad_retired):
                cls, reason = mod.classify_port_18318_binding(
                    port=18318,
                    process_name="python.exe",
                    cmdline="python docker-inference-gateway.py --listen 18318",
                    forwarding_target=bad_retired,
                    is_ssh_tunnel=False,
                )
                self.assertEqual(cls, "UNVERIFIED_SOURCE")
                self.assertIn("RETIRED_TUNNEL_FORWARDING_TARGET", reason)

        # 2. Hub candidate bridge script (hub-docker-inference-gateway.py) on 8317/11434 with zero 18317/18318 listeners passes!
        hub_candidate_obs = self._make_listener_observation_envelope(
            listeners=[
                {
                    "port": 8317,
                    "process_name": "python3",
                    "cmdline": "python3 ops/infra/hub-docker-inference-gateway.py",
                    "forwarding_target": "127.0.0.1:18117",
                    "is_ssh_tunnel": False,
                },
                {
                    "port": 11434,
                    "process_name": "python3",
                    "cmdline": "python3 ops/infra/hub-docker-inference-gateway.py",
                    "forwarding_target": "127.0.0.1:11434",
                    "is_ssh_tunnel": False,
                },
            ]
        )
        ev_hub = mod.evaluate_listener_observation_evidence(hub_candidate_obs)
        self.assertEqual(ev_hub["status"], "PASS")
        self.assertEqual(ev_hub["observation_state"], "VERIFIED_ZERO_LISTENERS")
        self.assertTrue(ev_hub["zero_legacy_listeners_verified"])

        # 3. Hub candidate bridge illegally bound on retired 18318 is rejected (only legacy docker-inference-gateway.py allowed on 18318)
        bad_hub_on_18318 = self._make_listener_observation_envelope(
            listeners=[{
                "port": 18318,
                "process_name": "python3",
                "cmdline": "python3 ops/infra/hub-docker-inference-gateway.py",
                "forwarding_target": "127.0.0.1:18117",
                "is_ssh_tunnel": False,
            }]
        )
        ev_bad_hub = mod.evaluate_listener_observation_evidence(bad_hub_on_18318)
        self.assertEqual(ev_bad_hub["status"], "FAIL")
        self.assertEqual(ev_bad_hub["observation_state"], "UNVERIFIED_OR_INVALID_TARGET")

        # 4. Full cutover certification passes with Hub candidate bridge (no 18318 restored!) and with pure zero-listener terminal state
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "f07"
            snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
            for label, obs in (
                ("zero_listener_terminal", self._make_listener_observation_envelope(listeners=[])),
                ("hub_candidate_8317_11434", hub_candidate_obs),
                ("legacy_verified_18318_bridge", self._make_valid_bridge_observation()),
            ):
                with self.subTest(bridge_case=label):
                    res = validate_cutover_evidence(
                        snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                        supplement_record=supp, original_m5_path=orig, listener_observations=obs,
                    )
                    self.assertTrue(res["overall_cutover_certified"], f"{label}: {res}")

    def test_cross_repo_8_plus_2_append_only_joint_evidence_matrix(self) -> None:
        """All 8 required synthetic scenarios for cross-repo Hub (8) + AI-KB (2) append-only T01-T10 joint evidence."""
        from tools.validate_shared_infra_cutover import (
            canonical_json_sha256,
            merge_cross_repo_decoupling_evidence,
            validate_cutover_evidence,
        )

        HUB_COMMIT = "affa3cb442b8afedc32e311998d796de5a26fe6a"
        AIKB_COMMIT = "b9748d47550d53bd57630b35a7abfd31167976cd"
        HUB_CASES = ["T01", "T03", "T05", "T06", "T07", "T08", "T09", "T10"]
        AIKB_CASES = ["T02", "T04"]

        def _build_joint_fixture(
            ev_root: Path,
            *,
            hub_case_ids: list[str] = HUB_CASES,
            aikb_case_ids: list[str] | None = AIKB_CASES,
            aikb_case_results: dict[str, str] | None = None,
            hub_runtime_config: dict | None = None,
            aikb_runtime_config: dict | None = None,
            historical_evidence_status: str = "NOT_FOUND",
            retroactive_backfill_claimed: bool = False,
            use_merger: bool = True,
        ):
            snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
            assert supp is not None
            base = ev_root / "evidence" / "std-030" / "m5"

            def _sha(p: Path) -> str:
                return hashlib.sha256(p.read_bytes()).hexdigest()

            hub_payload = {
                "source_repo": "xiefeifeihu/AI-Engineering-Hub",
                "commit_sha": HUB_COMMIT,
                "executed_at": "2026-12-17T10:00:00Z",
                "result": "PASS",
                "status": "PASS",
                "runtime_config": hub_runtime_config or {
                    "ownership_state": "EFFECTIVE",
                    "cloud_cpa_endpoint": "https://cpa.in.ecarx.eu.org/v1",
                    "vault_endpoint": "https://127.0.0.1:8443",
                    "standards_contract_version": "3.2.0",
                    "config_epoch": "epoch-2026-12-17",
                },
                "cases": [
                    {
                        "case_id": cid,
                        "test_id": f"hub-decoupling-{cid.lower()}",
                        "source_repo": "xiefeifeihu/AI-Engineering-Hub",
                        "commit_sha": HUB_COMMIT,
                        "executed_at": "2026-12-17T10:00:00Z",
                        "result": "PASS",
                        "status": "PASS",
                    }
                    for cid in hub_case_ids
                ],
            }
            hub_file = base / "hub-decoupling-8.json"
            hub_file.write_text(json.dumps(hub_payload, indent=2), encoding="utf-8")
            hub_sha = _sha(hub_file)
            digests["evidence/std-030/m5/hub-decoupling-8.json"] = hub_sha

            src_descs = [
                {
                    "source_repo": "xiefeifeihu/AI-Engineering-Hub",
                    "commit_sha": HUB_COMMIT,
                    "executed_at": "2026-12-17T10:00:00Z",
                    "evidence_ref": "evidence/std-030/m5/hub-decoupling-8.json",
                    "sha256": hub_sha,
                }
            ]

            aikb_file = None
            if aikb_case_ids is not None:
                res_map = aikb_case_results or {}
                aikb_payload = {
                    "source_repo": "xiefeifeihu/AI-KB",
                    "commit_sha": AIKB_COMMIT,
                    "executed_at": "2026-12-17T11:30:00Z",
                    "result": "PASS",
                    "status": "PASS",
                    "runtime_config": aikb_runtime_config or {
                        "ownership_state": "EFFECTIVE",
                        "cloud_cpa_endpoint": "https://cpa.in.ecarx.eu.org/v1",
                        "vault_endpoint": "https://127.0.0.1:8443",
                        "standards_contract_version": "3.2.0",
                        "config_epoch": "epoch-2026-12-17",
                    },
                    "cases": [
                        {
                            "case_id": cid,
                            "test_id": f"aikb-decoupling-{cid.lower()}",
                            "source_repo": "xiefeifeihu/AI-KB",
                            "commit_sha": AIKB_COMMIT,
                            "executed_at": "2026-12-17T11:30:00Z",
                            "result": res_map.get(cid, "PASS"),
                            "status": res_map.get(cid, "PASS"),
                        }
                        for cid in aikb_case_ids
                    ],
                }
                aikb_file = base / "aikb-decoupling-2.json"
                aikb_file.write_text(json.dumps(aikb_payload, indent=2), encoding="utf-8")
                aikb_sha = _sha(aikb_file)
                digests["evidence/std-030/m5/aikb-decoupling-2.json"] = aikb_sha
                src_descs.append(
                    {
                        "source_repo": "xiefeifeihu/AI-KB",
                        "commit_sha": AIKB_COMMIT,
                        "executed_at": "2026-12-17T11:30:00Z",
                        "evidence_ref": "evidence/std-030/m5/aikb-decoupling-2.json",
                        "sha256": aikb_sha,
                    }
                )

            if use_merger:
                joint_doc = merge_cross_repo_decoupling_evidence(
                    evidence_root=ev_root,
                    source_descriptors=src_descs,
                    historical_evidence_status=historical_evidence_status,
                    retroactive_backfill_claimed=retroactive_backfill_claimed,
                )
            else:
                joint_doc = {
                    "record_type": "CROSS_REPO_JOINT_DECOUPLING_EVIDENCE",
                    "suite_id": "shared-infra-decoupling-t01-t10",
                    "executed_at": "2026-12-17T11:35:00Z",
                    "result": "PASS",
                    "status": "PASS",
                    "historical_evidence_status": historical_evidence_status,
                    "retroactive_backfill_claimed": retroactive_backfill_claimed,
                    "sources": src_descs,
                }

            joint_file = base / "decoupling-joint-8plus2.json"
            joint_file.write_text(json.dumps(joint_doc, indent=2), encoding="utf-8")
            joint_sha = _sha(joint_file)
            digests["evidence/std-030/m5/decoupling-joint-8plus2.json"] = joint_sha
            snap["transition_criteria"]["decoupling_tests"]["evidence_ref"] = "evidence/std-030/m5/decoupling-joint-8plus2.json"
            supp["verification_snapshot_sha256"] = canonical_json_sha256(snap)
            supp["evidence_sha256"] = dict(digests)
            return snap, digests, supp, orig, hub_file, aikb_file, joint_file

        zero_obs = self._make_listener_observation_envelope(listeners=[])

        # Scenario 1 & 7: 8+2 complete legal joint evidence + historical_evidence_status=NOT_FOUND (distinct commits & times!)
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "s1"
            snap, digests, supp, orig, hub_f, aikb_f, _ = _build_joint_fixture(ev_root, historical_evidence_status="NOT_FOUND")
            hub_bytes_before = hub_f.read_bytes()
            aikb_bytes_before = aikb_f.read_bytes()
            res = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertTrue(res["overall_cutover_certified"], res["physical_evidence_errors"])
            self.assertEqual(res["decoupling_verification"]["mode"], "CROSS_REPO_JOINT")
            self.assertEqual(res["decoupling_verification"]["historical_evidence_status"], "NOT_FOUND")
            self.assertEqual(res["decoupling_verification"]["current_reverification_status"], "PASS")
            self.assertEqual(
                res["decoupling_verification"]["applicability_scope"]["distinct_commits"],
                {"xiefeifeihu/AI-Engineering-Hub": HUB_COMMIT, "xiefeifeihu/AI-KB": AIKB_COMMIT},
            )
            # Original Hub and AI-KB files remain untouched
            self.assertEqual(hub_f.read_bytes(), hub_bytes_before)
            self.assertEqual(aikb_f.read_bytes(), aikb_bytes_before)

        # Scenario 7b: historical_evidence_status=NOT_FOUND with retroactive_backfill_claimed=True MUST FAIL
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "s7b"
            snap, digests, supp, orig, _, _, _ = _build_joint_fixture(
                ev_root, historical_evidence_status="NOT_FOUND", retroactive_backfill_claimed=True
            )
            res = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertFalse(res["overall_cutover_certified"])
            self.assertTrue(any("RETROACTIVE_BACKFILL_FORBIDDEN" in e for e in res["physical_evidence_errors"]))

        # Scenario 2: 8+0 missing T02/T04 MUST FAIL
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "s2"
            snap, digests, supp, orig, _, _, _ = _build_joint_fixture(ev_root, aikb_case_ids=None, use_merger=False)
            res = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertFalse(res["overall_cutover_certified"])
            self.assertTrue(any("DECOUPLING_CASE_MISSING: T02" in e for e in res["physical_evidence_errors"]))
            self.assertTrue(any("DECOUPLING_CASE_MISSING: T04" in e for e in res["physical_evidence_errors"]))

        # Scenario 3: 8+2 duplicate case ID across sources (AI-KB also reports T01) MUST FAIL
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "s3"
            snap, digests, supp, orig, _, _, _ = _build_joint_fixture(
                ev_root, aikb_case_ids=["T01", "T02", "T04"], use_merger=False
            )
            res = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertFalse(res["overall_cutover_certified"])
            self.assertTrue(any("CROSS_REPO_DUPLICATE_CASE_ACROSS_SOURCES" in e for e in res["physical_evidence_errors"]))

        # Scenario 4: Same case contradictory results across repos (Hub T01=PASS, AI-KB T01=FAIL) MUST FAIL
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "s4"
            snap, digests, supp, orig, _, _, _ = _build_joint_fixture(
                ev_root, aikb_case_ids=["T01", "T02", "T04"], aikb_case_results={"T01": "FAIL"}, use_merger=False
            )
            res = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertFalse(res["overall_cutover_certified"])
            self.assertTrue(any("CROSS_REPO_CONFLICTING_CASE_RESULT" in e for e in res["physical_evidence_errors"]))

        # Scenario 5: Source repo or Commit mismatch between descriptor and file MUST FAIL
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "s5"
            snap, digests, supp, orig, _, _, joint_f = _build_joint_fixture(ev_root)
            jdata = json.loads(joint_f.read_text(encoding="utf-8"))
            jdata["sources"][1]["commit_sha"] = "1" * 40  # Contradicts AI-KB source file commit
            joint_f.write_text(json.dumps(jdata, indent=2), encoding="utf-8")
            jsha = hashlib.sha256(joint_f.read_bytes()).hexdigest()
            digests["evidence/std-030/m5/decoupling-joint-8plus2.json"] = jsha
            supp["evidence_sha256"]["evidence/std-030/m5/decoupling-joint-8plus2.json"] = jsha
            res = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertFalse(res["overall_cutover_certified"])
            self.assertTrue(any("CROSS_REPO_SOURCE_COMMIT_MISMATCH" in e for e in res["physical_evidence_errors"]))

        # Scenario 6: One repo's digest corrupted MUST FAIL
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "s6"
            snap, digests, supp, orig, _, aikb_f, _ = _build_joint_fixture(ev_root)
            assert aikb_f is not None
            aikb_f.write_text(aikb_f.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            res = validate_cutover_evidence(
                snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                supplement_record=supp, original_m5_path=orig, listener_observations=zero_obs,
            )
            self.assertFalse(res["overall_cutover_certified"])
            self.assertTrue(any("CROSS_REPO_SOURCE_SHA256_MISMATCH" in e for e in res["physical_evidence_errors"]))

        # Scenario 8: Partial cases based on incompatible runtime config MUST FAIL
        for bad_cfg_name, bad_cfg in (
            ("conflicting_epoch", {"ownership_state": "EFFECTIVE", "cloud_cpa_endpoint": "https://cpa.in.ecarx.eu.org/v1", "config_epoch": "epoch-stale-v1"}),
            ("deprecated_cpa_tunnel", {"ownership_state": "EFFECTIVE", "cloud_cpa_endpoint": "http://127.0.0.1:18317/v1", "config_epoch": "epoch-2026-12-17"}),
            ("explicit_incompatible", {"config_compatible": False, "config_epoch": "epoch-2026-12-17"}),
        ):
            with self.subTest(bad_runtime_cfg=bad_cfg_name), tempfile.TemporaryDirectory() as tmp:
                ev_root = Path(tmp) / f"s8_{bad_cfg_name}"
                snap, digests, supp, orig, _, _, _ = _build_joint_fixture(ev_root, aikb_runtime_config=bad_cfg)
                res = validate_cutover_evidence(
                    snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                    supplement_record=supp, original_m5_path=orig, listener_observations=zero_obs,
                )
                self.assertFalse(res["overall_cutover_certified"])
                self.assertTrue(
                    any("CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG" in e for e in res["physical_evidence_errors"]),
                    res["physical_evidence_errors"],
                )

    def test_component_smoke_proof_scope_reachability_vs_invariants(self) -> None:
        from tools.validate_shared_infra_cutover import validate_cutover_evidence

        zero_obs = self._make_listener_observation_envelope(listeners=[])

        overclaim_and_insufficient_cases = [
            (
                "cpa_401_overclaim",
                "cpa",
                {
                    "http_status": 401,
                    "authorized_inference_verified": True,
                    "verification_level": "FORMAL_INVARIANT_VERIFICATION",
                    "checked_invariants": ["http_401"],
                },
                "SMOKE_OVERCLAIM_HTTP_401_NOT_AUTHORIZED_INFERENCE",
            ),
            (
                "cpa_basic_reachability_only",
                "cpa",
                {
                    "http_status": 401,
                    "verification_level": "BASIC_REACHABILITY",
                    "checked_invariants": ["http_401"],
                },
                "SMOKE_BASIC_REACHABILITY_INSUFFICIENT_FOR_CERTIFICATION",
            ),
            (
                "ollama_tags_200_overclaim_inference",
                "ollama",
                {
                    "probe_endpoint": "/api/tags",
                    "http_status": 200,
                    "inference_verified": True,
                    "verification_level": "FORMAL_INVARIANT_VERIFICATION",
                    "checked_invariants": ["model_catalog_readable"],
                },
                "SMOKE_OVERCLAIM_TAGS_200_NOT_INFERENCE",
            ),
            (
                "vault_tcp_systemd_overclaim_invariants",
                "vault",
                {
                    "invariants_verified": True,
                    "verification_level": "FORMAL_INVARIANT_VERIFICATION",
                    "checked_invariants": ["tcp_connect", "systemd_active"],
                },
                "SMOKE_OVERCLAIM_LIVENESS_NOT_VAULT_INVARIANTS",
            ),
            (
                "vault_missing_revocation_and_audit",
                "vault",
                {
                    "verification_level": "FORMAL_INVARIANT_VERIFICATION",
                    "checked_invariants": ["mtls_enforced"],
                },
                "SMOKE_VAULT_INVARIANTS_INCOMPLETE",
            ),
        ]

        for label, comp, overrides, expected_err in overclaim_and_insufficient_cases:
            with self.subTest(smoke_scope_case=label), tempfile.TemporaryDirectory() as tmp:
                ev_root = Path(tmp) / label
                snap, digests, supp, orig = self._write_synthetic_cutover_fixture(ev_root, include_supplement=True)
                assert supp is not None
                rel = f"evidence/std-030/m5/smoke-{comp}.json"
                f = ev_root / rel
                data = json.loads(f.read_text(encoding="utf-8"))
                data.update(overrides)
                f.write_text(json.dumps(data, indent=2), encoding="utf-8")
                new_sha = hashlib.sha256(f.read_bytes()).hexdigest()
                digests[rel] = new_sha
                supp["evidence_sha256"][rel] = new_sha
                res = validate_cutover_evidence(
                    snapshot=snap, evidence_root=ev_root, evidence_digests=digests,
                    supplement_record=supp, original_m5_path=orig, listener_observations=zero_obs,
                )
                self.assertFalse(res["overall_cutover_certified"])
                self.assertTrue(
                    any(expected_err in e for e in res["physical_evidence_errors"]),
                    f"{label}: expected {expected_err}, got {res['physical_evidence_errors']}",
                )

    def _build_multi_subdir_joint_bundle(
        self,
        controlled_root: Path,
        *,
        hub_cases: list[str] | None = None,
        aikb_cases: list[str] | None = None,
        include_runtime_config: bool = True,
        hub_runtime_config: dict | None = None,
        aikb_runtime_config: dict | None = None,
        use_cli_merge: bool = False,
    ) -> dict:
        """Build synthetic multi-subdirectory controlled-root matching real append-only layout (F08/F10)."""
        import subprocess
        import sys
        from tools.validate_shared_infra_cutover import (
            canonical_json_sha256,
            merge_cross_repo_decoupling_evidence,
        )

        def _sha(p: Path) -> str:
            return hashlib.sha256(p.read_bytes()).hexdigest()

        d_prod = controlled_root / "prod-20261216T143826Z"
        d_hub = controlled_root / "supplemental-hub040-v0.23.3"
        d_aikb = controlled_root / "supplemental-aikb036-t02-t04"
        d_joint = controlled_root / "joint-example"
        for d in (d_prod, d_hub, d_aikb, d_joint):
            d.mkdir(parents=True, exist_ok=True)

        HUB_COMMIT = "affa3cb442b8afedc32e311998d796de5a26fe6a"
        AIKB_COMMIT = "d4e634b73773b2ba76f1469d30547692d2ffb05c"
        eff_hub_cases = hub_cases if hub_cases is not None else ["T01", "T03", "T05", "T06", "T07", "T08", "T09", "T10"]
        eff_aikb_cases = aikb_cases if aikb_cases is not None else ["T02", "T04"]

        digests: dict[str, str] = {}

        # 1. Immutable original M5 historical snapshot in prod-20261216T143826Z/
        orig_m5 = _make_effective_payload()
        del orig_m5["transition_criteria"]["component_smoke_evidence"]
        orig_m5["transition_criteria"]["decoupling_tests"]["evidence_ref"] = ".artifacts/acceptance/Std-030/legacy.json"
        orig_m5_file = d_prod / "original-m5-record.json"
        orig_m5_file.write_text(json.dumps(orig_m5, indent=2), encoding="utf-8")
        digests["prod-20261216T143826Z/original-m5-record.json"] = _sha(orig_m5_file)

        # 2. Controlled Owner approval entity in prod-20261216T143826Z/
        snapshot = _make_effective_payload()
        approval_doc = {
            "record_type": "SYNTHETIC_OWNER_APPROVAL_ENTITY",
            "approver": "synthetic-owner-xiefeifeihu",
            "approval_source": "synthetic-controlled-decision-ledger",
            "approved_at": "2026-12-16T14:35:00Z",
            "auto_generated": False,
            "decisions": dict(snapshot["transition_criteria"]["owner_approvals"]),
        }
        appr_file = d_prod / "owner-approvals.json"
        appr_file.write_text(json.dumps(approval_doc, indent=2), encoding="utf-8")
        digests["prod-20261216T143826Z/owner-approvals.json"] = _sha(appr_file)

        # 3. Hub 8-case decoupling evidence + component smokes + listeners in supplemental-hub040-v0.23.3/
        default_rt = {
            "ownership_state": "EFFECTIVE",
            "cloud_cpa_endpoint": "https://cpa.in.ecarx.eu.org/v1",
            "vault_endpoint": "https://127.0.0.1:8443",
            "standards_contract_version": "3.2.0",
            "config_epoch": "epoch-2026-12-18",
        }
        hub_payload: dict = {
            "source_repo": "xiefeifeihu/AI-Engineering-Hub",
            "commit_sha": HUB_COMMIT,
            "executed_at": "2026-12-17T10:15:00Z",
            "result": "PASS",
            "status": "PASS",
            "cases": [
                {
                    "case_id": cid,
                    "test_id": f"hub-decoupling-{cid.lower()}",
                    "source_repo": "xiefeifeihu/AI-Engineering-Hub",
                    "commit_sha": HUB_COMMIT,
                    "executed_at": "2026-12-17T10:15:00Z",
                    "result": "PASS",
                    "status": "PASS",
                }
                for cid in eff_hub_cases
            ],
        }
        if include_runtime_config:
            hub_payload["runtime_config"] = dict(hub_runtime_config if hub_runtime_config is not None else default_rt)
        hub_file = d_hub / "hub-decoupling-8.json"
        hub_file.write_text(json.dumps(hub_payload, indent=2), encoding="utf-8")
        digests["supplemental-hub040-v0.23.3/hub-decoupling-8.json"] = _sha(hub_file)

        smoke_specs = {
            "cpa": {
                "component": "cpa",
                "test_id": "smoke-cpa-formal-001",
                "executed_at": "2026-12-17T10:16:00Z",
                "result": "PASS",
                "status": "PASS",
                "verification_level": "FORMAL_INVARIANT_VERIFICATION",
                "checked_invariants": [
                    "official_direct_https_endpoint",
                    "auth_boundary_enforced",
                    "hub_owner_control_plane",
                ],
            },
            "ollama": {
                "component": "ollama",
                "test_id": "smoke-ollama-formal-001",
                "executed_at": "2026-12-17T10:17:00Z",
                "result": "PASS",
                "status": "PASS",
                "verification_level": "FORMAL_INVARIANT_VERIFICATION",
                "checked_invariants": [
                    "service_health_verified",
                    "hub_owner_boundary",
                    "model_catalog_readable",
                ],
            },
            "vault": {
                "component": "vault",
                "test_id": "smoke-vault-formal-001",
                "executed_at": "2026-12-17T10:18:00Z",
                "result": "PASS",
                "status": "PASS",
                "verification_level": "FORMAL_INVARIANT_VERIFICATION",
                "checked_invariants": [
                    "mtls",
                    "monotonic_revocation",
                    "audit_append_only",
                    "loopback_8443_only",
                ],
            },
        }
        for comp, spec in smoke_specs.items():
            sf = d_hub / f"smoke-{comp}.json"
            sf.write_text(json.dumps(spec, indent=2), encoding="utf-8")
            rel = f"supplemental-hub040-v0.23.3/smoke-{comp}.json"
            digests[rel] = _sha(sf)
            snapshot["transition_criteria"]["component_smoke_evidence"][comp] = {
                "status": "PASS",
                "evidence_ref": rel,
            }

        listeners_obs = self._make_listener_observation_envelope(listeners=[])
        listeners_file = d_hub / "listeners-observation.json"
        listeners_file.write_text(json.dumps(listeners_obs, indent=2), encoding="utf-8")
        digests["supplemental-hub040-v0.23.3/listeners-observation.json"] = _sha(listeners_file)

        # 4. AI-KB 2-case decoupling evidence in supplemental-aikb036-t02-t04/ (different commit & timestamp!)
        aikb_payload: dict = {
            "source_repo": "xiefeifeihu/AI-KB",
            "commit_sha": AIKB_COMMIT,
            "executed_at": "2026-12-18T02:45:00Z",
            "result": "PASS",
            "status": "PASS",
            "cases": [
                {
                    "case_id": cid,
                    "test_id": f"aikb-decoupling-{cid.lower()}",
                    "source_repo": "xiefeifeihu/AI-KB",
                    "commit_sha": AIKB_COMMIT,
                    "executed_at": "2026-12-18T02:45:00Z",
                    "result": "PASS",
                    "status": "PASS",
                }
                for cid in eff_aikb_cases
            ],
        }
        if include_runtime_config:
            aikb_payload["runtime_config"] = dict(aikb_runtime_config if aikb_runtime_config is not None else default_rt)
        aikb_file = d_aikb / "aikb-decoupling-2.json"
        aikb_file.write_text(json.dumps(aikb_payload, indent=2), encoding="utf-8")
        digests["supplemental-aikb036-t02-t04/aikb-decoupling-2.json"] = _sha(aikb_file)

        # 5. Controlled case ownership manifest & joint index in joint-example/
        ownership_manifest = {
            "suite_id": "shared-infra-decoupling-t01-t10",
            "manifest_source": "STD-002-v2.0.0-controlled-test-plan",
            "self_declared": False,
            "case_owners": {
                "T01": "ai-engineering-hub",
                "T02": "ai-kb-infra",
                "T03": "ai-engineering-hub",
                "T04": "ai-kb-infra",
                "T05": "ai-engineering-hub",
                "T06": "ai-engineering-hub",
                "T07": "ai-engineering-hub",
                "T08": "ai-engineering-hub",
                "T09": "ai-engineering-hub",
                "T10": "ai-engineering-hub",
            },
        }
        manifest_file = d_joint / "case-ownership-manifest.json"
        manifest_file.write_text(json.dumps(ownership_manifest, indent=2), encoding="utf-8")

        joint_rel = "joint-example/decoupling-joint-8plus2.json"
        joint_file = controlled_root / joint_rel
        if use_cli_merge:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "validate_shared_infra_cutover.py"),
                    "merge-joint",
                    "--evidence-root",
                    str(controlled_root),
                    "--source",
                    "supplemental-hub040-v0.23.3/hub-decoupling-8.json",
                    "--source",
                    "supplemental-aikb036-t02-t04/aikb-decoupling-2.json",
                    "--output",
                    joint_rel,
                    "--historical-evidence-status",
                    "NOT_FOUND",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        else:
            joint_doc = merge_cross_repo_decoupling_evidence(
                evidence_root=controlled_root,
                source_descriptors=[
                    {
                        "source_repo": "xiefeifeihu/AI-Engineering-Hub",
                        "commit_sha": HUB_COMMIT,
                        "executed_at": "2026-12-17T10:15:00Z",
                        "evidence_ref": "supplemental-hub040-v0.23.3/hub-decoupling-8.json",
                        "sha256": digests["supplemental-hub040-v0.23.3/hub-decoupling-8.json"],
                    },
                    {
                        "source_repo": "xiefeifeihu/AI-KB",
                        "commit_sha": AIKB_COMMIT,
                        "executed_at": "2026-12-18T02:45:00Z",
                        "evidence_ref": "supplemental-aikb036-t02-t04/aikb-decoupling-2.json",
                        "sha256": digests["supplemental-aikb036-t02-t04/aikb-decoupling-2.json"],
                    },
                ],
                historical_evidence_status="NOT_FOUND",
                retroactive_backfill_claimed=False,
            )
            joint_file.write_text(json.dumps(joint_doc, indent=2), encoding="utf-8")

        digests[joint_rel] = _sha(joint_file)
        snapshot["transition_criteria"]["decoupling_tests"]["evidence_ref"] = joint_rel
        snap_file = d_joint / "verification-snapshot.json"
        snap_file.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")

        supplement = {
            "record_type": "M5_APPEND_ONLY_SUPPLEMENT",
            "original_m5_ref": "prod-20261216T143826Z/original-m5-record.json",
            "original_m5_sha256": digests["prod-20261216T143826Z/original-m5-record.json"],
            "original_m5_immutable": True,
            "retroactive_backfill_claimed": False,
            "reverified_at": "2026-12-18T03:10:00Z",
            "code_identity": {
                "repository": "xiefeifeihu/AI-Engineering-Standards",
                "commit_sha": "876cdfa692cd9813e2b16c21248773158f3ae623",
            },
            "owner_approval_traceability": {
                "verification_mode": "LOCAL_CONTROLLED_REF",
                "original_approval_ref": "prod-20261216T143826Z/owner-approvals.json",
                "original_approval_sha256": digests["prod-20261216T143826Z/owner-approvals.json"],
                "auto_generated": False,
            },
            "verification_snapshot_sha256": canonical_json_sha256(snapshot),
            "evidence_sha256": dict(digests),
        }
        supp_file = d_hub / "m5-supplement.json"
        supp_file.write_text(json.dumps(supplement, indent=2), encoding="utf-8")

        return {
            "snapshot": snapshot,
            "snapshot_file": snap_file,
            "digests": digests,
            "supplement": supplement,
            "supplement_file": supp_file,
            "orig_m5_file": orig_m5_file,
            "hub_file": hub_file,
            "aikb_file": aikb_file,
            "joint_file": joint_file,
            "listeners_obs": listeners_obs,
            "listeners_file": listeners_file,
            "ownership_manifest": ownership_manifest,
            "ownership_manifest_file": manifest_file,
            "appr_file": appr_file,
        }

    def test_r06_to_r09_independent_reviewer_counterexample_regressions(self) -> None:
        """Permanent isolated regressions for Reviewer counterexamples R06-R09 with recomputed SHA-256 digests."""
        from tools.validate_shared_infra_cutover import validate_cutover_evidence

        def _sha(p: Path) -> str:
            return hashlib.sha256(p.read_bytes()).hexdigest()

        # R06: Retain T01-T10 but swap Hub and AI-KB responsibilities -> BLOCK/FAIL
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "r06"
            b = self._build_multi_subdir_joint_bundle(
                root,
                hub_cases=["T02", "T04"],
                aikb_cases=["T01", "T03", "T05", "T06", "T07", "T08", "T09", "T10"],
            )
            res = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
            )
            self.assertFalse(res["overall_cutover_certified"])
            self.assertEqual(res["physical_evidence_status"], "FAIL")
            self.assertEqual(res["decoupling_verification"]["case_ownership_verification"]["status"], "BLOCK")
            self.assertTrue(
                any("CROSS_REPO_CASE_OWNERSHIP_MISMATCH" in e for e in res["physical_evidence_errors"]),
                res["physical_evidence_errors"],
            )

        # R07: Remove runtime_config from BOTH Hub and AI-KB original evidence -> FAIL/NOT_VERIFIABLE
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "r07"
            b = self._build_multi_subdir_joint_bundle(root, include_runtime_config=False)
            res = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
            )
            self.assertFalse(res["overall_cutover_certified"])
            self.assertEqual(res["physical_evidence_status"], "FAIL")
            self.assertEqual(res["decoupling_verification"]["runtime_config_verification"]["status"], "NOT_VERIFIABLE")
            self.assertTrue(
                any("CROSS_REPO_RUNTIME_CONFIG_MISSING" in e for e in res["physical_evidence_errors"]),
                res["physical_evidence_errors"],
            )

        # R08: Vault checked_invariants=["mtls_disabled","revocation_failed","audit_unverified"] -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "r08"
            b = self._build_multi_subdir_joint_bundle(root)
            vf = root / "supplemental-hub040-v0.23.3" / "smoke-vault.json"
            vdata = json.loads(vf.read_text(encoding="utf-8"))
            vdata["checked_invariants"] = ["mtls_disabled", "revocation_failed", "audit_unverified"]
            vdata["verification_level"] = "FORMAL_INVARIANT_VERIFICATION"
            vf.write_text(json.dumps(vdata, indent=2), encoding="utf-8")
            new_sha = _sha(vf)
            b["digests"]["supplemental-hub040-v0.23.3/smoke-vault.json"] = new_sha
            b["supplement"]["evidence_sha256"]["supplemental-hub040-v0.23.3/smoke-vault.json"] = new_sha
            res = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
            )
            self.assertFalse(res["overall_cutover_certified"])
            self.assertEqual(res["physical_evidence_status"], "FAIL")
            self.assertEqual(res["component_smoke_scope"]["vault"]["formal_invariant_status"], "FAIL")
            self.assertTrue(
                any("SMOKE_NEGATIVE_INVARIANT_TOKEN" in e for e in res["physical_evidence_errors"]),
                res["physical_evidence_errors"],
            )

        # R09: Ollama checked_invariants=["model_catalog_readable"] only -> FAIL / NOT_VERIFIABLE
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "r09"
            b = self._build_multi_subdir_joint_bundle(root)
            of = root / "supplemental-hub040-v0.23.3" / "smoke-ollama.json"
            odata = json.loads(of.read_text(encoding="utf-8"))
            odata["checked_invariants"] = ["model_catalog_readable"]
            odata["verification_level"] = "FORMAL_INVARIANT_VERIFICATION"
            of.write_text(json.dumps(odata, indent=2), encoding="utf-8")
            new_sha = _sha(of)
            b["digests"]["supplemental-hub040-v0.23.3/smoke-ollama.json"] = new_sha
            b["supplement"]["evidence_sha256"]["supplemental-hub040-v0.23.3/smoke-ollama.json"] = new_sha
            res = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
            )
            self.assertFalse(res["overall_cutover_certified"])
            self.assertEqual(res["physical_evidence_status"], "FAIL")
            self.assertEqual(res["component_smoke_scope"]["ollama"]["basic_smoke_status"], "PASS")
            self.assertEqual(res["component_smoke_scope"]["ollama"]["formal_invariant_status"], "NOT_VERIFIABLE")
            self.assertTrue(
                any("SMOKE_OLLAMA_REACHABILITY_ONLY" in e for e in res["physical_evidence_errors"]),
                res["physical_evidence_errors"],
            )

    def test_f08_case_ownership_manifest_self_declaration_and_runtime_config_matrix(self) -> None:
        """F08: Controlled case ownership manifests, anti-self-declaration, append-only runtime_config binding, and epoch windows."""
        from tools.validate_shared_infra_cutover import validate_cutover_evidence

        def _sha(p: Path) -> str:
            return hashlib.sha256(p.read_bytes()).hexdigest()

        # 1. Self-declared ownership inside evidence under verification MUST be blocked
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "self_decl"
            b = self._build_multi_subdir_joint_bundle(root)
            jf = b["joint_file"]
            jdata = json.loads(jf.read_text(encoding="utf-8"))
            jdata["expected_case_ownership"] = {f"T{i:02d}": "ai-engineering-hub" for i in range(1, 11)}
            jf.write_text(json.dumps(jdata, indent=2), encoding="utf-8")
            jsha = _sha(jf)
            b["digests"]["joint-example/decoupling-joint-8plus2.json"] = jsha
            b["supplement"]["evidence_sha256"]["joint-example/decoupling-joint-8plus2.json"] = jsha
            res = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
            )
            self.assertFalse(res["overall_cutover_certified"])
            self.assertTrue(
                any("CROSS_REPO_CASE_OWNERSHIP_SELF_DECLARATION_FORBIDDEN" in e for e in res["physical_evidence_errors"]),
                res["physical_evidence_errors"],
            )

        # 2. Controlled external case_ownership_manifest supports custom task splits without hardcoding all future tasks
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "custom_plan"
            b = self._build_multi_subdir_joint_bundle(
                root,
                hub_cases=["T01", "T02", "T03", "T05", "T06", "T07", "T08"],
                aikb_cases=["T04", "T09", "T10"],
            )
            custom_manifest = {
                "suite_id": "shared-infra-decoupling-t01-t10",
                "manifest_source": "controlled-custom-task-plan-v1",
                "self_declared": False,
                "case_owners": {
                    "T01": "ai-engineering-hub",
                    "T02": "ai-engineering-hub",
                    "T03": "ai-engineering-hub",
                    "T04": "ai-kb-infra",
                    "T05": "ai-engineering-hub",
                    "T06": "ai-engineering-hub",
                    "T07": "ai-engineering-hub",
                    "T08": "ai-engineering-hub",
                    "T09": "ai-kb-infra",
                    "T10": "ai-kb-infra",
                },
            }
            res_ok = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
                case_ownership_manifest=custom_manifest,
            )
            self.assertTrue(res_ok["overall_cutover_certified"], res_ok["physical_evidence_errors"])
            self.assertEqual(
                res_ok["decoupling_verification"]["case_ownership_verification"]["mapping_source"],
                "CONTROLLED_MANIFEST:controlled-custom-task-plan-v1",
            )

            # Incomplete manifest -> NOT_VERIFIABLE / unverified
            bad_manifest = {"suite_id": "shared-infra-decoupling-t01-t10", "manifest_source": "incomplete", "case_owners": {"T01": "ai-engineering-hub"}}
            res_unv = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
                case_ownership_manifest=bad_manifest,
            )
            self.assertFalse(res_unv["overall_cutover_certified"])
            self.assertTrue(any("CROSS_REPO_CASE_OWNERSHIP_UNVERIFIED" in e for e in res_unv["physical_evidence_errors"]))

        # 3. Append-only runtime_config_binding for legacy immutable evidence (provenance positive + backfill negative)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rt_binding"
            b = self._build_multi_subdir_joint_bundle(root, include_runtime_config=False)
            prov_hub = {
                "commit_sha": "affa3cb442b8afedc32e311998d796de5a26fe6a",
                "captured_at": "2026-12-17T10:14:00Z",
                "runtime_config": {
                    "ownership_state": "EFFECTIVE",
                    "cloud_cpa_endpoint": "https://cpa.in.ecarx.eu.org/v1",
                    "vault_endpoint": "https://127.0.0.1:8443",
                    "standards_contract_version": "3.2.0",
                    "config_epoch": "epoch-2026-12-17",
                },
            }
            prov_aikb = {
                "commit_sha": "d4e634b73773b2ba76f1469d30547692d2ffb05c",
                "captured_at": "2026-12-18T02:44:00Z",
                "runtime_config": {
                    "ownership_state": "EFFECTIVE",
                    "cloud_cpa_endpoint": "https://cpa.in.ecarx.eu.org/v1",
                    "vault_endpoint": "https://127.0.0.1:8443",
                    "standards_contract_version": "3.2.0",
                    "config_epoch": "epoch-2026-12-17",
                },
            }
            ph_file = root / "supplemental-hub040-v0.23.3" / "hub-runtime-env.json"
            pa_file = root / "supplemental-aikb036-t02-t04" / "aikb-runtime-env.json"
            ph_file.write_text(json.dumps(prov_hub, indent=2), encoding="utf-8")
            pa_file.write_text(json.dumps(prov_aikb, indent=2), encoding="utf-8")
            ph_sha, pa_sha = _sha(ph_file), _sha(pa_file)
            b["digests"]["supplemental-hub040-v0.23.3/hub-runtime-env.json"] = ph_sha
            b["digests"]["supplemental-aikb036-t02-t04/aikb-runtime-env.json"] = pa_sha

            jf = b["joint_file"]
            jdata = json.loads(jf.read_text(encoding="utf-8"))
            jdata["sources"][0]["runtime_config_binding"] = {
                "bound_source_commit_sha": "affa3cb442b8afedc32e311998d796de5a26fe6a",
                "bound_source_executed_at": "2026-12-17T10:15:00Z",
                "bound_source_sha256": b["digests"]["supplemental-hub040-v0.23.3/hub-decoupling-8.json"],
                "captured_at": "2026-12-17T10:14:00Z",
                "backfilled_from_current_config": False,
                "provenance_ref": "supplemental-hub040-v0.23.3/hub-runtime-env.json",
                "provenance_sha256": ph_sha,
            }
            jdata["sources"][1]["runtime_config_binding"] = {
                "bound_source_commit_sha": "d4e634b73773b2ba76f1469d30547692d2ffb05c",
                "bound_source_executed_at": "2026-12-18T02:45:00Z",
                "bound_source_sha256": b["digests"]["supplemental-aikb036-t02-t04/aikb-decoupling-2.json"],
                "captured_at": "2026-12-18T02:44:00Z",
                "backfilled_from_current_config": False,
                "provenance_ref": "supplemental-aikb036-t02-t04/aikb-runtime-env.json",
                "provenance_sha256": pa_sha,
            }
            jf.write_text(json.dumps(jdata, indent=2), encoding="utf-8")
            jsha = _sha(jf)
            b["digests"]["joint-example/decoupling-joint-8plus2.json"] = jsha
            b["supplement"]["evidence_sha256"] = dict(b["digests"])
            res_bind_ok = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
            )
            self.assertTrue(res_bind_ok["overall_cutover_certified"], res_bind_ok["physical_evidence_errors"])

            # Backfill negative: captured_at AFTER historical test executed_at -> REJECTED!
            jdata["sources"][0]["runtime_config_binding"]["captured_at"] = "2026-12-18T05:00:00Z"
            jf.write_text(json.dumps(jdata, indent=2), encoding="utf-8")
            jsha2 = _sha(jf)
            b["digests"]["joint-example/decoupling-joint-8plus2.json"] = jsha2
            b["supplement"]["evidence_sha256"]["joint-example/decoupling-joint-8plus2.json"] = jsha2
            res_backfill = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
            )
            self.assertFalse(res_backfill["overall_cutover_certified"])
            self.assertTrue(
                any("CROSS_REPO_RUNTIME_CONFIG_BACKFILL_FORBIDDEN" in e for e in res_backfill["physical_evidence_errors"]),
                res_backfill["physical_evidence_errors"],
            )

        # 4. Different config_epoch with verifiable epoch_compatibility window passes; without it fails
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "epoch_window"
            b = self._build_multi_subdir_joint_bundle(
                root,
                hub_runtime_config={
                    "ownership_state": "EFFECTIVE",
                    "cloud_cpa_endpoint": "https://cpa.in.ecarx.eu.org/v1",
                    "vault_endpoint": "https://127.0.0.1:8443",
                    "standards_contract_version": "3.2.0",
                    "config_epoch": "epoch-2026-12-17",
                },
                aikb_runtime_config={
                    "ownership_state": "EFFECTIVE",
                    "cloud_cpa_endpoint": "https://cpa.in.ecarx.eu.org/v1",
                    "vault_endpoint": "https://127.0.0.1:8443",
                    "standards_contract_version": "3.2.0",
                    "config_epoch": "epoch-2026-12-18",
                },
            )
            res_no_win = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
            )
            self.assertFalse(res_no_win["overall_cutover_certified"])

            ec_doc = {
                "compatible_epochs": ["epoch-2026-12-17", "epoch-2026-12-18"],
                "breaking_config_changes": False,
                "compatibility_basis": "Non-breaking additive AI-KB test run under identical STD-002 endpoints and Vault isolation",
            }
            ec_file = root / "joint-example" / "epoch-compat.json"
            ec_file.write_text(json.dumps(ec_doc, indent=2), encoding="utf-8")
            ec_sha = _sha(ec_file)
            b["digests"]["joint-example/epoch-compat.json"] = ec_sha

            jf = b["joint_file"]
            jdata = json.loads(jf.read_text(encoding="utf-8"))
            jdata["epoch_compatibility"] = {
                "compatible_epochs": ["epoch-2026-12-17", "epoch-2026-12-18"],
                "breaking_config_changes": False,
                "compatibility_basis": ec_doc["compatibility_basis"],
                "auto_generated": False,
                "evidence_ref": "joint-example/epoch-compat.json",
                "evidence_sha256": ec_sha,
            }
            jf.write_text(json.dumps(jdata, indent=2), encoding="utf-8")
            jsha = _sha(jf)
            b["digests"]["joint-example/decoupling-joint-8plus2.json"] = jsha
            b["supplement"]["evidence_sha256"] = dict(b["digests"])
            res_win_ok = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
            )
            self.assertTrue(res_win_ok["overall_cutover_certified"], res_win_ok["physical_evidence_errors"])
            self.assertTrue(res_win_ok["decoupling_verification"]["applicability_scope"]["epoch_compatibility_verified"])

    def test_f09_component_formal_invariant_proof_and_m4_reuse_matrix(self) -> None:
        """F09: Exhaustive negative matrix (negative tokens, unknown, empty, reachability-only, bad reuse) + structured & M4 reuse positives."""
        from tools.validate_shared_infra_cutover import validate_cutover_evidence

        def _sha(p: Path) -> str:
            return hashlib.sha256(p.read_bytes()).hexdigest()

        # Negative matrix covering every item in F09 specification
        neg_cases = [
            ("vault_mtls_disabled", "vault", {"checked_invariants": ["mtls_disabled", "monotonic_revocation", "audit_append_only"]}, "SMOKE_NEGATIVE_INVARIANT_TOKEN"),
            ("vault_mtls_not_verified", "vault", {"checked_invariants": ["mtls_not_verified", "monotonic_revocation", "audit_append_only"]}, "SMOKE_NEGATIVE_INVARIANT_TOKEN"),
            ("vault_revocation_failed", "vault", {"checked_invariants": ["mtls", "revocation_failed", "audit_append_only"]}, "SMOKE_NEGATIVE_INVARIANT_TOKEN"),
            ("vault_audit_unverified", "vault", {"checked_invariants": ["mtls", "monotonic_revocation", "audit_unverified"]}, "SMOKE_NEGATIVE_INVARIANT_TOKEN"),
            ("vault_audit_disabled", "vault", {"checked_invariants": ["mtls", "monotonic_revocation", "audit_disabled"]}, "SMOKE_NEGATIVE_INVARIANT_TOKEN"),
            ("vault_unknown_invariant", "vault", {"checked_invariants": ["mtls", "monotonic_revocation", "audit_append_only", "unknown_invariant"]}, "SMOKE_UNKNOWN_INVARIANT"),
            ("vault_empty_invariants", "vault", {"checked_invariants": []}, "SMOKE_VAULT_INVARIANTS_EMPTY"),
            ("vault_tcp_systemd_only", "vault", {"checked_invariants": ["tcp_connect", "systemd_active"]}, "SMOKE_VAULT_REACHABILITY_ONLY"),
            ("cpa_http_401_only", "cpa", {"checked_invariants": ["http_401"]}, "SMOKE_CPA_REACHABILITY_ONLY"),
            ("ollama_catalog_only", "ollama", {"checked_invariants": ["model_catalog_readable"]}, "SMOKE_OLLAMA_REACHABILITY_ONLY"),
            ("reused_nonexistent_ref", "vault", {"reused_acceptance_evidence_ref": "prod-20261216T143826Z/does-not-exist.json"}, "SMOKE_REUSED_EVIDENCE_PATH_INVALID"),
            (
                "formal_level_contradicts_failed_proof",
                "vault",
                {
                    "checked_invariants": [],
                    "invariant_proofs": [
                        {
                            "invariant_id": "mtls",
                            "result": "FAIL",
                            "evidence_ref": "SELF",
                            "verified_at": "2026-12-17T10:18:00Z",
                            "source_commit": "affa3cb442b8afedc32e311998d796de5a26fe6a",
                        }
                    ],
                },
                "SMOKE_INVARIANT_PROOF[vault:mtls]_NOT_PASS",
            ),
        ]

        for label, comp, overrides, expected_err in neg_cases:
            with self.subTest(f09_neg=label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / label
                b = self._build_multi_subdir_joint_bundle(root)
                rel = f"supplemental-hub040-v0.23.3/smoke-{comp}.json"
                sf = root / rel
                sdata = json.loads(sf.read_text(encoding="utf-8"))
                sdata.update(overrides)
                sf.write_text(json.dumps(sdata, indent=2), encoding="utf-8")
                nsha = _sha(sf)
                b["digests"][rel] = nsha
                b["supplement"]["evidence_sha256"][rel] = nsha
                res = validate_cutover_evidence(
                    snapshot=b["snapshot"],
                    evidence_root=root,
                    evidence_digests=b["digests"],
                    supplement_record=b["supplement"],
                    original_m5_path=b["orig_m5_file"],
                    listener_observations=b["listeners_obs"],
                )
                self.assertFalse(res["overall_cutover_certified"])
                self.assertTrue(
                    any(expected_err in e for e in res["physical_evidence_errors"]),
                    f"{label}: expected {expected_err}, got {res['physical_evidence_errors']}",
                )

        # Positive + Negative M4 Reuse + Structured Proof (both SELF and external evidence_ref without hash loop)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "m4_reuse"
            b = self._build_multi_subdir_joint_bundle(root)

            # Create real controlled M4 Vault acceptance file in prod-20261216T143826Z/
            m4_vault = {
                "component": "vault",
                "test_id": "m4-vault-formal-acceptance-001",
                "executed_at": "2026-12-16T14:20:00Z",
                "result": "PASS",
                "status": "PASS",
                "verification_level": "FORMAL_INVARIANT_VERIFICATION",
                "invariant_proofs": [
                    {
                        "invariant_id": "mtls",
                        "result": "PASS",
                        "evidence_ref": "SELF",
                        "verified_at": "2026-12-16T14:20:00Z",
                        "source_commit": "affa3cb442b8afedc32e311998d796de5a26fe6a",
                    },
                    {
                        "invariant_id": "monotonic_revocation",
                        "result": "PASS",
                        "evidence_ref": "SELF",
                        "verified_at": "2026-12-16T14:20:00Z",
                        "source_commit": "affa3cb442b8afedc32e311998d796de5a26fe6a",
                    },
                    {
                        "invariant_id": "audit_append_only",
                        "result": "PASS",
                        "evidence_ref": "SELF",
                        "verified_at": "2026-12-16T14:20:00Z",
                        "source_commit": "affa3cb442b8afedc32e311998d796de5a26fe6a",
                    },
                ],
            }
            m4_rel = "prod-20261216T143826Z/vault-m4-formal-acceptance.json"
            m4_file = root / m4_rel
            m4_file.write_text(json.dumps(m4_vault, indent=2), encoding="utf-8")
            m4_sha = _sha(m4_file)
            b["digests"][m4_rel] = m4_sha

            # Wire smoke-vault.json to reuse controlled M4 evidence + external structured proof
            v_rel = "supplemental-hub040-v0.23.3/smoke-vault.json"
            vf = root / v_rel
            vf.write_text(
                json.dumps(
                    {
                        "component": "vault",
                        "test_id": "smoke-vault-m4-reused",
                        "executed_at": "2026-12-17T10:18:00Z",
                        "result": "PASS",
                        "status": "PASS",
                        "verification_level": "FORMAL_INVARIANT_VERIFICATION",
                        "reused_acceptance_evidence_ref": m4_rel,
                        "reused_acceptance_evidence_sha256": m4_sha,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            b["digests"][v_rel] = _sha(vf)
            b["supplement"]["evidence_sha256"] = dict(b["digests"])

            # Positive M4 reuse -> PASS
            res_ok = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
            )
            self.assertTrue(res_ok["overall_cutover_certified"], res_ok["physical_evidence_errors"])
            self.assertEqual(res_ok["component_smoke_scope"]["vault"]["reused_evidence_verification"]["status"], "VERIFIED")

            # Negative: reused SHA-256 mismatch -> FAIL
            v_bad_sha = json.loads(vf.read_text(encoding="utf-8"))
            v_bad_sha["reused_acceptance_evidence_sha256"] = "0" * 64
            vf.write_text(json.dumps(v_bad_sha, indent=2), encoding="utf-8")
            b["digests"][v_rel] = _sha(vf)
            b["supplement"]["evidence_sha256"][v_rel] = _sha(vf)
            res_bsha = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
            )
            self.assertFalse(res_bsha["overall_cutover_certified"])
            self.assertTrue(
                any("SMOKE_REUSED_EVIDENCE_DIGEST_CONFLICT" in e or "SMOKE_REUSED_EVIDENCE_SHA256_MISMATCH" in e for e in res_bsha["physical_evidence_errors"]),
                res_bsha["physical_evidence_errors"],
            )

            # Negative: reused component mismatch (CPA file reused for Vault) -> FAIL
            cpa_rel = "supplemental-hub040-v0.23.3/smoke-cpa.json"
            v_wrong_comp = json.loads(vf.read_text(encoding="utf-8"))
            v_wrong_comp["reused_acceptance_evidence_ref"] = cpa_rel
            v_wrong_comp["reused_acceptance_evidence_sha256"] = b["digests"][cpa_rel]
            vf.write_text(json.dumps(v_wrong_comp, indent=2), encoding="utf-8")
            b["digests"][v_rel] = _sha(vf)
            b["supplement"]["evidence_sha256"][v_rel] = _sha(vf)
            res_wcomp = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=b["orig_m5_file"],
                listener_observations=b["listeners_obs"],
            )
            self.assertFalse(res_wcomp["overall_cutover_certified"])
            self.assertTrue(
                any("SMOKE_REUSED_EVIDENCE_COMPONENT_MISMATCH" in e for e in res_wcomp["physical_evidence_errors"]),
                res_wcomp["physical_evidence_errors"],
            )

    def test_f10_multi_subdirectory_controlled_root_and_cli_e2e(self) -> None:
        """F10: Real CLI E2E across multi-subdirectory controlled-root + containment, junction/symlink, cross-drive, and immutability checks."""
        import subprocess
        import sys
        from tools.validate_shared_infra_cutover import validate_controlled_file_path

        validator_script = str(ROOT / "tools" / "validate_shared_infra_cutover.py")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "controlled-root"
            b = self._build_multi_subdir_joint_bundle(root, use_cli_merge=True)

            # Capture exact original bytes & SHA-256 before CLI execution
            orig_bytes_before = b["orig_m5_file"].read_bytes()
            hub_bytes_before = b["hub_file"].read_bytes()
            aikb_bytes_before = b["aikb_file"].read_bytes()

            # 1. Real CLI E2E formal certification across all 4 subdirectories -> exit 0, all 5 gates PASS
            p_ok = subprocess.run(
                [
                    sys.executable,
                    validator_script,
                    "joint-example/verification-snapshot.json",
                    "--evidence-root",
                    str(root),
                    "--supplement",
                    "supplemental-hub040-v0.23.3/m5-supplement.json",
                    "--original-m5",
                    "prod-20261216T143826Z/original-m5-record.json",
                    "--listeners-json",
                    "supplemental-hub040-v0.23.3/listeners-observation.json",
                    "--case-ownership-manifest",
                    "joint-example/case-ownership-manifest.json",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(p_ok.returncode, 0, p_ok.stdout + p_ok.stderr)
            out_ok = json.loads(p_ok.stdout)
            self.assertTrue(out_ok["overall_cutover_certified"])
            for g in (
                "ROOT_SCHEMA_VALIDATION",
                "STRICT_SCHEMA_GATE",
                "PHYSICAL_EVIDENCE_VALIDATION",
                "LISTENER_CLASSIFICATION",
                "FORMAL_CUTOVER_CERTIFICATION",
            ):
                self.assertEqual(out_ok["gates"][g], "PASS")
            self.assertEqual(out_ok["decoupling_verification"]["historical_evidence_status"], "NOT_FOUND")
            self.assertFalse(out_ok["decoupling_verification"]["applicability_scope"]["retroactive_backfill_claimed"])

            # Verify original files remained 100% immutable byte-for-byte
            self.assertEqual(b["orig_m5_file"].read_bytes(), orig_bytes_before)
            self.assertEqual(b["hub_file"].read_bytes(), hub_bytes_before)
            self.assertEqual(b["aikb_file"].read_bytes(), aikb_bytes_before)

            # 2. Outside-root injection on --original-m5, --supplement, --listeners-json, --approval-traceability-json MUST ALL FAIL
            outside_dir = Path(tmp) / "outside"
            outside_dir.mkdir(parents=True, exist_ok=True)
            out_orig = outside_dir / "original-m5-record.json"
            out_orig.write_bytes(orig_bytes_before)
            out_supp = outside_dir / "m5-supplement.json"
            out_supp.write_bytes(b["supplement_file"].read_bytes())
            out_list = outside_dir / "listeners.json"
            out_list.write_bytes(b["listeners_file"].read_bytes())
            out_appr = outside_dir / "approval-trace.json"
            out_appr.write_text(json.dumps(b["supplement"]["owner_approval_traceability"]), encoding="utf-8")

            escape_cmds = [
                ("outside_original_m5", ["--supplement", str(b["supplement_file"]), "--original-m5", str(out_orig), "--listeners-json", str(b["listeners_file"])]),
                ("outside_supplement", ["--supplement", str(out_supp), "--original-m5", str(b["orig_m5_file"]), "--listeners-json", str(b["listeners_file"])]),
                ("outside_listeners", ["--supplement", str(b["supplement_file"]), "--original-m5", str(b["orig_m5_file"]), "--listeners-json", str(out_list)]),
                ("outside_approval_trace", ["--approval-traceability-json", str(out_appr), "--listeners-json", str(b["listeners_file"])]),
                ("traversal_original_m5", ["--supplement", str(b["supplement_file"]), "--original-m5", str(root / "prod-20261216T143826Z" / ".." / ".." / "outside" / "original-m5-record.json"), "--listeners-json", str(b["listeners_file"])]),
            ]
            for label, extra_args in escape_cmds:
                with self.subTest(cli_escape=label):
                    p_esc = subprocess.run(
                        [sys.executable, validator_script, str(b["snapshot_file"]), "--evidence-root", str(root), *extra_args, "--json"],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                    )
                    self.assertNotEqual(p_esc.returncode, 0, f"{label} should have failed: {p_esc.stdout}")
                    rep_esc = json.loads(p_esc.stdout)
                    self.assertFalse(rep_esc["overall_cutover_certified"])
                    self.assertTrue(
                        any("OUTSIDE_EVIDENCE_ROOT" in e for e in rep_esc["physical_evidence_errors"]),
                        f"{label}: {rep_esc['physical_evidence_errors']}",
                    )

            # 3. Direct Python API check: original_m5_path outside evidence_root MUST NOT bypass containment!
            from tools.validate_shared_infra_cutover import validate_cutover_evidence
            res_api_esc = validate_cutover_evidence(
                snapshot=b["snapshot"],
                evidence_root=root,
                evidence_digests=b["digests"],
                supplement_record=b["supplement"],
                original_m5_path=out_orig,
                listener_observations=b["listeners_obs"],
            )
            self.assertFalse(res_api_esc["overall_cutover_certified"])
            self.assertTrue(any("OUTSIDE_EVIDENCE_ROOT" in e for e in res_api_esc["physical_evidence_errors"]))

            # 4. Platform-specific NTFS Junction (Windows) / Symlink (POSIX) & Cross-Drive containment checks
            if sys.platform == "win32":
                junc_dir = root / "junction-escape"
                mk = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(junc_dir), str(outside_dir)],
                    capture_output=True,
                    text=True,
                )
                if mk.returncode == 0 and junc_dir.exists():
                    try:
                        ok_j, _, _, j_reason = validate_controlled_file_path(
                            root, junc_dir / "original-m5-record.json", label="JUNCTION_TEST"
                        )
                        self.assertFalse(ok_j)
                        self.assertIn("REPARSE_POINT", j_reason)
                    finally:
                        subprocess.run(["cmd", "/c", "rmdir", str(junc_dir)], capture_output=True)

                # Cross-drive path rejection on Windows
                other_drive = "Z:" if root.resolve().drive.upper() != "Z:" else "Y:"
                ok_cd, _, _, cd_reason = validate_controlled_file_path(
                    root, Path(f"{other_drive}\\outside\\original-m5-record.json"), label="CROSS_DRIVE_TEST"
                )
                self.assertFalse(ok_cd)
                self.assertIn("CROSS_DRIVE_FORBIDDEN", cd_reason)
            else:
                sym_dir = root / "symlink-escape"
                os.symlink(outside_dir, sym_dir)
                ok_s, _, _, s_reason = validate_controlled_file_path(
                    root, sym_dir / "original-m5-record.json", label="SYMLINK_TEST"
                )
                self.assertFalse(ok_s)
                self.assertIn("SYMLINK_FORBIDDEN", s_reason)

            # 5. Legitimate --schema-precheck-only with temporary snapshot outside evidence_root continues to work cleanly
            tmp_snap = outside_dir / "precheck-snap.json"
            tmp_snap.write_bytes(b["snapshot_file"].read_bytes())
            p_pre = subprocess.run(
                [sys.executable, validator_script, str(tmp_snap), "--schema-precheck-only", "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(p_pre.returncode, 0, p_pre.stdout + p_pre.stderr)
            pre_out = json.loads(p_pre.stdout)
            self.assertTrue(pre_out["schema_precheck_passed"])
            self.assertFalse(pre_out["overall_cutover_certified"])

    def test_f11_container_without_git_runtime_identity_contract(self) -> None:
        """F11: Honest runtime identity in slim containers without git CLI (FileNotFoundError) + trusted non-Git alternatives."""
        import shutil
        import subprocess
        import sys
        from unittest import mock
        from tools.standards_sync.core import (
            resolve_runtime_standards_identity,
            verify_project_lock,
        )

        # 1. Runtime acceptance schema remains backward-compatible and accepts F11 runtime_identity fields
        rt_schema = json.loads((ROOT / "schemas" / "runtime-acceptance.schema.json").read_text(encoding="utf-8"))
        rt_payload = {
            "runtime_acceptance": False,
            "service": "AI-Hub",
            "version": "v0.23.3",
            "commit": "affa3cb442b8afedc32e311998d796de5a26fe6a",
            "build_commit": "affa3cb442b8afedc32e311998d796de5a26fe6a",
            "checks_total": 1,
            "checks_pass": 0,
            "checks_fail": 1,
            "failed_components": ["standards_identity"],
            "runtime_identity": {
                "source_commit": "affa3cb442b8afedc32e311998d796de5a26fe6a",
                "build_commit": "affa3cb442b8afedc32e311998d796de5a26fe6a",
                "live_commit": "affa3cb442b8afedc32e311998d796de5a26fe6a",
                "locked_standards_commit": "837a2f00756905aceb902afb47dc36e248578bc3",
                "standards_source": "READONLY_MOUNT_NO_GIT",
                "standards_actual_commit": "UNVERIFIED",
                "standards_verification_status": "UNVERIFIABLE_NO_GIT",
                "standards_verification_reason": "CONTAINER_GIT_UNAVAILABLE",
                "worktree_relation": "UNKNOWN",
                "drift_verification_status": "UNKNOWN",
            },
        }
        jsonschema.validate(instance=rt_payload, schema=rt_schema)

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "consumer_hub"
            std_mount = Path(tmp) / "readonly_standards"
            proj.mkdir(parents=True)
            std_mount.mkdir(parents=True)
            (std_mount / ".git").mkdir()  # Simulate mounted repo directory inside slim container with no git binary
            (std_mount / "VERSION").write_text("3.2.0\n", encoding="utf-8")
            shutil.copytree(ROOT / "schemas", std_mount / "schemas")

            locked_commit = "837a2f00756905aceb902afb47dc36e248578bc3"
            lock_obj = {
                "schema_version": "1.0.0",
                "repository": "xiefeifeihu/AI-Engineering-Standards",
                "version": "3.2.0",
                "tag": "v3.2.0",
                "tag_object_sha": "dc4d2e088a539a057113d6f11de50cbb867c265c",
                "peeled_commit": locked_commit,
                "locked_at": "2026-12-16T14:40:52Z",
                "lock_reason": "Synthetic consumer v3.2.0 lock",
                "approval_evidence_ref": "docs/DECISION-RECORD.md",
                "previous_locks": [],
            }
            (proj / "standards.lock.json").write_text(json.dumps(lock_obj, indent=2), encoding="utf-8")
            import yaml

            manifest_doc = yaml.safe_load((ROOT / "engineering-manifest.yaml").read_text(encoding="utf-8"))
            manifest_doc["project"]["id"] = "synthetic-hub"
            manifest_doc["project"]["name"] = "Synthetic Hub"
            manifest_doc["project"]["repository"] = "xiefeifeihu/AI-Engineering-Hub"
            manifest_doc["standards"] = {
                "repository": "xiefeifeihu/AI-Engineering-Standards",
                "version": "3.2.0",
                "tag": "v3.2.0",
                "tag_object_sha": "dc4d2e088a539a057113d6f11de50cbb867c265c",
                "peeled_commit": locked_commit,
                "lock_file": "standards.lock.json",
            }
            (proj / "engineering-manifest.yaml").write_text(
                yaml.safe_dump(manifest_doc, sort_keys=False, allow_unicode=True),
                encoding="utf-8",
            )

            # 2. Simulate missing git CLI (`FileNotFoundError`) -> UNVERIFIABLE_NO_GIT / CONTAINER_GIT_UNAVAILABLE (NO false MATCH or MISMATCH!)
            with mock.patch("tools.standards_sync.core.subprocess.run", side_effect=FileNotFoundError("git not found")):
                id_res = resolve_runtime_standards_identity(project_root=proj, standards_root=std_mount)
                self.assertEqual(id_res["locked_standards_commit"], locked_commit)
                self.assertEqual(id_res["standards_actual_commit"], "UNVERIFIED")
                self.assertEqual(id_res["standards_verification_status"], "UNVERIFIABLE_NO_GIT")
                self.assertEqual(id_res["standards_verification_reason"], "CONTAINER_GIT_UNAVAILABLE")
                self.assertEqual(id_res["worktree_relation"], "UNKNOWN")
                self.assertEqual(id_res["drift_verification_status"], "UNKNOWN")
                self.assertFalse(id_res["release_gate_satisfied"])

                # verify_project_lock MUST return NOT_VERIFIABLE (not false BLOCK_MISMATCH/UNTAGGED_OR_MISSING_TAG!)
                v_res = verify_project_lock(project_root=proj, standards_root=std_mount)
                self.assertEqual(v_res["status"], "NOT_VERIFIABLE")
                self.assertEqual(v_res["standards_actual_commit"], "UNVERIFIED")
                self.assertEqual(v_res["standards_verification_status"], "UNVERIFIABLE_NO_GIT")
                self.assertEqual(v_res["standards_verification_reason"], "CONTAINER_GIT_UNAVAILABLE")
                self.assertEqual(v_res["drift_verification_status"], "UNKNOWN")
                self.assertEqual(v_res["errors"], [])

                # 3. Trusted read-only artifact SHA-256 manifest without Git -> MATCH when valid, MISMATCH when tampered
                ver_sha = hashlib.sha256((std_mount / "VERSION").read_bytes()).hexdigest()
                art_ok = resolve_runtime_standards_identity(
                    project_root=proj,
                    standards_root=std_mount,
                    trusted_artifact_manifest={
                        "commit_sha": locked_commit,
                        "source": "TRUSTED_ARTIFACT_DIGEST",
                        "files_sha256": {"VERSION": ver_sha},
                    },
                )
                self.assertEqual(art_ok["standards_verification_status"], "MATCH")
                self.assertEqual(art_ok["drift_verification_status"], "MATCH")
                self.assertEqual(art_ok["standards_actual_commit"], locked_commit)
                self.assertTrue(art_ok["release_gate_satisfied"])

                art_bad = resolve_runtime_standards_identity(
                    project_root=proj,
                    standards_root=std_mount,
                    trusted_artifact_manifest={
                        "commit_sha": locked_commit,
                        "source": "TRUSTED_ARTIFACT_DIGEST",
                        "files_sha256": {"VERSION": "0" * 64},
                    },
                )
                self.assertEqual(art_bad["standards_verification_status"], "MISMATCH")
                self.assertEqual(art_bad["drift_verification_status"], "MISMATCH")
                self.assertFalse(art_bad["release_gate_satisfied"])

                # 3b. Trusted build identity positive, mismatch, missing/unverified, and conflicting metadata checks
                bld_ok = resolve_runtime_standards_identity(
                    project_root=proj,
                    standards_root=std_mount,
                    trusted_build_identity={
                        "standards_commit": locked_commit,
                        "source": "TRUSTED_BUILD_IDENTITY",
                        "integrity_verified": True,
                    },
                )
                self.assertEqual(bld_ok["standards_verification_status"], "MATCH")
                self.assertEqual(bld_ok["standards_verification_reason"], "TRUSTED_BUILD_IDENTITY_VERIFIED")
                self.assertTrue(bld_ok["release_gate_satisfied"])

                bld_mm = resolve_runtime_standards_identity(
                    project_root=proj,
                    standards_root=std_mount,
                    trusted_build_identity={
                        "standards_commit": "9" * 40,
                        "source": "TRUSTED_BUILD_IDENTITY",
                        "integrity_verified": True,
                    },
                )
                self.assertEqual(bld_mm["standards_verification_status"], "MISMATCH")
                self.assertEqual(bld_mm["standards_verification_reason"], "BUILD_IDENTITY_COMMIT_MISMATCH")
                self.assertFalse(bld_mm["release_gate_satisfied"])

                bld_unv = resolve_runtime_standards_identity(
                    project_root=proj,
                    standards_root=std_mount,
                    trusted_build_identity={
                        "standards_commit": locked_commit,
                        "source": "TRUSTED_BUILD_IDENTITY",
                        "integrity_verified": False,
                    },
                )
                self.assertEqual(bld_unv["standards_verification_status"], "UNVERIFIABLE_NO_GIT")
                self.assertEqual(bld_unv["standards_verification_reason"], "UNVERIFIED_OR_INCOMPLETE_BUILD_IDENTITY")
                self.assertFalse(bld_unv["release_gate_satisfied"])
                self.assertTrue(any("UNVERIFIED_OR_INCOMPLETE_BUILD_IDENTITY" in e for e in bld_unv["errors"]))

                conf_meta = resolve_runtime_standards_identity(
                    project_root=proj,
                    standards_root=std_mount,
                    trusted_artifact_manifest={
                        "commit_sha": locked_commit,
                        "source": "TRUSTED_ARTIFACT_DIGEST",
                        "files_sha256": {"VERSION": ver_sha},
                    },
                    trusted_build_identity={
                        "standards_commit": "9" * 40,
                        "source": "TRUSTED_BUILD_IDENTITY",
                        "integrity_verified": True,
                    },
                )
                self.assertEqual(conf_meta["standards_verification_status"], "MISMATCH")
                self.assertEqual(conf_meta["standards_verification_reason"], "CONFLICTING_TRUSTED_IDENTITY_METADATA")
                self.assertFalse(conf_meta["release_gate_satisfied"])

                # 4. Independent host verification record preserves explicit evidence_source alongside container UNVERIFIABLE_NO_GIT
                host_obs = resolve_runtime_standards_identity(
                    project_root=proj,
                    standards_root=std_mount,
                    host_verification_record={
                        "evidence_source": "host-git-audit-2026-12-18",
                        "observed_at": "2026-12-18T03:00:00Z",
                        "host_actual_commit": "91b13230e8be2866866b55f15f982ecf0c67d6fc",
                        "worktree_relation": "UPSTREAM_NEWER_RELEASE_LOCKED_SNAPSHOT",
                        "drift_status": "MISMATCH",
                    },
                )
                self.assertEqual(host_obs["standards_verification_status"], "UNVERIFIABLE_NO_GIT")
                self.assertIsNotNone(host_obs["host_drift_observation"])
                self.assertEqual(host_obs["host_drift_observation"]["evidence_source"], "host-git-audit-2026-12-18")
                self.assertEqual(host_obs["host_drift_observation"]["drift_status"], "MISMATCH")

        # 5. Live CLI `standards_sync/cli.py runtime-identity` runs cleanly on Standards repo itself
        p_ri = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "standards_sync" / "cli.py"), "runtime-identity", "--project-root", str(ROOT)],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertIn(p_ri.returncode, (0, 1, 2), p_ri.stderr)
        ri_data = json.loads(p_ri.stdout)
        for req_key in (
            "locked_standards_commit",
            "standards_source",
            "standards_actual_commit",
            "standards_verification_status",
            "standards_verification_reason",
            "worktree_relation",
            "drift_verification_status",
        ):
            self.assertIn(req_key, ri_data)

    def test_aikb_candidate_proposal_remains_strictly_proposed(self) -> None:
        """Invariant (e): AI-KB candidate proposal registry must remain PROPOSED / CANDIDATE (never EFFECTIVE / APPROVED)."""
        prop_path = ROOT / "docs" / "proposals" / "PROPOSAL-AIKB-CANDIDATE-STANDARDS-FEEDBACK-ASSESSMENT.md"
        self.assertTrue(prop_path.is_file())
        text = prop_path.read_text(encoding="utf-8")
        self.assertIn('status: "CANDIDATE"', text)
        self.assertIn('approval_status: "NOT_SUBMITTED"', text)
        self.assertEqual(text.count("- **CANDIDATE_STATUS**: `PROPOSED`"), 4)
        self.assertNotIn('status: "ACTIVE"', text)
        self.assertNotIn('status: "EFFECTIVE"', text)
        self.assertNotIn('approval_status: "OWNER_APPROVED"', text)
        self.assertNotIn('approval_status: "AI_APPROVED"', text)
        self.assertNotIn("- **CANDIDATE_STATUS**: `EFFECTIVE`", text)

    def test_d2_f02_windows_8dot3_short_path_and_reparse_boundary_matrix(self) -> None:
        """D2-F02: Canonicalize Windows 8.3 short names (RUNNER~1 vs runneradmin) while preserving
        segment-by-segment reparse/symlink/junction checks, sibling-prefix protection, cross-drive & .. blocking,
        and parent directory verification for uncreated output targets."""
        import subprocess
        import sys
        from unittest import mock
        import tools.validate_shared_infra_cutover as cutover_mod
        from tools.validate_shared_infra_cutover import (
            validate_controlled_file_path,
            validate_controlled_target_path,
            validate_cutover_evidence,
        )

        validator_script = str(ROOT / "tools" / "validate_shared_infra_cutover.py")

        def _win32_short_path(p: Path) -> Path:
            if sys.platform != "win32":
                return p
            import ctypes

            buf = ctypes.create_unicode_buffer(2048)
            res = ctypes.windll.kernel32.GetShortPathNameW(str(p), buf, len(buf))
            if 0 < res < len(buf) and buf.value:
                return Path(buf.value)
            return p

        # Part 1: Live Win32 8.3 short-path vs long-path E2E matrix on Windows
        if sys.platform == "win32":
            with tempfile.TemporaryDirectory() as tmp:
                long_base = Path(tmp) / "long_runneradmin_dir_name"
                long_root = long_base / "controlled-evidence-root"
                b = self._build_multi_subdir_joint_bundle(long_root, use_cli_merge=True)

                outside_long = long_base / "outside_secret_root"
                outside_long.mkdir(parents=True, exist_ok=True)
                outside_orig = outside_long / "original-m5-record.json"
                outside_orig.write_bytes(b["orig_m5_file"].read_bytes())

                sibling_long = long_base / "controlled-evidence-root-extra"
                sibling_long.mkdir(parents=True, exist_ok=True)
                sibling_orig = sibling_long / "original-m5-record.json"
                sibling_orig.write_bytes(b["orig_m5_file"].read_bytes())

                resolved_long_root = long_root.resolve(strict=True)
                short_root = _win32_short_path(resolved_long_root)
                long_orig = b["orig_m5_file"].resolve(strict=True)
                short_orig = _win32_short_path(long_orig)
                short_snap = _win32_short_path(b["snapshot_file"].resolve(strict=True))
                short_supp = _win32_short_path(b["supplement_file"].resolve(strict=True))
                short_list = _win32_short_path(b["listeners_file"].resolve(strict=True))
                short_manifest = _win32_short_path(
                    (resolved_long_root / "joint-example" / "case-ownership-manifest.json").resolve(strict=True)
                )

                # All 4 root/file combinations (short+short, long+short, short+long, long+long) MUST PASS
                for r_label, r_arg in (("short_root", short_root), ("long_root", resolved_long_root)):
                    for f_label, f_arg in (("short_orig", short_orig), ("long_orig", long_orig)):
                        with self.subTest(win32_combo=f"{r_label}__{f_label}"):
                            ok_p, _, rel_posix, reason_p = validate_controlled_file_path(
                                r_arg, f_arg, label="M5_ORIGINAL_PATH"
                            )
                            self.assertTrue(ok_p, f"{r_label}/{f_label} failed: {reason_p}")
                            self.assertEqual(rel_posix, "prod-20261216T143826Z/original-m5-record.json")
                            ev_res = validate_cutover_evidence(
                                snapshot=b["snapshot"],
                                evidence_root=r_arg,
                                evidence_digests=b["digests"],
                                supplement_record=b["supplement"],
                                original_m5_path=f_arg,
                                listener_observations=b["listeners_obs"],
                            )
                            self.assertTrue(ev_res["overall_cutover_certified"], ev_res["physical_evidence_errors"])

                # CLI merge-joint with non-existent output leaf under 8.3 short root MUST PASS
                short_out_uncreated = short_root / "joint-example" / "short-merged-output.json"
                p_merge = subprocess.run(
                    [
                        sys.executable,
                        validator_script,
                        "merge-joint",
                        "--evidence-root",
                        str(short_root),
                        "--source",
                        "supplemental-hub040-v0.23.3/hub-decoupling-8.json",
                        "--source",
                        "supplemental-aikb036-t02-t04/aikb-decoupling-2.json",
                        "--output",
                        str(short_out_uncreated),
                        "--historical-evidence-status",
                        "NOT_FOUND",
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                self.assertEqual(p_merge.returncode, 0, p_merge.stdout + p_merge.stderr)

                # CLI full certification with mixed 8.3 short/long paths MUST PASS
                p_cli = subprocess.run(
                    [
                        sys.executable,
                        validator_script,
                        str(short_snap),
                        "--evidence-root",
                        str(resolved_long_root),
                        "--supplement",
                        str(short_supp),
                        "--original-m5",
                        str(short_orig),
                        "--listeners-json",
                        str(short_list),
                        "--case-ownership-manifest",
                        str(short_manifest),
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                self.assertEqual(p_cli.returncode, 0, p_cli.stdout + p_cli.stderr)
                self.assertTrue(json.loads(p_cli.stdout)["overall_cutover_certified"])

                # Sibling-prefix & outside-root via 8.3 short paths MUST FAIL
                for neg_label, neg_path in (
                    ("short_sibling", _win32_short_path(sibling_orig)),
                    ("long_sibling", sibling_orig),
                    ("short_outside", _win32_short_path(outside_orig)),
                ):
                    with self.subTest(win32_negative=neg_label):
                        ok_n, _, _, reason_n = validate_controlled_file_path(
                            short_root, neg_path, label="M5_ORIGINAL_PATH"
                        )
                        self.assertFalse(ok_n)
                        self.assertIn("OUTSIDE_EVIDENCE_ROOT", reason_n)

                # NTFS junction accessed via 8.3 short path MUST STILL FAIL with REPARSE_POINT_FORBIDDEN
                junc_dir = resolved_long_root / "long_junction_escape_dir"
                mk = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(junc_dir), str(outside_long)],
                    capture_output=True,
                    text=True,
                )
                if mk.returncode == 0 and junc_dir.exists():
                    try:
                        short_junc_target = _win32_short_path(junc_dir) / "original-m5-record.json"
                        ok_j, _, _, j_reason = validate_controlled_file_path(
                            short_root, short_junc_target, label="SHORT_JUNCTION_TEST"
                        )
                        self.assertFalse(ok_j)
                        self.assertIn("REPARSE_POINT", j_reason)
                    finally:
                        subprocess.run(["cmd", "/c", "rmdir", str(junc_dir)], capture_output=True)

        # Part 2: Volume-independent & cross-platform RUNNER~1 <-> runneradmin simulation + full boundary matrix
        with tempfile.TemporaryDirectory() as tmp2:
            real_user_dir = Path(tmp2).resolve() / "runneradmin" / "AppData" / "Local" / "Temp" / "case01"
            real_root = real_user_dir / "controlled-root"
            b2 = self._build_multi_subdir_joint_bundle(real_root, use_cli_merge=True)

            sibling_root2 = real_user_dir / "controlled-root-extra"
            sibling_root2.mkdir(parents=True, exist_ok=True)
            sib_file2 = sibling_root2 / "original-m5-record.json"
            sib_file2.write_bytes(b2["orig_m5_file"].read_bytes())

            outside_dir2 = real_user_dir / "outside"
            outside_dir2.mkdir(parents=True, exist_ok=True)
            out_file2 = outside_dir2 / "original-m5-record.json"
            out_file2.write_bytes(b2["orig_m5_file"].read_bytes())

            real_prefix = str(Path(tmp2).resolve() / "runneradmin")
            short_prefix = str(Path(tmp2).resolve() / "RUNNER~1")

            orig_expand = cutover_mod._expand_short_path_no_follow

            def _sim_runner_short_expand(path_str: str) -> str:
                if path_str.startswith(short_prefix):
                    mapped = real_prefix + path_str[len(short_prefix) :]
                    return orig_expand(mapped)
                return orig_expand(path_str)

            alias_orig = Path(short_prefix + str(b2["orig_m5_file"].resolve())[len(real_prefix) :])
            alias_sib = Path(short_prefix + str(sib_file2.resolve())[len(real_prefix) :])
            alias_out_trav = Path(
                short_prefix
                + str(
                    real_root.resolve()
                    / "prod-20261216T143826Z"
                    / ".."
                    / ".."
                    / "outside"
                    / "original-m5-record.json"
                )[len(real_prefix) :]
            )
            alias_intra_trav = Path(
                short_prefix
                + str(
                    real_root.resolve()
                    / "prod-20261216T143826Z"
                    / ".."
                    / "prod-20261216T143826Z"
                    / "original-m5-record.json"
                )[len(real_prefix) :]
            )

            with mock.patch.object(cutover_mod, "_expand_short_path_no_follow", side_effect=_sim_runner_short_expand):
                # Simulated RUNNER~1 candidate against resolved runneradmin evidence_root MUST PASS
                ok_sim, _, rel_sim, rsn_sim = validate_controlled_file_path(
                    real_root.resolve(), alias_orig, label="M5_ORIGINAL_PATH"
                )
                self.assertTrue(ok_sim, rsn_sim)
                self.assertEqual(rel_sim, "prod-20261216T143826Z/original-m5-record.json")

                ev_sim = validate_cutover_evidence(
                    snapshot=b2["snapshot"],
                    evidence_root=real_root.resolve(),
                    evidence_digests=b2["digests"],
                    supplement_record=b2["supplement"],
                    original_m5_path=alias_orig,
                    listener_observations=b2["listeners_obs"],
                )
                self.assertTrue(ev_sim["overall_cutover_certified"], ev_sim["physical_evidence_errors"])

                # Sibling prefix under RUNNER~1 MUST FAIL
                ok_sib, _, _, rsn_sib = validate_controlled_file_path(
                    real_root.resolve(), alias_sib, label="M5_ORIGINAL_PATH"
                )
                self.assertFalse(ok_sib)
                self.assertIn("OUTSIDE_EVIDENCE_ROOT", rsn_sib)

                # Outside .. traversal under RUNNER~1 MUST FAIL with OUTSIDE_EVIDENCE_ROOT
                ok_ot, _, _, rsn_ot = validate_controlled_file_path(
                    real_root.resolve(), alias_out_trav, label="M5_ORIGINAL_PATH"
                )
                self.assertFalse(ok_ot)
                self.assertIn("OUTSIDE_EVIDENCE_ROOT", rsn_ot)

                # Intra-root raw .. traversal MUST FAIL with TRAVERSAL_FORBIDDEN
                ok_it, _, _, rsn_it = validate_controlled_file_path(
                    real_root.resolve(), alias_intra_trav, label="M5_ORIGINAL_PATH"
                )
                self.assertFalse(ok_it)
                self.assertIn("TRAVERSAL_FORBIDDEN", rsn_it)

            # Unmocked boundary checks on validate_controlled_target_path
            ok_eq, _, _, rsn_eq = validate_controlled_target_path(real_root, real_root, label="TARGET_TEST")
            self.assertFalse(ok_eq)
            self.assertIn("EQUALS_EVIDENCE_ROOT", rsn_eq)

            ok_nul, _, _, rsn_nul = validate_controlled_target_path(
                real_root, Path("joint-example/bad\x00.json"), label="TARGET_TEST"
            )
            self.assertFalse(ok_nul)
            self.assertIn("NUL_BYTE_FORBIDDEN", rsn_nul)

            ok_art, _, _, rsn_art = validate_controlled_target_path(
                real_root, real_root / ".artifacts" / "ephemeral.json", label="TARGET_TEST", must_exist=False
            )
            self.assertFalse(ok_art)
            self.assertIn("EPHEMERAL_ARTIFACTS_FORBIDDEN", rsn_art)

            ok_miss, _, _, rsn_miss = validate_controlled_target_path(
                real_root, real_root / "joint-example" / "does-not-exist.json", label="TARGET_TEST", must_exist=True
            )
            self.assertFalse(ok_miss)
            self.assertIn("NOT_FOUND", rsn_miss)

            ok_uncreated, _, rel_uncreated, rsn_uncreated = validate_controlled_target_path(
                real_root,
                real_root / "joint-example" / "new-subdir" / "future-output.json",
                label="TARGET_TEST",
                must_exist=False,
            )
            self.assertTrue(ok_uncreated, rsn_uncreated)
            self.assertEqual(rel_uncreated, "joint-example/new-subdir/future-output.json")

            # Dangling symlink leaf with must_exist=False MUST FAIL when symlink creation is permitted
            dangling_link = real_root / "joint-example" / "dangling-out.json"
            symlink_created = False
            try:
                os.symlink(out_file2.parent / "nonexistent-escape.json", dangling_link)
                symlink_created = True
            except OSError:
                symlink_created = False
            if symlink_created:
                ok_dng, _, _, rsn_dng = validate_controlled_target_path(
                    real_root, dangling_link, label="MERGE_OUTPUT", must_exist=False
                )
                self.assertFalse(ok_dng)
                self.assertIn("SYMLINK_FORBIDDEN", rsn_dng)

    def test_d2_new_05_07_10_self_approver_cli_malformed_json_manifest_fail_closed_and_retired_cpa_local(self) -> None:
        """D2-NEW-05, D2-NEW-07, D2-NEW-10 & transient GitHub API retry regression coverage."""
        import socket
        import subprocess
        import sys
        from unittest import mock
        from tools.standards_sync.core import resolve_runtime_standards_identity
        from tools import release_evidence as rel_ev
        from tools.validate_shared_infra_cutover import validate_cutover_evidence

        # 1. D2-NEW-05a: Self-approver / AI-reviewer tokens in owner-approvals.json MUST FAIL
        with tempfile.TemporaryDirectory() as tmp:
            ev_root = Path(tmp) / "ev"
            ev_root.mkdir()
            snapshot, digests, supplement, orig_m5 = self._write_synthetic_cutover_fixture(
                ev_root, include_supplement=True
            )
            appr_file = ev_root / "evidence" / "std-030" / "m5" / "owner-approvals.json"
            forged_doc = json.loads(appr_file.read_text(encoding="utf-8"))
            forged_doc["approver"] = "CODING_AGENT"
            forged_doc["approval_source"] = "ANTIGRAVITY_SELF"
            appr_file.write_text(json.dumps(forged_doc, indent=2), encoding="utf-8")
            new_sha = hashlib.sha256(appr_file.read_bytes()).hexdigest()
            digests["evidence/std-030/m5/owner-approvals.json"] = new_sha
            assert supplement is not None
            supplement["owner_approval_traceability"]["original_approval_sha256"] = new_sha
            supplement["evidence_sha256"]["evidence/std-030/m5/owner-approvals.json"] = new_sha

            rep = validate_cutover_evidence(
                snapshot=snapshot,
                evidence_root=ev_root,
                evidence_digests=digests,
                supplement_record=supplement,
                original_m5_path=orig_m5,
            )
            self.assertFalse(rep["overall_cutover_certified"])
            self.assertIn("APPROVAL_EVIDENCE_FORGED_SELF_OR_AI_APPROVER", json.dumps(rep))

            # 1b. D2-NEW-05b: CLI main() rejects non-dict JSON [] for --sha256-manifest / --case-ownership-manifest
            snap_file = ev_root / "snap.json"
            snap_file.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
            bad_list_file = ev_root / "bad-list.json"
            bad_list_file.write_text("[]", encoding="utf-8")
            res_cli = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "validate_shared_infra_cutover.py"),
                    str(snap_file),
                    "--evidence-root",
                    str(ev_root),
                    "--sha256-manifest",
                    str(bad_list_file),
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertNotEqual(res_cli.returncode, 0)
            cli_rep = json.loads(res_cli.stdout)
            self.assertFalse(cli_rep["overall_cutover_certified"])
            self.assertIn("sha256-manifest", json.dumps(cli_rep))

            # 1c. D2-NEW-05c: CLI main() rejects .artifacts path on --case-ownership-manifest when --evidence-root is active
            art_dir = ev_root / ".artifacts"
            art_dir.mkdir()
            art_cm = art_dir / "ownership.json"
            art_cm.write_text("{}", encoding="utf-8")
            res_art_cm = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "validate_shared_infra_cutover.py"),
                    str(snap_file),
                    "--evidence-root",
                    str(ev_root),
                    "--case-ownership-manifest",
                    str(art_cm),
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertNotEqual(res_art_cm.returncode, 0)

        # 2. D2-NEW-07: Corrupt trusted_artifact_manifest MUST fail closed to MISMATCH (never fall through or degrade)
        with tempfile.TemporaryDirectory() as tmp2:
            troot = Path(tmp2)
            proj = troot / "proj"
            proj.mkdir()
            lock_data = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
            (proj / "standards.lock.json").write_text(json.dumps(lock_data, indent=2), encoding="utf-8")
            std_ro = troot / "std-ro"
            std_ro.mkdir()
            (std_ro / "VERSION").write_text(f"{lock_data['version']}\n", encoding="utf-8")

            for bad_path in ("../escape.txt", "C:/Windows/win.ini", "/etc/passwd"):
                corrupt_manifest = {
                    "commit_sha": lock_data["peeled_commit"],
                    "files_sha256": {bad_path: "a" * 64},
                }
                valid_build_id = {
                    "standards_commit": lock_data["peeled_commit"],
                    "integrity_verified": True,
                }
                with mock.patch("tools.standards_sync.core.subprocess.run", side_effect=FileNotFoundError("no git")):
                    res_id = resolve_runtime_standards_identity(
                        project_root=proj,
                        standards_root=std_ro,
                        trusted_artifact_manifest=corrupt_manifest,
                        trusted_build_identity=valid_build_id,
                    )
                self.assertEqual(res_id["standards_verification_status"], "MISMATCH", bad_path)
                self.assertFalse(res_id["release_gate_satisfied"], bad_path)

        # 3. D2-NEW-10: check-shared-inference.py RETIRED cpa-local & custom private HTTPS Cloud CPA
        csi = self._load_check_shared_inference()
        ok_default_custom, _ = csi.validate_cloud_cpa_endpoint("https://cpa-alt.in.private/v1")
        self.assertFalse(ok_default_custom)
        ok_opt_custom, rsn_opt = csi.validate_cloud_cpa_endpoint(
            "https://cpa-alt.in.private/v1", allow_custom_private_https=True
        )
        self.assertTrue(ok_opt_custom)
        self.assertEqual(rsn_opt, "CUSTOM_PRIVATE_DIRECT_HTTPS")
        for bad_custom in (
            "http://cpa-alt.in.private/v1",
            "https://127.0.0.1:8443/v1",
            "https://cpa-alt.in.private:18317/v1",
        ):
            ok_bad, _ = csi.validate_cloud_cpa_endpoint(bad_custom, allow_custom_private_https=True)
            self.assertFalse(ok_bad, bad_custom)

        # Closed port with desired_state=RETIRED -> RETIRED_SKIPPED (not FAIL)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s_ephem:
            s_ephem.bind(("127.0.0.1", 0))
            unused_port = s_ephem.getsockname()[1]
        retired_res = csi.probe_endpoint(
            "127.0.0.1",
            {
                "id": "cpa-local",
                "port": unused_port,
                "path": "/v1/models",
                "ping_path": "/",
                "auth_required": True,
                "desired_state": "RETIRED",
            },
        )
        self.assertEqual(retired_res["status"], "RETIRED_SKIPPED")

        # 4. Transient GitHub API HTTP 503 retry in tools/release_evidence.py
        calls = []

        def _fake_gh_run(cmd, **kwargs):
            calls.append(cmd)
            if len(calls) == 1:
                return subprocess.CompletedProcess(cmd, 1, "", "gh: HTTP 503 Service Unavailable")
            return subprocess.CompletedProcess(cmd, 0, '{"number": 9, "state": "closed", "merged": true}', "")

        with mock.patch("tools.release_evidence.subprocess.run", side_effect=_fake_gh_run), mock.patch("time.sleep"):
            ok_pr, pr_payload, err_pr = rel_ev._query_pr_via_gh("xiefeifeihu/AI-Engineering-Standards", 9)
        self.assertTrue(ok_pr, err_pr)
        self.assertEqual(len(calls), 2)
        self.assertEqual(pr_payload["number"], 9)


if __name__ == "__main__":
    unittest.main()
