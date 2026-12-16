"""Std-030: Shared AI Infrastructure Ownership & Transition Contract Tests (STD-002 v2.0.0 / v3.2.0 Candidate)."""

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
    }
    return payload


class SharedInfraOwnershipContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        jsonschema.validators.validator_for(cls.schema).check_schema(cls.schema)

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

        # Official lock remains strictly anchored to v3.1.0 immutable annotated tag until v3.2.0 formal release
        lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
        self.assertEqual(lock["version"], "3.1.0")
        self.assertEqual(lock["tag"], "v3.1.0")
        self.assertEqual(lock["tag_object_sha"], "fae1ecb5a2d992acaedae2eccd3b175966d5966c")
        self.assertEqual(lock["peeled_commit"], "a7fbbb90507519ac089ca9a805113e583d149249")


if __name__ == "__main__":
    unittest.main()
