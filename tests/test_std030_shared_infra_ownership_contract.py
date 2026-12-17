"""Std-030: Shared AI Infrastructure Ownership & Transition Contract Tests (STD-002 v2.0.0 / v3.2.0)."""

from __future__ import annotations

import copy
import json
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
            "evidence_ref": ".artifacts/acceptance/Std-030/decoupling-t01-t10.json",
        },
        "legacy_aikb_ops_writers_stopped": True,
        "vault_standalone_handover_verified": True,
        "no_hub_plaintext_credential_mount_verified": True,
        "cloud_cpa_direct_https_verified": True,
        "component_smoke_evidence": {
            "cpa": {"status": "PASS", "evidence_ref": ".artifacts/acceptance/Std-030/smoke-cpa.log"},
            "ollama": {"status": "PASS", "evidence_ref": ".artifacts/acceptance/Std-030/smoke-ollama.log"},
            "vault": {"status": "PASS", "evidence_ref": ".artifacts/acceptance/Std-030/smoke-vault.log"},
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
        from tools.release_evidence import verify_candidate_pr_section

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
        # No fabricated CI_PASS when v3.2.0 release evidence is missing
        self.assertEqual(payload_b["recent_ci_facts"]["verification_status"], "NOT_VERIFIABLE")
        # Already-released annotated tag v3.2.0 must NOT be described as not yet created
        self.assertIn("v3.2.0", md_b)
        self.assertNotIn("尚未创建正式 `v3.2.0` Tag", md_b)
        self.assertNotIn("尚未合入 main 并由官方工作流签发 `v3.2.0` Tag", md_b)

        # Negative: misdescribing already-tagged v3.2.0 as not created must be rejected
        tampered = md_b.replace(
            "正式 Annotated Tag `v3.2.0` 已存在",
            "尚未创建正式 `v3.2.0` Tag",
        )
        sec_errs, _, _ = verify_candidate_pr_section(
            content=tampered,
            version_str="3.2.0",
            repository="xiefeifeihu/AI-Engineering-Standards",
            project_root=ROOT,
            verify_live_pr=False,
        )
        self.assertTrue(
            any("CANDIDATE_PR_TAG_ALREADY_EXISTS_MISDESCRIBED" in e for e in sec_errs),
            f"Expected tag-misdescribed error, got: {sec_errs}",
        )

        # Handoff also stays NO_PR, NOT_VERIFIABLE CI, and recognizes v3.2.0 tag
        ok_h, errs_h, payload_h, md_h = build_handoff_payload(
            project_root=ROOT,
            task_id="Std-030-SHARED-AI-INFRASTRUCTURE-OWNERSHIP-CONTRACT",
            allow_offline=True,
        )
        self.assertTrue(ok_h, errs_h)
        assert payload_h is not None and md_h is not None
        self.assertEqual(payload_h["version"], "v3.2.0")
        self.assertEqual(payload_h["ci_run"]["verification_status"], "NOT_VERIFIABLE")
        self.assertIn("(`candidate_pr_status`)**：`NO_PR`", md_h)
        self.assertIn("(`LATEST_RELEASED_TAG`)**：`v3.2.0`", md_h)
        self.assertNotIn("尚未创建正式 `v3.2.0` Tag", md_h)

    def test_thin_reference_and_active_templates_forbid_legacy_shared_ops_restoration(self) -> None:
        for rel in (
            "AGENTS.md",
            "CLAUDE.md",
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
        self.assertEqual(lock["version"], "3.2.0")
        self.assertEqual(lock["tag"], "v3.2.0")
        self.assertEqual(lock["tag_object_sha"], "dc4d2e088a539a057113d6f11de50cbb867c265c")
        self.assertEqual(lock["peeled_commit"], "837a2f00756905aceb902afb47dc36e248578bc3")


if __name__ == "__main__":
    unittest.main()
