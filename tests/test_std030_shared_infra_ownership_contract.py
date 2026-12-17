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
        from tools.release_evidence import detect_local_annotated_tag, verify_candidate_pr_section

        current_ver = (ROOT / "VERSION").read_text(encoding="utf-8-sig").strip().lstrip("v")
        current_tag = f"v{current_ver}"
        current_tag_exists = detect_local_annotated_tag(ROOT, current_tag) is not None
        has_release_evidence = (ROOT / "docs" / "release-evidence" / f"v{current_ver}.json").is_file()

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
        expected_ci_status = "PASS" if has_release_evidence else "NOT_VERIFIABLE"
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
        if has_release_evidence:
            self.assertIn(f"(`release_tag`)**：`{current_tag}`", md_h)
            self.assertIn("**PR 状态**：`NO_PR`", md_h)
        else:
            self.assertIn("(`candidate_pr_status`)**：`NO_PR`", md_h)
            if current_tag_exists:
                self.assertIn(f"(`LATEST_RELEASED_TAG`)**：`{current_tag}`", md_h)
                self.assertNotIn(f"尚未创建正式 `{current_tag}` Tag", md_h)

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
        self.assertIn(lock["version"], ("3.2.0", "3.2.1", "3.2.2"))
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
            "cases": [
                {
                    "case_id": f"T{i:02d}",
                    "test_id": f"std030-decoupling-case-t{i:02d}",
                    "executed_at": "2026-12-17T03:00:00Z",
                    "result": "PASS",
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

        if shared_bundle:
            bundle_data = {
                "bundle_id": "std030-m5-smoke-bundle-001",
                "records": {
                    "cpa": {
                        "component": "cpa",
                        "test_id": "smoke-cpa-001",
                        "executed_at": "2026-12-17T03:01:00Z",
                        "result": "PASS",
                    },
                    "ollama": {
                        "component": "ollama",
                        "test_id": "smoke-ollama-001",
                        "executed_at": "2026-12-17T03:02:00Z",
                        "result": "PASS",
                    },
                    "vault": {
                        "component": "vault",
                        "test_id": "smoke-vault-001",
                        "executed_at": "2026-12-17T03:03:00Z",
                        "result": "PASS",
                    },
                },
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
            for comp, ts in (
                ("cpa", "2026-12-17T03:01:00Z"),
                ("ollama", "2026-12-17T03:02:00Z"),
                ("vault", "2026-12-17T03:03:00Z"),
            ):
                p = base / f"smoke-{comp}.json"
                p.write_text(
                    json.dumps(
                        {
                            "component": comp,
                            "test_id": f"smoke-{comp}-001",
                            "executed_at": ts,
                            "result": "PASS",
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                digests[f"evidence/std-030/m5/smoke-{comp}.json"] = _sha(p)

        supplement = None
        orig_m5_path = None
        if include_supplement:
            # Original M5 historical snapshot without component_smoke_evidence (immutable, passes root schema)
            orig_m5 = _make_effective_payload()
            del orig_m5["transition_criteria"]["component_smoke_evidence"]
            orig_m5["transition_criteria"]["decoupling_tests"]["evidence_ref"] = ".artifacts/acceptance/Std-030/legacy.json"
            orig_m5_path = base / "original-m5-record.json"
            orig_m5_path.write_text(json.dumps(orig_m5, indent=2), encoding="utf-8")
            canonical_snap = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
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
                    "original_approval_ref": "evidence/std-030/m5/original-m5-record.json#owner_approvals",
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

            # With full controlled evidence + matching SHA-256 + valid bridge listener: all PASS
            full_ok = validate_cutover_evidence(
                snapshot=snapshot,
                evidence_root=evidence_root,
                evidence_digests=digests,
                listener_observations=[
                    {
                        "port": 18318,
                        "process_name": "python.exe",
                        "cmdline": "python D:\\Projects\\AI-Engineering-Hub\\scripts\\docker-inference-gateway.py --listen 18318",
                        "forwarding_target": "127.0.0.1:18117",
                        "is_ssh_tunnel": False,
                    }
                ],
            )
            self.assertEqual(full_ok["root_schema_status"], "PASS")
            self.assertEqual(full_ok["strict_gate_status"], "PASS")
            self.assertEqual(full_ok["physical_evidence_status"], "PASS")
            self.assertEqual(full_ok["listener_classification_status"], "PASS")
            self.assertTrue(full_ok["overall_cutover_certified"])

            # Single controlled bundle with distinct per-component `#cpa/#ollama/#vault` locators is ALLOWED
            evidence_root_bundle = Path(tmp) / "controlled_bundle"
            snap_b, digests_b, _, _ = self._write_synthetic_cutover_fixture(evidence_root_bundle, shared_bundle=True)
            bundle_ok = validate_cutover_evidence(
                snapshot=snap_b,
                evidence_root=evidence_root_bundle,
                evidence_digests=digests_b,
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

            # Positive: original M5 remains untouched/immutable, supplement links original SHA-256 + verification snapshot
            res_ok = validate_cutover_evidence(
                snapshot=snap,
                evidence_root=evidence_root,
                evidence_digests=digests,
                supplement_record=supplement,
                original_m5_path=orig_m5_path,
            )
            self.assertEqual(res_ok["root_schema_status"], "PASS")
            self.assertEqual(res_ok["strict_gate_status"], "PASS")
            self.assertEqual(res_ok["physical_evidence_status"], "PASS")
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


if __name__ == "__main__":
    unittest.main()
