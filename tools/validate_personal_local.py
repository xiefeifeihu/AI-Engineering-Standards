"""Check a PERSONAL_LOCAL service receipt (v3.2.x local & v3.3.0 Cloud Anchor / Playwright E2E).

Never executes shell commands, contacts remote hosts, or grants human/Owner approval.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

COMMIT_RE = re.compile(r"^[a-f0-9]{40}$")
IMMUTABLE_DIGEST_RE = re.compile(
    r"^(sha256:(?!0{64}$)[a-f0-9]{64}|[A-Za-z0-9._/-]+@sha256:(?!0{64}$)[a-f0-9]{64})$"
)
LOCAL_DEPLOYMENT_TARGETS = (
    "LOCAL_WSL",
    "LINUX_CONTAINER",
    "BARE_METAL_PROCESS",
)
REMOTE_DEPLOYMENT_TARGETS = (
    "CLOUD_CONTROL_ANCHOR",
    "CONTROLLED_REMOTE_DEPLOYMENT",
)
ALLOWED_DEPLOYMENT_TARGETS = (
    "LOCAL_WSL",
    "CLOUD_CONTROL_ANCHOR",
    "LINUX_CONTAINER",
    "CONTROLLED_REMOTE_DEPLOYMENT",
    "BARE_METAL_PROCESS",
)
CLOUD_ANCHOR_ALLOWED_TARGETS = (
    "CLOUD_CONTROL_ANCHOR",
    "CONTROLLED_REMOTE_DEPLOYMENT",
    "LOCAL_WSL",
)
FLOATING_TAG_NAMES = (
    "latest",
    "prev",
    "main",
    "master",
    "dev",
    "develop",
    "edge",
    "nightly",
    "canary",
    "staging",
    "candidate",
    "next",
    "head",
    "rolling",
    "current",
)
FLOATING_TAG_ONLY_RE = re.compile(
    r"^([^@\s]*:(" + "|".join(FLOATING_TAG_NAMES) + r")|(" + "|".join(FLOATING_TAG_NAMES) + r"))$",
    re.IGNORECASE,
)
FLOATING_ROLLBACK_ALIAS_RE = re.compile(
    r"^:?(latest|main|master|dev|develop|edge|nightly|canary|staging|candidate|next|head|rolling|current)$",
    re.IGNORECASE,
)
VERSION_AT_REF_RE = re.compile(
    r"^(?P<prefix>[^@\s]+)@(?P<ref>sha256:(?!0{64}$)[a-f0-9]{64}|(?!0+$)[a-f0-9]{7,40})$"
)
INSECURE_REMOTE_CMD_RE = re.compile(
    r"(StrictHostKeyChecking\s*=\s*no|StrictHostKeyChecking\s+no|"
    r"UserKnownHostsFile\s*=\s*/dev/null|UserKnownHostsFile\s+/dev/null|"
    r"--insecure\b|verify\s*=\s*False|(?<!\d):2375\b)",
    re.IGNORECASE,
)
SECRET_LEAK_RE = re.compile(
    r"(sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
    r"Bearer\s+[A-Za-z0-9._\-]{16,})",
)
LOOPBACK_HOST_RE = re.compile(
    r"^(127\.0\.0\.1|localhost|::1|\[::1\])$",
    re.IGNORECASE,
)
REMOTE_SSH_OR_CLOUD_CMD_RE = re.compile(r"\b(ssh|scp|rsync)\b.*@", re.IGNORECASE)
REMOTE_SERVICE_EXEC_CMD_RE = re.compile(
    r"(\bssh\b[^\n]*@[^\n]*\b(docker|podman|kubectl|helm|systemctl|supervisorctl|compose\b|up\s+-d|restart\b|reload\b|cutover\b|deploy\b|uvicorn\b|gunicorn\b|pm2\b)"
    r"|DOCKER_HOST\s*=\s*(ssh://|tcp://(?!127\.0\.0\.1|localhost|\[::1\]))"
    r"|\bdocker\s+--context\s+(?!default\b|desktop-linux\b)[A-Za-z0-9._-]+)",
    re.IGNORECASE,
)
AUXILIARY_GIT_PUSH_CMD_RE = re.compile(r"\bgit\b[^\n]*\bpush\b", re.IGNORECASE)
AUXILIARY_BACKUP_SYNC_CMD_RE = re.compile(
    r"\b(rsync|scp|sftp|borg|restic|rclone)\b",
    re.IGNORECASE,
)

REMOTE_DEPLOY_STEP_ROLES = frozenset(
    (
        "REMOTE_SERVICE_DEPLOY",
        "CLOUD_ANCHOR_DEPLOY",
        "REMOTE_CANDIDATE_VERIFY",
        "REMOTE_CUTOVER",
        "CONTROLLED_CUTOVER",
        "REMOTE_LIVE_ACCEPTANCE",
        "REMOTE_HEALTH_CHECK",
    )
)
AUXILIARY_BACKUP_OR_GIT_STEP_ROLES = frozenset(
    (
        "GIT_MERGE",
        "GIT_REMOTE_BACKUP_PUSH",
        "AUXILIARY_BACKUP_SYNC",
        "OFFSITE_BACKUP_PUSH",
        "LOCAL_ROLLBACK_PREP",
    )
)
LOCAL_STEP_ROLES = frozenset(
    (
        "LOCAL_VERIFY",
        "UNIT_TEST",
        "CONTRACT_TEST",
        "INTEGRATION_TEST",
        "SECRET_SCAN",
        "LOCAL_BROWSER_SMOKE",
        "LOCAL_SERVICE_DEPLOY",
        "LOCAL_WSL_DEPLOY",
        "LOCAL_HEALTH_CHECK",
        "LOCAL_LIVE_IDENTITY_CHECK",
        "LOCAL_CORE_SMOKE",
    )
)
ALL_KNOWN_STEP_ROLES = REMOTE_DEPLOY_STEP_ROLES | AUXILIARY_BACKUP_OR_GIT_STEP_ROLES | LOCAL_STEP_ROLES

CLOUD_ANCHOR_8_STEPS = (
    "local_code_and_security_verify",
    "candidate_build",
    "remote_candidate_identity_verify",
    "candidate_startup_and_health_check",
    "private_entry_precheck",
    "controlled_cutover",
    "live_production_entry_acceptance",
    "final_confirmation_or_auto_rollback",
)

TERMINAL_RELEASE_STATES = (
    "RELEASE_SUCCEEDED",
    "RELEASE_FAILED_ROLLED_BACK",
    "RELEASE_FAILED_ROLLBACK_FAILED",
    "RUNTIME_IDENTITY_UNVERIFIABLE",
    "ACCEPTANCE_INCOMPLETE",
)

REQUIRED_LOOPBACK_SURFACES = frozenset(
    ("nav", "links", "downloads", "assets", "apis", "websockets", "redirects")
)

REQUIRED_DISCOVERY_COUNTEREXAMPLES = (
    "first_visit",
    "empty_state",
    "slow_response",
    "unauthorized",
    "refresh",
    "back",
    "duplicate_submit",
    "error_recovery",
    "cross_device_access",
    "worker_offline",
    "service_recovery",
    "network_change",
)

CORE_WEB_UI_COUNTEREXAMPLES = frozenset(
    ("first_visit", "empty_state", "refresh", "back", "duplicate_submit", "error_recovery")
)

NON_TRUE_OFFLINE_CONDITIONS = frozenset(
    ("AUTH_FAILURE", "CORS_BLOCKED", "STALE_DATA", "PROBE_ERROR", "BROWSER_UNREACHABLE")
)

CANDIDATE_DEV_PORTS = frozenset((3000, 4173, 5000, 5173, 8000, 8080))
CANDIDATE_HOST_TOKEN_RE = re.compile(
    r"(^|[.-])(next|candidate|precheck|staging|shadow|canary|preview)([.-]|$)",
    re.IGNORECASE,
)
CANDIDATE_PATH_TOKEN_RE = re.compile(
    r"/(candidate|precheck|staging|shadow)(/|$)",
    re.IGNORECASE,
)
URL_EXTRACT_RE = re.compile(r"https?://[^\s|]+", re.IGNORECASE)
LIVE_COMMIT_KV_RE = re.compile(r"\bLIVE_COMMIT=([A-Za-z0-9_-]+)")
DIGEST_KV_RE = re.compile(r"\bDIGEST=([^\s|]+)")

FORBIDDEN_SELF_APPROVERS = frozenset(
    (
        "CODING_AGENT",
        "CODING_AGENT_SELF_DECLARED",
        "AGENT",
        "CLAUDE_CODE",
        "CLAUDE-CODE",
        "CODEX",
        "ANTIGRAVITY",
        "VIBECODING",
        "VIBE_CODING",
        "VIBE-CODING",
        "CURSOR",
        "SELF",
    )
)

FORBIDDEN_AI_REVIEWER_AS_OWNER_APPROVERS = frozenset(
    (
        "CHATGPT",
        "INDEPENDENT_AI_REVIEWER",
        "AI_REVIEWER",
        "LLM_REVIEWER",
        "AI_APPROVED",
        "OPENAI_REVIEWER",
        "GEMINI_REVIEWER",
        "CLAUDE_REVIEWER",
    )
)

FORBIDDEN_SECRET_KEYS = frozenset(
    ("api_key", "token", "password", "secret", "private_key", "cookie", "set_cookie")
)


def require(condition: Any, field: str) -> None:
    if not condition:
        raise ValueError(field)


def commit(value: Any) -> bool:
    return (
        isinstance(value, str)
        and COMMIT_RE.fullmatch(value) is not None
        and value != "0" * 40
    )


def is_immutable_digest(value: Any) -> bool:
    return isinstance(value, str) and IMMUTABLE_DIGEST_RE.fullmatch(value.strip()) is not None


def is_non_empty_str(value: Any, min_len: int = 1) -> bool:
    return isinstance(value, str) and len(value.strip()) >= min_len


def _check_desensitized_and_safe_command(text: Any, field: str, *, forbid_insecure_remote: bool = True) -> None:
    require(is_non_empty_str(text), field)
    require(SECRET_LEAK_RE.search(text) is None, f"secret_leak_in_{field}")
    if forbid_insecure_remote:
        require(INSECURE_REMOTE_CMD_RE.search(text) is None, f"insecure_remote_flag_in_{field}")


def _check_no_secret_keys_recursive(node: Any, path: str = "record") -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            key_norm = str(k).strip().lower()
            require(key_norm not in FORBIDDEN_SECRET_KEYS, f"forbidden_secret_key:{path}.{k}")
            if isinstance(v, str):
                require(SECRET_LEAK_RE.search(v) is None, f"secret_leak:{path}.{k}")
            else:
                _check_no_secret_keys_recursive(v, f"{path}.{k}")
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            if isinstance(item, str):
                require(SECRET_LEAK_RE.search(item) is None, f"secret_leak:{path}[{idx}]")
            else:
                _check_no_secret_keys_recursive(item, f"{path}[{idx}]")


def _extract_sha256_hex(digest_value: str) -> str:
    require(is_immutable_digest(digest_value), "immutable_digest")
    return digest_value.strip().split("sha256:", 1)[1].lower()


def _validate_non_floating_version_ref(
    value: Any,
    field: str,
    *,
    expected_commit: str | None = None,
) -> str:
    require(is_non_empty_str(value, 3), field)
    cleaned = value.strip()
    require(FLOATING_TAG_ONLY_RE.fullmatch(cleaned) is None, f"floating_tag_forbidden:{field}")
    if "@" in cleaned:
        m = VERSION_AT_REF_RE.fullmatch(cleaned)
        require(m is not None, f"invalid_version_ref:{field}")
        assert m is not None
        prefix = m.group("prefix")
        ref = m.group("ref")
        require(FLOATING_TAG_ONLY_RE.fullmatch(prefix) is None, f"floating_tag_forbidden:{field}")
        if expected_commit and not ref.startswith("sha256:") and commit(expected_commit):
            require(expected_commit.startswith(ref), f"version_commit_conflict:{field}")
    return cleaned


def _extract_url_host_and_port(raw_url: str) -> tuple[str, int | None]:
    parsed = urlparse(raw_url.strip())
    host = (parsed.hostname or "").lower()
    try:
        port = parsed.port
    except ValueError:
        port = None
    return host, port


def _is_loopback_or_local_internal_host(host: str) -> bool:
    norm = host.strip().lower().strip("[]")
    if not norm:
        return False
    if norm in ("localhost", "host.docker.internal") or norm.endswith((".localhost", ".localdomain")):
        return True
    try:
        ip_obj = ipaddress.ip_address(norm)
        return ip_obj.is_loopback or ip_obj.is_unspecified
    except ValueError:
        return False


def _is_loopback_url(raw_url: str) -> bool:
    if not isinstance(raw_url, str) or not raw_url.strip():
        return False
    raw = raw_url.strip()
    if "://" not in raw and raw.startswith(("/", "#")):
        return False
    candidate = raw if "://" in raw else f"http://{raw}"
    host, _ = _extract_url_host_and_port(candidate)
    if _is_loopback_or_local_internal_host(host):
        return True
    return bool(re.search(r"(^|//)(127\.\d+\.\d+\.\d+|0\.0\.0\.0|localhost|\[::1\]|::1)(:|/|$)", raw, re.IGNORECASE))


def _is_candidate_or_precheck_url(raw_url: str, *, deployment_target: str) -> bool:
    require(isinstance(raw_url, str) and raw_url.strip(), "live_entry_url")
    parsed = urlparse(raw_url.strip())
    require(parsed.scheme.lower() in ("http", "https"), "live_entry_url_scheme")
    host, port = _extract_url_host_and_port(raw_url)
    require(bool(host), "live_entry_url")
    if port in CANDIDATE_DEV_PORTS:
        return True
    if CANDIDATE_HOST_TOKEN_RE.search(host):
        return True
    if CANDIDATE_PATH_TOKEN_RE.search(parsed.path or ""):
        return True
    if deployment_target in REMOTE_DEPLOYMENT_TARGETS and _is_loopback_or_local_internal_host(host):
        return True
    return False


def _step_indicates_remote_service_deployment(run: dict[str, Any]) -> bool:
    """Prioritize structured step role/target_scope; preserve v3.2.x auxiliary SSH backup/git push; block spoofing."""
    step_name = str(run.get("name") or run.get("step") or "").strip().lower()
    raw_role = run.get("role") if run.get("role") is not None else run.get("step_role")
    raw_scope = run.get("target_scope") if run.get("target_scope") is not None else run.get("deployment_target")
    cmd = str(run.get("command") or "").strip()

    role_norm: str | None = None
    if raw_role is not None:
        require(is_non_empty_str(raw_role), "run.role")
        role_norm = str(raw_role).strip().upper()
        require(role_norm in ALL_KNOWN_STEP_ROLES, f"unknown_step_role:{role_norm}")

    scope_norm: str | None = None
    if raw_scope is not None:
        require(is_non_empty_str(raw_scope), "run.target_scope")
        scope_norm = str(raw_scope).strip().upper()
        require(
            scope_norm
            in set(ALLOWED_DEPLOYMENT_TARGETS) | {"AUXILIARY_BACKUP_TARGET", "GIT_REMOTE_ORIGIN", "LOCAL_LOOPBACK"},
            f"unknown_step_target_scope:{scope_norm}",
        )

    if step_name in ("deploy", "health", "live", "core"):
        require(
            role_norm not in AUXILIARY_BACKUP_OR_GIT_STEP_ROLES,
            f"step_role_spoofing:{step_name}:{role_norm}",
        )
        require(
            scope_norm not in ("AUXILIARY_BACKUP_TARGET", "GIT_REMOTE_ORIGIN"),
            f"step_scope_spoofing:{step_name}:{scope_norm}",
        )

    if role_norm in REMOTE_DEPLOY_STEP_ROLES or scope_norm in (
        "CLOUD_CONTROL_ANCHOR",
        "CONTROLLED_REMOTE_DEPLOYMENT",
    ):
        return True

    if cmd and REMOTE_SERVICE_EXEC_CMD_RE.search(cmd):
        return True

    if role_norm in AUXILIARY_BACKUP_OR_GIT_STEP_ROLES:
        return False
    if role_norm in LOCAL_STEP_ROLES:
        if step_name in ("deploy", "health", "live", "core") and cmd and REMOTE_SSH_OR_CLOUD_CMD_RE.search(cmd):
            return True
        return False

    if not cmd:
        return False
    if step_name == "push" and AUXILIARY_GIT_PUSH_CMD_RE.search(cmd):
        return False
    if step_name in ("rollback_ready", "backup") and AUXILIARY_BACKUP_SYNC_CMD_RE.search(cmd):
        return False
    if REMOTE_SSH_OR_CLOUD_CMD_RE.search(cmd):
        return True
    return False


def _detect_effective_deployment_target(project: dict[str, Any], record: dict[str, Any]) -> str:
    proj_target = project.get("deployment_target")
    rec_target = record.get("deployment_target")
    if proj_target is not None:
        require(proj_target in ALLOWED_DEPLOYMENT_TARGETS, "project.deployment_target")
    if rec_target is not None:
        require(rec_target in ALLOWED_DEPLOYMENT_TARGETS, "deployment_target")
    if proj_target is not None and rec_target is not None:
        require(proj_target == rec_target, "deployment_target_conflict")

    declared_outer = rec_target if rec_target is not None else proj_target

    nested_cloud_target: str | None = None
    cloud = record.get("cloud_anchor_release")
    if cloud is not None:
        require(isinstance(cloud, dict), "cloud_anchor_release")
        rel_id = cloud.get("release_identity")
        mutex = cloud.get("release_mutex")
        require(isinstance(rel_id, dict), "release_identity")
        require(isinstance(mutex, dict), "release_mutex")
        id_target = rel_id.get("deployment_target")
        mx_target = mutex.get("deployment_target")
        require(id_target in CLOUD_ANCHOR_ALLOWED_TARGETS, "release_identity.deployment_target")
        require(mx_target in CLOUD_ANCHOR_ALLOWED_TARGETS, "release_mutex.deployment_target")
        require(id_target == mx_target, "release_mutex.deployment_target")
        nested_cloud_target = id_target
        if declared_outer is not None:
            require(declared_outer == nested_cloud_target, "deployment_target_conflict")

    remote_step_detected = any(
        _step_indicates_remote_service_deployment(run)
        for run in (record.get("runs") or [])
        if isinstance(run, dict)
    )

    pw = record.get("playwright_user_journey_acceptance")
    remote_pw_topology = (
        isinstance(pw, dict)
        and pw.get("applicability") == "APPLICABLE"
        and pw.get("access_topology") == "REMOTE_PRIVATE_OR_CLOUD"
    )

    effective = declared_outer or nested_cloud_target
    if effective is not None:
        if effective in LOCAL_DEPLOYMENT_TARGETS:
            require(not remote_step_detected, "local_wsl_cannot_bypass_remote_deployment_gates")
            require(
                nested_cloud_target not in REMOTE_DEPLOYMENT_TARGETS,
                "deployment_target_conflict",
            )
            require(not remote_pw_topology, "local_deployment_target_conflicts_with_remote_playwright_topology")
        return effective

    if cloud is not None or remote_step_detected or remote_pw_topology:
        return "CLOUD_CONTROL_ANCHOR"
    return "LOCAL_WSL"


def validate_tiered_auto_release(project: dict[str, Any], record: dict[str, Any]) -> None:
    """Enforce STD-032 §1.3.1 TIER_1 vs TIER_2 fail-closed pre-authorization rules."""
    header = record.get("task_header")
    if header is not None:
        require(isinstance(header, dict), "task_header")
    header_dict = header or {}

    declared_tier = record.get("change_tier") or header_dict.get("CHANGE_TIER")
    if declared_tier is not None:
        require(declared_tier in ("TIER_1_APP_PATCH", "TIER_2_INFRA_OR_COST"), "change_tier")

    cloud = record.get("cloud_anchor_release")
    migration = (cloud.get("data_migration_guard") if isinstance(cloud, dict) else None) or {}
    has_irreversible_migration = (
        migration.get("has_schema_or_data_migration") is True and migration.get("reversible") is False
    )
    has_tier2_trigger = any(
        (
            declared_tier == "TIER_2_INFRA_OR_COST",
            has_irreversible_migration,
            record.get("host_systemd_modified") is True,
            record.get("host_network_modified") is True,
            record.get("cross_repo_modified") is True,
            (record.get("real_paid_model_calls") or 0) > 0,
            record.get("official_public_tag_issued") is True,
        )
    )
    effective_tier = "TIER_2_INFRA_OR_COST" if has_tier2_trigger else (declared_tier or "TIER_1_APP_PATCH")

    raw_auto = record.get("auto_release_on_verify_pass")
    if raw_auto is None and "AUTO_RELEASE_ON_VERIFY_PASS" in header_dict:
        hdr_val = header_dict["AUTO_RELEASE_ON_VERIFY_PASS"]
        if isinstance(hdr_val, bool):
            raw_auto = hdr_val
        elif isinstance(hdr_val, str) and hdr_val.lower() in ("true", "false"):
            raw_auto = hdr_val.lower() == "true"
        else:
            raise ValueError("auto_release_on_verify_pass")
    if raw_auto is not None:
        require(type(raw_auto) is bool, "auto_release_on_verify_pass")

    auto_released = record.get("auto_released")
    if auto_released is not None:
        require(type(auto_released) is bool, "auto_released")

    if effective_tier == "TIER_2_INFRA_OR_COST":
        # Fail-closed: TIER_2 MUST NEVER use AUTO_RELEASE_ON_VERIFY_PASS=true or unattended auto-release.
        require(raw_auto is not True, "tier2_forbids_auto_release_on_verify_pass")
        if auto_released is True:
            raise ValueError("unauthorized_tier2_auto_release")
        if "owner_step2_approval" in record or record.get("deployment_executed", True) is True:
            step2 = record.get("owner_step2_approval")
            require(isinstance(step2, dict), "tier2_owner_step2_approval_required")
            _validate_structured_owner_or_d2_approval(step2, "owner_step2_approval")

    if auto_released is True:
        # Missing AUTO_RELEASE_ON_VERIFY_PASS defaults to False -> unattended deploy is blocked!
        require(raw_auto is True, "auto_release_requires_explicit_true")


def _validate_structured_owner_or_d2_approval(approval: Any, field_name: str) -> None:
    require(isinstance(approval, dict), field_name)
    approver = str(approval.get("approver") or approval.get("reviewer") or "").strip()
    reviewer_type = str(approval.get("reviewer_type") or "").strip()
    provenance = str(approval.get("provenance") or approval.get("evidence_origin") or "").strip()
    status = str(approval.get("status") or approval.get("approval_status") or "").strip()

    require(bool(approver), f"{field_name}.approver")
    require(approver.upper() not in FORBIDDEN_SELF_APPROVERS, f"{field_name}_forged_self_approval")
    if reviewer_type:
        require(reviewer_type.upper() not in FORBIDDEN_SELF_APPROVERS, f"{field_name}_forged_reviewer_type")
    require(
        provenance.upper() not in ("SIMULATED_FIXTURE", "TEST_FIXTURE", "MOCK", "SYNTHETIC_FIXTURE", "AGENT_GENERATED"),
        f"{field_name}_simulated_provenance_forbidden",
    )
    evidence_ref = str(approval.get("approval_reference") or approval.get("evidence_ref") or "").strip()
    require(len(evidence_ref) >= 5, f"{field_name}.evidence_ref")
    require(not evidence_ref.replace("\\", "/").startswith(".artifacts/"), f"{field_name}_ephemeral_artifact_forbidden")
    is_owner_field = field_name in ("owner_approval", "owner_step2_approval")
    if is_owner_field:
        require(
            approver.upper() not in FORBIDDEN_AI_REVIEWER_AS_OWNER_APPROVERS,
            f"{field_name}_ai_reviewer_cannot_substitute_owner",
        )
        if reviewer_type:
            require(
                reviewer_type.upper() not in FORBIDDEN_AI_REVIEWER_AS_OWNER_APPROVERS,
                f"{field_name}_ai_reviewer_type_cannot_substitute_owner",
            )
        require(status == "OWNER_APPROVED", f"{field_name}.status_requires_owner_approved")
    else:
        require(status in ("APPROVED", "OWNER_APPROVED", "AI_APPROVED", "READY_FOR_OWNER_MERGE"), f"{field_name}.status")


def validate_approval_and_evidence_boundaries(
    project: dict[str, Any],
    record: dict[str, Any],
    *,
    require_live_release_pass: bool = True,
    target_commit: str | None = None,
    expected_artifact_digest: str | None = None,
) -> None:
    """Enforce D2/Owner independence, container UNVERIFIABLE_NO_GIT boundary, and formal vs simulated separation."""
    require(record.get("human_accepted") is None, "human acceptance is separate")
    require(record.get("owner_approved") is None, "bare_boolean_owner_approved_forbidden")
    require(record.get("d2_approved") is None, "bare_boolean_d2_approved_forbidden")

    for approval_key in ("d2_approval", "owner_approval", "approval_record"):
        if approval_key in record and record[approval_key] is not None:
            _validate_structured_owner_or_d2_approval(record[approval_key], approval_key)

    evidence_origin = record.get("evidence_origin")
    if evidence_origin is not None:
        require(
            evidence_origin in ("LIVE_PRODUCTION", "CANDIDATE_ISOLATED", "SIMULATED_FIXTURE"),
            "evidence_origin",
        )
        if require_live_release_pass:
            require(evidence_origin == "LIVE_PRODUCTION", "simulated_or_candidate_evidence_forbidden_for_live_pass")
    require(record.get("is_simulated_evidence") is not True or not require_live_release_pass, "simulated_evidence_forbidden")

    env_tier = record.get("environment_tier")
    if env_tier is not None:
        require(
            env_tier in ("LIVE_PRODUCTION", "CANDIDATE", "PRECHECK", "STAGING", "SHADOW", "SIMULATED"),
            "environment_tier",
        )
        if require_live_release_pass:
            require(env_tier == "LIVE_PRODUCTION", "candidate_environment_tier_cannot_certify_live_pass")

    entry_kind = record.get("entry_kind")
    if entry_kind is not None:
        require(
            entry_kind in ("LIVE_PRODUCTION_ENTRY", "CANDIDATE_PRECHECK_ENTRY", "ISOLATED_TEST_ENTRY", "NON_RUNTIME_ARTIFACT"),
            "entry_kind",
        )
        if require_live_release_pass:
            require(entry_kind == "LIVE_PRODUCTION_ENTRY", "candidate_or_isolated_entry_cannot_certify_live_pass")

    runtime_id = record.get("runtime_identity")
    if isinstance(runtime_id, dict):
        if target_commit is not None:
            if runtime_id.get("source_commit") is not None:
                require(runtime_id["source_commit"] == target_commit, "runtime_identity.source_commit_conflict")
            if runtime_id.get("build_commit") is not None:
                require(runtime_id["build_commit"] == target_commit, "runtime_identity.build_commit_conflict")
        ver_status = runtime_id.get("standards_verification_status")
        if ver_status == "UNVERIFIABLE_NO_GIT":
            require(runtime_id.get("standards_actual_commit") == "UNVERIFIED", "unverifiable_no_git_actual_commit")
            require(runtime_id.get("drift_verification_status") in (None, "UNKNOWN"), "unverifiable_no_git_drift_status")
            require(runtime_id.get("worktree_relation") in (None, "UNKNOWN"), "unverifiable_no_git_worktree_relation")
            if target_commit is not None and runtime_id.get("live_commit") is not None:
                require(
                    runtime_id["live_commit"] in ("UNVERIFIED", target_commit),
                    "runtime_identity.live_commit_conflict",
                )
            if require_live_release_pass:
                trusted_digest = runtime_id.get("trusted_artifact_digest")
                require(
                    is_immutable_digest(trusted_digest),
                    "runtime_identity_unverifiable_no_git_missing_trusted_digest",
                )
                if expected_artifact_digest is not None:
                    require(
                        trusted_digest == expected_artifact_digest,
                        "runtime_identity_trusted_digest_conflict",
                    )
        elif require_live_release_pass and target_commit is not None and runtime_id.get("live_commit") is not None:
            require(runtime_id["live_commit"] == target_commit, "runtime_identity.live_commit_conflict")


def validate_playwright_user_journey(
    journey: dict[str, Any],
    *,
    ui_changed: bool | None = None,
    has_web_ui: bool | None = None,
    has_quota_or_dispatch: bool | None = None,
    deployment_target: str = "LOCAL_WSL",
    require_live_production: bool = True,
    expected_live_commit: str | None = None,
    expected_artifact_digest: str | None = None,
    expected_live_entry_url: str | None = None,
) -> None:
    """Validate STD-015 §6 discovery-driven real user journey Playwright acceptance block."""
    require(isinstance(journey, dict), "playwright_user_journey_acceptance")
    _check_no_secret_keys_recursive(journey, "playwright_user_journey_acceptance")

    applicability = journey.get("applicability")
    require(applicability in ("APPLICABLE", "NOT_APPLICABLE"), "playwright_applicability")

    if applicability == "NOT_APPLICABLE":
        require(ui_changed is not True, "playwright_cannot_be_not_applicable_when_ui_changed")
        require(has_web_ui is not True, "playwright_cannot_be_not_applicable_when_project_has_web_ui")
        require(is_non_empty_str(journey.get("not_applicable_reason"), 5), "playwright_not_applicable_reason")
        return

    access_topology = journey.get("access_topology")
    require(access_topology in ("LOCAL_LOOPBACK", "REMOTE_PRIVATE_OR_CLOUD"), "access_topology")
    if deployment_target in REMOTE_DEPLOYMENT_TARGETS:
        require(access_topology == "REMOTE_PRIVATE_OR_CLOUD", "cloud_anchor_requires_remote_access_topology")

    exec_env = journey.get("execution_environment")
    require(exec_env in ("LIVE_PRODUCTION", "CANDIDATE_ISOLATED", "SIMULATED_FIXTURE"), "execution_environment")
    if require_live_production:
        require(exec_env == "LIVE_PRODUCTION", "playwright_live_production_required")
        if journey.get("environment_tier") is not None:
            require(journey["environment_tier"] == "LIVE_PRODUCTION", "playwright_candidate_environment_tier_forbidden")

    # 1. Real user entry navigation (no UI bypass)
    require(journey.get("ui_navigation_enforced") is True, "ui_navigation_enforced")
    require(
        journey.get("api_usage_boundary") in ("NONE", "SETUP_AND_INDEPENDENT_POST_VERIFY_ONLY"),
        "api_usage_boundary",
    )

    # 2. Zero false-offline status cards
    cards = journey.get("status_cards")
    require(isinstance(cards, list), "status_cards")
    for card in cards:
        require(isinstance(card, dict), "status_card")
        require(is_non_empty_str(card.get("card_id")), "status_card.card_id")
        require(
            card.get("rendered_state") in ("ONLINE", "OFFLINE", "UNKNOWN", "STALE", "UNAUTHORIZED"),
            "status_card.rendered_state",
        )
        require(is_non_empty_str(card.get("observer"), 2), "status_card.observer")
        require(is_non_empty_str(card.get("observed_at"), 10), "status_card.observed_at")
        require(is_non_empty_str(card.get("source"), 2), "status_card.source")
        cond = card.get("underlying_condition")
        require(
            cond in (
                "HEALTHY_FRESH",
                "CONFIRMED_DOWN",
                "AUTH_FAILURE",
                "CORS_BLOCKED",
                "STALE_DATA",
                "PROBE_ERROR",
                "BROWSER_UNREACHABLE",
            ),
            "status_card.underlying_condition",
        )
        require(type(card.get("is_stale")) is bool, "status_card.is_stale")
        rendered = card["rendered_state"]
        if cond in NON_TRUE_OFFLINE_CONDITIONS:
            require(rendered != "OFFLINE", "false_offline_status_card")
        if card["is_stale"] is True or cond == "STALE_DATA":
            require(rendered != "ONLINE", "stale_online_status_card")

    # 3. Zero cross-machine loopback dead links
    loopback = journey.get("loopback_link_audit")
    require(isinstance(loopback, dict), "loopback_link_audit")
    lb_app = loopback.get("applicability")
    require(lb_app in ("APPLICABLE", "NOT_APPLICABLE"), "loopback_link_audit.applicability")
    if access_topology == "REMOTE_PRIVATE_OR_CLOUD":
        require(lb_app == "APPLICABLE", "remote_topology_requires_loopback_link_audit")
    if lb_app == "NOT_APPLICABLE":
        require(is_non_empty_str(loopback.get("not_applicable_reason"), 5), "loopback_not_applicable_reason")
    else:
        surfaces = loopback.get("checked_surfaces")
        require(isinstance(surfaces, list) and set(surfaces) == REQUIRED_LOOPBACK_SURFACES, "checked_surfaces")
        dead_links = loopback.get("dead_loopback_links")
        require(isinstance(dead_links, list) and len(dead_links) == 0, "dead_loopback_links")
        inspected = loopback.get("inspected_urls")
        require(isinstance(inspected, list), "inspected_urls")
        for item in inspected:
            require(isinstance(item, dict), "inspected_url")
            surface = item.get("surface")
            url = item.get("url")
            semantics = item.get("deployment_semantics")
            require(surface in REQUIRED_LOOPBACK_SURFACES, "inspected_url.surface")
            require(is_non_empty_str(url), "inspected_url.url")
            require(
                semantics in (
                    "REMOTE_SERVER_ENDPOINT",
                    "LEGITIMATE_LOCAL_SERVICE",
                    "LOOPBACK_MTLS",
                    "BROWSER_LOCAL_AGENT",
                    "CONTROLLED_LOCAL_INTEGRATION",
                ),
                "inspected_url.deployment_semantics",
            )
            if _is_loopback_url(url):
                require(semantics != "REMOTE_SERVER_ENDPOINT", "remote_loopback_dead_link")
                if access_topology == "REMOTE_PRIVATE_OR_CLOUD":
                    require(
                        semantics in ("LOOPBACK_MTLS", "BROWSER_LOCAL_AGENT", "CONTROLLED_LOCAL_INTEGRATION"),
                        "remote_page_forbids_local_only_service_url",
                    )
                    if semantics == "LOOPBACK_MTLS":
                        require(
                            surface not in ("nav", "links", "downloads", "assets", "redirects"),
                            "server_loopback_mtls_leaked_to_browser_link",
                        )
            elif require_live_production and semantics == "REMOTE_SERVER_ENDPOINT" and "://" in url:
                require(
                    not _is_candidate_or_precheck_url(url, deployment_target=deployment_target),
                    "candidate_url_in_playwright_inspected_urls",
                )

    # 4. Zero unclosed dangling quota
    quota = journey.get("quota_lifecycle_audit")
    require(isinstance(quota, dict), "quota_lifecycle_audit")
    q_app = quota.get("applicability")
    require(q_app in ("APPLICABLE", "NOT_APPLICABLE"), "quota_lifecycle_audit.applicability")
    if has_quota_or_dispatch is True:
        require(q_app == "APPLICABLE", "quota_audit_required_for_quota_consumer")
    if q_app == "NOT_APPLICABLE":
        require(is_non_empty_str(quota.get("not_applicable_reason"), 5), "quota_not_applicable_reason")
    else:
        for flag in (
            "normal_settlement_verified",
            "fail_or_cancel_release_verified",
            "timeout_reclamation_verified",
            "duplicate_callback_idempotent",
            "worker_offline_lease_recovered",
            "ui_matches_authoritative_ledger",
        ):
            require(quota.get(flag) is True, f"quota.{flag}")
        require(
            type(quota.get("orphaned_pending_reservations")) is int
            and quota["orphaned_pending_reservations"] == 0,
            "quota.orphaned_pending_reservations",
        )
        require(quota.get("manual_ledger_wipe_or_db_edit_used") is False, "quota.manual_ledger_wipe_forbidden")

    # 5. Risk-driven discovery counterexamples (all 12 categories accounted for)
    counterexamples = journey.get("discovery_counterexamples")
    require(isinstance(counterexamples, list), "discovery_counterexamples")
    seen_categories: set[str] = set()
    for entry in counterexamples:
        require(isinstance(entry, dict), "discovery_counterexample")
        cat = entry.get("category")
        st = entry.get("status")
        just = entry.get("justification_or_evidence")
        require(cat in REQUIRED_DISCOVERY_COUNTEREXAMPLES and cat not in seen_categories, "counterexample.category")
        seen_categories.add(cat)
        require(st in ("PASS", "NOT_APPLICABLE"), f"counterexample.{cat}.status")
        require(is_non_empty_str(just, 5), f"counterexample.{cat}.justification_or_evidence")
        if st == "NOT_APPLICABLE":
            require(cat not in CORE_WEB_UI_COUNTEREXAMPLES, f"counterexample.{cat}_mandatory_for_web_ui")
            if access_topology == "REMOTE_PRIVATE_OR_CLOUD":
                require(cat != "cross_device_access", "counterexample.cross_device_access_mandatory_for_remote")
    require(seen_categories == set(REQUIRED_DISCOVERY_COUNTEREXAMPLES), "discovery_counterexamples_incomplete")

    # 6. Production safety & mock vs live inference distinction
    safety = journey.get("production_safety")
    require(isinstance(safety, dict), "production_safety")
    require(safety.get("isolated_recoverable_test_data") is True, "production_safety.isolated_recoverable_test_data")
    require(safety.get("formal_knowledge_approved") is False, "production_safety.formal_knowledge_approved")
    require(safety.get("real_user_records_mutated") is False, "production_safety.real_user_records_mutated")
    require(
        type(safety.get("unauthorized_paid_model_calls")) is int and safety["unauthorized_paid_model_calls"] == 0,
        "production_safety.unauthorized_paid_model_calls",
    )
    require(
        safety.get("inference_mode") in ("MOCK_DECLARED", "LIVE_AUTHORIZED", "READ_ONLY_NO_INFERENCE"),
        "production_safety.inference_mode",
    )
    if safety["inference_mode"] == "MOCK_DECLARED":
        require(journey.get("live_inference_claimed") is not True, "mock_inference_cannot_claim_live_inference")

    # 7. Minimal 8-field desensitized scenario evidence
    scenarios = journey.get("scenarios")
    require(isinstance(scenarios, list) and len(scenarios) >= 1, "scenarios")
    for sc in scenarios:
        require(isinstance(sc, dict), "scenario")
        for req_str in (
            "scenario_id",
            "user_goal",
            "entry_and_runtime_identity",
            "actual_result",
            "failure_or_trace_ref",
            "cleanup_result",
        ):
            require(is_non_empty_str(sc.get(req_str), 2), f"scenario.{req_str}")
        for req_list in ("core_actions", "assertions"):
            items = sc.get(req_list)
            require(isinstance(items, list) and len(items) >= 1, f"scenario.{req_list}")
            for step_txt in items:
                require(is_non_empty_str(step_txt, 2), f"scenario.{req_list}.item")
        for action_txt in sc["core_actions"]:
            lowered = action_txt.lower()
            require(
                not any(
                    bypass in lowered
                    for bypass in ("direct db write", "sql insert", "sql update", "window.__", "inject localstorage")
                ),
                "scenario.core_actions_ui_bypass_forbidden",
            )
        if require_live_production:
            act_upper = sc["actual_result"].strip().upper()
            require(
                act_upper == "PASS" or act_upper.startswith(("PASS:", "PASS ", "PASSED")),
                "scenario.actual_result_not_pass",
            )
            entry_id = sc["entry_and_runtime_identity"]
            m_lc = LIVE_COMMIT_KV_RE.search(entry_id)
            if m_lc and expected_live_commit:
                require(m_lc.group(1) == expected_live_commit, "playwright_scenario_live_commit_conflict")
            m_dg = DIGEST_KV_RE.search(entry_id)
            if m_dg and expected_artifact_digest:
                require(m_dg.group(1) == expected_artifact_digest, "playwright_scenario_digest_conflict")
            for u in URL_EXTRACT_RE.findall(entry_id):
                require(
                    not _is_candidate_or_precheck_url(u, deployment_target=deployment_target),
                    "candidate_url_in_playwright_scenario_entry",
                )
                if expected_live_entry_url and deployment_target in REMOTE_DEPLOYMENT_TARGETS:
                    require(
                        _extract_url_host_and_port(u) == _extract_url_host_and_port(expected_live_entry_url),
                        "playwright_scenario_entry_origin_mismatch",
                    )


def validate_cloud_anchor_release(
    cloud: dict[str, Any],
    *,
    target_commit: str,
    previous_commit: str,
    expected_terminal_state: str = "RELEASE_SUCCEEDED",
    expected_deployment_target: str | None = None,
) -> str:
    """Validate STD-032 §1.3.3 Cloud Anchor 8-step release, mutex, rollback, migration & online acceptance."""
    require(isinstance(cloud, dict), "cloud_anchor_release")
    _check_no_secret_keys_recursive(cloud, "cloud_anchor_release")
    require(expected_terminal_state in TERMINAL_RELEASE_STATES, "terminal_release_state")
    require(commit(target_commit) and commit(previous_commit), "commit")
    require(target_commit != previous_commit, "previous_commit_equals_target_commit")

    # 1. 8-step minimal release chain
    steps = cloud.get("release_steps")
    require(isinstance(steps, list) and len(steps) == len(CLOUD_ANCHOR_8_STEPS), "release_steps")
    step_map: dict[str, dict[str, Any]] = {}
    upstream_failed = False
    for expected_name, step in zip(CLOUD_ANCHOR_8_STEPS, steps):
        require(isinstance(step, dict) and step.get("step") == expected_name, f"release_step:{expected_name}")
        require(type(step.get("executed")) is bool, f"release_step:{expected_name}.executed")
        require(
            step.get("status") in ("PASS", "FAIL", "BLOCK", "SKIPPED_ON_UPSTREAM_FAILURE"),
            f"release_step:{expected_name}.status",
        )
        _check_desensitized_and_safe_command(step.get("command"), f"release_step:{expected_name}.command")
        require(is_non_empty_str(step.get("log_ref")), f"release_step:{expected_name}.log_ref")
        if step["executed"]:
            require(type(step.get("exit_code")) is int, f"release_step:{expected_name}.exit_code")
            if step["status"] == "PASS":
                require(step["exit_code"] == 0, f"release_step:{expected_name}.exit_code")
            else:
                require(step["exit_code"] != 0, f"release_step:{expected_name}.nonzero_exit_required")
        else:
            require(step.get("status") in ("BLOCK", "SKIPPED_ON_UPSTREAM_FAILURE"), f"release_step:{expected_name}.unexecuted_status")
        if upstream_failed and expected_name == "controlled_cutover":
            # Precheck failure must NEVER cut over live traffic!
            require(step["executed"] is False and step["status"] != "PASS", "illegal_cutover_after_precheck_failure")
        if expected_name in (
            "local_code_and_security_verify",
            "candidate_build",
            "remote_candidate_identity_verify",
            "candidate_startup_and_health_check",
            "private_entry_precheck",
        ) and step["status"] != "PASS":
            upstream_failed = True
        step_map[expected_name] = step

    # 2. Immutable release identity
    rel_id = cloud.get("release_identity")
    require(isinstance(rel_id, dict), "release_identity")
    require(rel_id.get("source_commit") == target_commit, "release_identity.source_commit")
    require(rel_id.get("tested_commit") == target_commit, "release_identity.tested_commit")
    art_digest = rel_id.get("artifact_digest")
    require(is_immutable_digest(art_digest), "release_identity.artifact_digest")
    art_kind = rel_id.get("artifact_kind")
    if art_kind is not None:
        require(
            art_kind in ("LOCAL_DOCKER_IMAGE_ID", "OCI_MANIFEST_DIGEST", "REGISTRY_REPODIGEST", "FILE_SHA256"),
            "release_identity.artifact_kind",
        )
        if art_kind == "REGISTRY_REPODIGEST":
            require("@sha256:" in art_digest, "release_identity.artifact_kind_requires_repodigest")
        elif art_kind in ("LOCAL_DOCKER_IMAGE_ID", "FILE_SHA256"):
            require(art_digest.strip().startswith("sha256:"), "release_identity.artifact_kind_requires_bare_sha256")
    require(
        rel_id.get("deployment_target") in CLOUD_ANCHOR_ALLOWED_TARGETS,
        "release_identity.deployment_target",
    )
    if expected_deployment_target is not None:
        require(
            rel_id["deployment_target"] == expected_deployment_target,
            "release_identity.deployment_target_mismatch",
        )
    prev_ver = _validate_non_floating_version_ref(
        rel_id.get("previous_running_version"),
        "release_identity.previous_running_version",
        expected_commit=previous_commit,
    )
    cand_ver = _validate_non_floating_version_ref(
        rel_id.get("candidate_running_version"),
        "release_identity.candidate_running_version",
        expected_commit=target_commit,
    )
    _validate_non_floating_version_ref(
        rel_id.get("final_running_version"),
        "release_identity.final_running_version",
        expected_commit=(target_commit if expected_terminal_state == "RELEASE_SUCCEEDED" else None),
    )
    require(prev_ver != cand_ver, "previous_and_candidate_version_conflict")

    # 3. Single-writer release mutex
    mutex = cloud.get("release_mutex")
    require(isinstance(mutex, dict), "release_mutex")
    require(mutex.get("deployment_target") == rel_id["deployment_target"], "release_mutex.deployment_target")
    require(is_non_empty_str(mutex.get("lock_holder"), 3), "release_mutex.lock_holder")
    require(mutex.get("single_active_writer") is True, "release_mutex.single_active_writer")
    require(
        type(mutex.get("lock_timeout_seconds")) is int and mutex["lock_timeout_seconds"] > 0,
        "release_mutex.lock_timeout_seconds",
    )
    require(mutex.get("crash_recovery_supported") is True, "release_mutex.crash_recovery_supported")
    require(mutex.get("idempotent_retry") is True, "release_mutex.idempotent_retry")
    require(mutex.get("preserve_verified_rollback_point") is True, "release_mutex.preserve_verified_rollback_point")
    require(mutex.get("concurrent_overwrite_detected") is False, "release_mutex.concurrent_overwrite_detected")

    # 4. Controlled private network remote connection (D2-F04 / D2-NEW-02: strict 4 constants on all remote targets)
    conn = cloud.get("remote_connection")
    require(isinstance(conn, dict), "remote_connection")
    if rel_id["deployment_target"] in REMOTE_DEPLOYMENT_TARGETS:
        require(conn.get("network_plane") == "CONTROLLED_PRIVATE_NETWORK", "remote_connection.network_plane")
        require(conn.get("public_exposure_required") is False, "remote_connection.public_exposure_required")
    else:
        require(
            conn.get("network_plane") in ("CONTROLLED_PRIVATE_NETWORK", "LOCAL_LOOPBACK_OR_WSL"),
            "remote_connection.network_plane",
        )
        require(type(conn.get("public_exposure_required")) is bool, "remote_connection.public_exposure_required")
    require(conn.get("host_identity_verified") is True, "remote_connection.host_identity_verified")
    require(conn.get("strict_host_key_checking_disabled") is False, "remote_connection.strict_host_key_checking_disabled")
    require(conn.get("least_privilege") is True, "remote_connection.least_privilege")
    require(conn.get("logs_desensitized") is True, "remote_connection.logs_desensitized")
    require(
        type(conn.get("connect_timeout_seconds")) is int and conn["connect_timeout_seconds"] > 0,
        "remote_connection.connect_timeout_seconds",
    )
    require(
        type(conn.get("command_timeout_seconds")) is int and conn["command_timeout_seconds"] > 0,
        "remote_connection.command_timeout_seconds",
    )
    require(conn.get("fail_exit_enforced") is True, "remote_connection.fail_exit_enforced")

    # 5. Cutover strategy & honest downtime declaration
    cutover = cloud.get("cutover_strategy")
    require(isinstance(cutover, dict), "cutover_strategy")
    strategy = cutover.get("strategy")
    require(strategy in ("ROLLING_OR_BLUE_GREEN", "SINGLE_INSTANCE_ATOMIC_CUTOVER"), "cutover_strategy.strategy")
    require(type(cutover.get("multi_instance_capable")) is bool, "cutover_strategy.multi_instance_capable")
    require(type(cutover.get("candidate_precheck_passed")) is bool, "cutover_strategy.candidate_precheck_passed")
    require(type(cutover.get("cutover_executed")) is bool, "cutover_strategy.cutover_executed")
    require(type(cutover.get("zero_downtime_claimed")) is bool, "cutover_strategy.zero_downtime_claimed")
    require(type(cutover.get("brief_downtime_declared")) is bool, "cutover_strategy.brief_downtime_declared")
    if strategy == "ROLLING_OR_BLUE_GREEN":
        require(cutover["multi_instance_capable"] is True, "rolling_requires_multi_instance_capable")
    expected_dt = cutover.get("expected_downtime_seconds", 0)
    require(isinstance(expected_dt, (int, float)) and not isinstance(expected_dt, bool) and expected_dt >= 0, "expected_downtime_seconds")
    if not cutover["multi_instance_capable"] or cutover["brief_downtime_declared"] or expected_dt > 0:
        require(cutover["zero_downtime_claimed"] is False, "false_zero_downtime_claim_forbidden")
    if cutover["brief_downtime_declared"] or (strategy == "SINGLE_INSTANCE_ATOMIC_CUTOVER" and not cutover["multi_instance_capable"]):
        require(is_non_empty_str(cutover.get("service_impact_declaration"), 3), "service_impact_declaration")
    if not cutover["candidate_precheck_passed"] or upstream_failed:
        require(cutover["cutover_executed"] is False, "illegal_cutover_on_precheck_failure")
    if step_map["private_entry_precheck"]["status"] != "PASS":
        require(cutover["candidate_precheck_passed"] is False, "candidate_precheck_passed_conflicts_with_step")
    if not step_map["controlled_cutover"]["executed"]:
        require(cutover["cutover_executed"] is False, "cutover_executed_conflicts_with_unexecuted_step")

    # 6. Verified rollback point (D2-F04: block rollback commit/image collisions & floating aliases)
    rb = cloud.get("rollback_point")
    require(isinstance(rb, dict), "rollback_point")
    require(rb.get("previous_commit") == previous_commit, "rollback_point.previous_commit")
    require(rb.get("previous_commit") != target_commit, "rollback_commit_conflicts_with_target")
    require(is_immutable_digest(rb.get("previous_image_digest")), "rollback_point.previous_image_digest")
    require(rb["previous_image_digest"].strip() != art_digest.strip(), "rollback_image_equals_candidate_artifact")
    require(
        _extract_sha256_hex(rb["previous_image_digest"]) != _extract_sha256_hex(art_digest),
        "rollback_image_digest_conflicts_with_candidate",
    )
    if rb.get("convenience_alias") is not None:
        require(is_non_empty_str(rb["convenience_alias"], 2), "rollback_point.convenience_alias")
        require(
            FLOATING_ROLLBACK_ALIAS_RE.fullmatch(rb["convenience_alias"].strip()) is None,
            "rollback_point.convenience_alias_floating_forbidden",
        )
    require(is_non_empty_str(rb.get("previous_config_revision")), "rollback_point.previous_config_revision")
    data_compat = rb.get("data_compatibility_conclusion")
    require(
        data_compat in (
            "BACKWARD_COMPATIBLE",
            "REVERSIBLE_WITH_BACKUP",
            "IRREVERSIBLE_REQUIRES_APPROVAL",
            "INCOMPATIBLE",
        ),
        "rollback_point.data_compatibility_conclusion",
    )
    require(type(rb.get("rollback_point_verified")) is bool, "rollback_point.rollback_point_verified")
    require(type(rb.get("auto_rollback_claimed")) is bool, "rollback_point.auto_rollback_claimed")
    if rb["auto_rollback_claimed"]:
        require(rb["rollback_point_verified"] is True, "unverified_rollback_point_cannot_claim_auto_rollback")
        require(
            data_compat in ("BACKWARD_COMPATIBLE", "REVERSIBLE_WITH_BACKUP"),
            "incompatible_data_cannot_claim_auto_rollback",
        )

    # 7. Data migration guard
    mig = cloud.get("data_migration_guard")
    require(isinstance(mig, dict), "data_migration_guard")
    has_mig = mig.get("has_schema_or_data_migration")
    reversible = mig.get("reversible")
    img_eq_db = mig.get("image_rollback_equals_db_rollback")
    backup_ok = mig.get("backup_restore_verified")
    blocked = mig.get("auto_progression_blocked")
    owner_auth = mig.get("owner_authorization_status")
    for b_name, b_val in (
        ("has_schema_or_data_migration", has_mig),
        ("reversible", reversible),
        ("image_rollback_equals_db_rollback", img_eq_db),
        ("backup_restore_verified", backup_ok),
        ("auto_progression_blocked", blocked),
    ):
        require(type(b_val) is bool, f"data_migration_guard.{b_name}")
    require(owner_auth in ("NOT_REQUIRED", "OWNER_APPROVED", "PENDING", "REJECTED"), "owner_authorization_status")
    if has_mig:
        require(img_eq_db is False, "image_rollback_never_equals_db_rollback")
        if reversible:
            require(backup_ok is True or blocked is True, "reversible_migration_requires_verified_backup")
    if not reversible or data_compat == "IRREVERSIBLE_REQUIRES_APPROVAL":
        require(is_non_empty_str(mig.get("independent_assessment_ref"), 5), "independent_assessment_ref")
        if owner_auth != "OWNER_APPROVED" or not backup_ok:
            require(blocked is True, "irreversible_migration_must_block_auto_progression")
            require(expected_terminal_state != "RELEASE_SUCCEEDED", "unapproved_irreversible_migration_cannot_succeed")

    # 8. Online acceptance & 5 terminal states
    online = cloud.get("online_acceptance")
    require(isinstance(online, dict), "online_acceptance")
    terminal = online.get("terminal_state")
    require(terminal == expected_terminal_state, "online_acceptance.terminal_state_mismatch")
    require(online.get("is_candidate_port_substituted") is False, "candidate_port_substitution_forbidden")
    live_url = online.get("live_entry_url")
    require(is_non_empty_str(live_url, 5), "online_acceptance.live_entry_url")
    require(
        not _is_candidate_or_precheck_url(live_url, deployment_target=rel_id["deployment_target"]),
        "candidate_or_loopback_url_substituted_for_live_entry",
    )
    if online.get("candidate_entry_url") is not None:
        require(is_non_empty_str(online["candidate_entry_url"], 5), "online_acceptance.candidate_entry_url")
        require(
            online["candidate_entry_url"].strip() != live_url.strip(),
            "candidate_entry_url_reused_as_live_entry_url",
        )
    if online.get("environment_tier") is not None:
        require(
            online["environment_tier"] in ("LIVE_PRODUCTION", "CANDIDATE", "PRECHECK", "STAGING", "SHADOW", "SIMULATED"),
            "online_acceptance.environment_tier",
        )
    if online.get("entry_kind") is not None:
        require(
            online["entry_kind"] in ("LIVE_PRODUCTION_ENTRY", "CANDIDATE_PRECHECK_ENTRY", "ISOLATED_TEST_ENTRY"),
            "online_acceptance.entry_kind",
        )
    require(type(online.get("runtime_identity_verified")) is bool, "online_acceptance.runtime_identity_verified")
    require(type(online.get("rollback_triggered")) is bool, "online_acceptance.rollback_triggered")

    if terminal == "RELEASE_SUCCEEDED":
        require(all(s["executed"] and s["status"] == "PASS" for s in steps), "all_8_steps_must_pass_for_release_succeeded")
        require(
            cutover["candidate_precheck_passed"] is True and cutover["cutover_executed"] is True,
            "release_succeeded_requires_precheck_and_cutover",
        )
        require(rb["rollback_point_verified"] is True, "release_succeeded_requires_verified_rollback_point")
        require(mig["auto_progression_blocked"] is False, "auto_progression_blocked_cannot_succeed")
        require(online.get("candidate_entry_status") == "PASS", "candidate_entry_status")
        require(online.get("live_production_entry_status") == "PASS", "live_production_entry_status")
        require(online["runtime_identity_verified"] is True, "runtime_identity_verified")
        require(online.get("observed_live_commit") == target_commit, "observed_live_commit")
        require(online["rollback_triggered"] is False, "rollback_triggered_cannot_claim_release_succeeded")
        require(
            rel_id["final_running_version"] == rel_id["candidate_running_version"],
            "final_running_version_must_match_candidate",
        )
        require(online.get("evidence_origin") == "LIVE_PRODUCTION", "online_acceptance.evidence_origin")
        if online.get("environment_tier") is not None:
            require(online["environment_tier"] == "LIVE_PRODUCTION", "online_acceptance.environment_tier")
        if online.get("entry_kind") is not None:
            require(online["entry_kind"] == "LIVE_PRODUCTION_ENTRY", "online_acceptance.entry_kind")
    elif terminal == "RELEASE_FAILED_ROLLED_BACK":
        require(
            any(s["status"] != "PASS" for s in steps)
            or online.get("candidate_entry_status") != "PASS"
            or online.get("live_production_entry_status") != "PASS",
            "rolled_back_state_requires_failure_evidence",
        )
        require(
            rel_id["final_running_version"] == rel_id["previous_running_version"],
            "rolled_back_final_version_must_match_previous",
        )
        if cutover["cutover_executed"]:
            require(online["rollback_triggered"] is True, "post_cutover_failure_requires_rollback_triggered")
            require(online.get("post_rollback_live_entry_verified") is True, "post_rollback_live_entry_verified")
            require(online.get("post_rollback_identity_verified") is True, "post_rollback_identity_verified")
            require(online.get("post_rollback_business_verified") is True, "post_rollback_business_verified")
            require(online.get("observed_live_commit") == previous_commit, "post_rollback_observed_live_commit")
        else:
            require(online["rollback_triggered"] is False, "pre_cutover_abort_should_not_trigger_post_cutover_rollback")
            require(online.get("observed_live_commit") == previous_commit, "pre_cutover_abort_observed_live_commit")
    elif terminal == "RELEASE_FAILED_ROLLBACK_FAILED":
        require(cutover["cutover_executed"] is True, "rollback_failed_implies_cutover_occurred")
        require(online["rollback_triggered"] is True, "rollback_failed_requires_rollback_triggered")
        require(
            not (
                online.get("post_rollback_live_entry_verified") is True
                and online.get("post_rollback_identity_verified") is True
                and online.get("post_rollback_business_verified") is True
            ),
            "rollback_failed_state_contradicts_all_post_rollback_checks_green",
        )
    elif terminal == "RUNTIME_IDENTITY_UNVERIFIABLE":
        require(
            online["runtime_identity_verified"] is False,
            "runtime_identity_unverifiable_consistency",
        )
    elif terminal == "ACCEPTANCE_INCOMPLETE":
        require(
            online.get("live_production_entry_status") != "PASS",
            "acceptance_incomplete_cannot_have_live_entry_pass",
        )

    return terminal


def _validate_runs_block(record: dict[str, Any], *, effective_target: str) -> None:
    require(type(record["ui_changed"]) is bool, "ui_changed")
    if not record["ui_changed"]:
        require(is_non_empty_str(record.get("diff_ref")), "diff_ref")

    runs = record.get("runs")
    if effective_target in REMOTE_DEPLOYMENT_TARGETS and runs is None and "cloud_anchor_release" in record:
        # Cloud Anchor 8-step chain is validated in validate_cloud_anchor_release; if ui_changed=False, diff_ref was checked above.
        return

    checks = ["unit", "contract", "integration", "secrets"]
    if record["ui_changed"]:
        checks.append("browser")
    checks.extend(["merge", "push", "rollback_ready", "deploy", "health", "live", "core"])
    require(isinstance(runs, list) and len(runs) == len(checks), "runs")
    for name, run in zip(checks, runs):
        require(isinstance(run, dict) and run.get("name") == name, name)
        require(type(run.get("exit_code")) is int and run["exit_code"] == 0, name)
        _check_desensitized_and_safe_command(run.get("command"), "command")
        require(is_non_empty_str(run.get("log_ref")), "log_ref")


def validate(project: dict[str, Any], record: dict[str, Any]) -> None:
    """Validate a PERSONAL_LOCAL release success receipt (100% backward-compatible with v3.2.x local records)."""
    require(isinstance(project, dict) and isinstance(record, dict), "record")
    require(project["release_profile"] == "PERSONAL_LOCAL", "release_profile")
    require(project["deployment_kind"] == "SERVICE", "deployment_kind")
    require(record["project_id"] == project["id"] and project["id"], "project_id")
    _check_no_secret_keys_recursive(record, "record")

    # Reject any non-PASS status or non-RELEASE_SUCCEEDED terminal state from being certified as a valid release PASS receipt!
    if "overall_status" in record:
        require(record["overall_status"] == "PASS", "overall_status_not_pass")
    if "pipeline_status" in record:
        require(record["pipeline_status"] == "PASS", "pipeline_status_not_pass")
    if "status" in record:
        require(record["status"] == "PASS", "status_not_pass")
    if "runtime_acceptance" in record:
        require(record["runtime_acceptance"] is True, "runtime_acceptance_not_true")
    if "release_succeeded" in record:
        require(record["release_succeeded"] is True, "release_succeeded_not_true")
    if "terminal_release_state" in record:
        require(
            record["terminal_release_state"] == "RELEASE_SUCCEEDED",
            f"terminal_state_not_release_succeeded:{record['terminal_release_state']}",
        )
    if isinstance(record.get("gates"), dict):
        for g_name, g_obj in record["gates"].items():
            if isinstance(g_obj, dict) and "passed" in g_obj:
                require(g_obj["passed"] is True, f"gate_not_passed:{g_name}")

    target = record["head"]
    previous = record["previous_commit"]
    require(commit(target) and commit(previous), "commit")
    require(target != previous, "previous_commit_equals_head")
    for field in ("tested_commit", "remote_main", "build_commit", "live_commit"):
        require(record[field] == target, field)
    if record.get("source_commit") is not None:
        require(record["source_commit"] == target, "source_commit")
    if isinstance(record.get("commit_identity"), dict):
        cid = record["commit_identity"]
        require(cid.get("all_consistent") is True, "commit_identity.all_consistent")
        for ck in ("LOCAL_HEAD", "REMOTE_HEAD", "BUILD_COMMIT", "LIVE_COMMIT"):
            if cid.get(ck) is not None:
                require(target.startswith(str(cid[ck])) and len(str(cid[ck])) >= 7, f"commit_identity.{ck}")

    if record.get("target_image") is not None:
        require(is_non_empty_str(record["target_image"], 3), "target_image")
        require(FLOATING_TAG_ONLY_RE.fullmatch(record["target_image"].strip()) is None, "floating_target_image_forbidden")
    if isinstance(record.get("rollback_contract"), dict):
        rbc = record["rollback_contract"]
        if "verified" in rbc:
            require(rbc["verified"] is True, "rollback_contract.verified")
        if rbc.get("target_tag") is not None:
            rtag = str(rbc["target_tag"]).strip()
            require(len(rtag) >= 2 and FLOATING_ROLLBACK_ALIAS_RE.fullmatch(rtag) is None, "rollback_contract.target_tag")
            if record.get("tag") is not None:
                require(rtag != str(record["tag"]).strip(), "rollback_contract_conflicts_with_target_tag")
    if isinstance(record.get("rollback_plan"), dict):
        rbp = record["rollback_plan"]
        if rbp.get("rollback_image") is not None:
            rb_img = str(rbp["rollback_image"]).strip()
            require(FLOATING_ROLLBACK_ALIAS_RE.fullmatch(rb_img) is None, "rollback_plan.rollback_image_floating")
            if record.get("target_image") is not None:
                require(rb_img != str(record["target_image"]).strip(), "rollback_plan_conflicts_with_target_image")

    effective_target = _detect_effective_deployment_target(project, record)
    _validate_runs_block(record, effective_target=effective_target)

    require(record["read_only"] is True or record.get("production_safe_acceptance") is True, "read_only")
    if record.get("production_safe_acceptance") is True and record["read_only"] is not True:
        require("playwright_user_journey_acceptance" in record, "production_safe_acceptance_requires_playwright_evidence")
    require(record["health_path"] in ("/health", "/api/health", "/healthz") if effective_target in REMOTE_DEPLOYMENT_TARGETS else record["health_path"] == "/health", "health_path")

    cloud_digest: str | None = None
    cloud_live_url: str | None = None
    if isinstance(record.get("cloud_anchor_release"), dict):
        rel_id_blk = record["cloud_anchor_release"].get("release_identity")
        if isinstance(rel_id_blk, dict) and isinstance(rel_id_blk.get("artifact_digest"), str):
            cloud_digest = rel_id_blk["artifact_digest"]
        oa_blk = record["cloud_anchor_release"].get("online_acceptance")
        if isinstance(oa_blk, dict) and isinstance(oa_blk.get("live_entry_url"), str):
            cloud_live_url = oa_blk["live_entry_url"]

    validate_tiered_auto_release(project, record)
    validate_approval_and_evidence_boundaries(
        project,
        record,
        require_live_release_pass=True,
        target_commit=target,
        expected_artifact_digest=cloud_digest,
    )

    # Anti-downgrade: Remote targets ALWAYS enforce STD-032 §1.3.3 regardless of omitted version fields!
    if effective_target in REMOTE_DEPLOYMENT_TARGETS or "cloud_anchor_release" in record:
        require("cloud_anchor_release" in record, "cloud_anchor_release_required")
        require(record.get("terminal_release_state", "RELEASE_SUCCEEDED") == "RELEASE_SUCCEEDED", "terminal_release_state")
        validate_cloud_anchor_release(
            record["cloud_anchor_release"],
            target_commit=target,
            previous_commit=previous,
            expected_terminal_state="RELEASE_SUCCEEDED",
            expected_deployment_target=effective_target,
        )

    # Anti-downgrade: Playwright discovery-driven user journey gates apply whenever supplied, required by project, or remote UI changed!
    playwright_required = (
        "playwright_user_journey_acceptance" in record
        or project.get("ui_acceptance_required") is True
        or (effective_target in REMOTE_DEPLOYMENT_TARGETS and record["ui_changed"] is True)
    )
    if playwright_required:
        require("playwright_user_journey_acceptance" in record, "playwright_user_journey_acceptance_required")
        validate_playwright_user_journey(
            record["playwright_user_journey_acceptance"],
            ui_changed=record["ui_changed"],
            has_web_ui=project.get("has_web_ui"),
            has_quota_or_dispatch=project.get("has_quota_or_dispatch"),
            deployment_target=effective_target,
            require_live_production=True,
            expected_live_commit=target,
            expected_artifact_digest=cloud_digest,
            expected_live_entry_url=cloud_live_url,
        )


def validate_release_audit_record(project: dict[str, Any], record: dict[str, Any]) -> str:
    """Validate a v3.3.0 release outcome audit record across all 5 terminal states.

    Strictly forbids reporting rollback (`RELEASE_FAILED_ROLLED_BACK`) or incomplete/unverifiable
    outcomes as release `PASS`. Returns the verified terminal state string.
    """
    require(isinstance(project, dict) and isinstance(record, dict), "record")
    require(project["release_profile"] == "PERSONAL_LOCAL", "release_profile")
    require(project["deployment_kind"] == "SERVICE", "deployment_kind")
    require(record["project_id"] == project["id"] and project["id"], "project_id")
    _check_no_secret_keys_recursive(record, "record")

    terminal = record.get("terminal_release_state")
    require(terminal in TERMINAL_RELEASE_STATES, "terminal_release_state")

    if terminal == "RELEASE_SUCCEEDED":
        validate(project, record)
        return terminal

    # Non-succeeded terminal states MUST NEVER claim release PASS!
    for status_key in ("overall_status", "pipeline_status", "status"):
        require(
            record.get(status_key) not in ("PASS", "READY", "SUCCEEDED", "RELEASE_SUCCEEDED", "SUCCESS"),
            f"non_succeeded_terminal_state_cannot_report_{status_key}_pass",
        )
    require(record.get("release_succeeded") is not True, "non_succeeded_terminal_state_cannot_claim_release_succeeded")
    require(record.get("runtime_acceptance") is not True, "non_succeeded_terminal_state_cannot_claim_runtime_acceptance_true")

    target = record["head"]
    previous = record["previous_commit"]
    require(commit(target) and commit(previous), "commit")
    require(target != previous, "previous_commit_equals_head")
    for opt_commit_key in ("source_commit", "tested_commit", "build_commit"):
        if record.get(opt_commit_key) is not None:
            require(record[opt_commit_key] == target, f"audit_{opt_commit_key}_conflict")

    effective_target = _detect_effective_deployment_target(project, record)
    validate_tiered_auto_release(project, record)
    validate_approval_and_evidence_boundaries(
        project,
        record,
        require_live_release_pass=False,
        target_commit=target,
    )

    require("cloud_anchor_release" in record, "cloud_anchor_release_required_for_audit")
    validate_cloud_anchor_release(
        record["cloud_anchor_release"],
        target_commit=target,
        previous_commit=previous,
        expected_terminal_state=terminal,
        expected_deployment_target=effective_target,
    )
    return terminal


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--allow-failure-audit",
        action="store_true",
        help="Validate non-PASS failure/rollback audit records without certifying release success",
    )
    args = parser.parse_args()
    try:
        manifest = args.project_root / "engineering-manifest.yaml"
        project = yaml.safe_load(manifest.read_text(encoding="utf-8"))["project"]
        payload = json.loads(args.receipt.read_text(encoding="utf-8"))
        if args.allow_failure_audit:
            state = validate_release_audit_record(project, payload)
            print(f"VALID_AUDIT_RECORD: terminal_state={state} (not a release success certification if != RELEASE_SUCCEEDED)")
            return 0
        validate(project, payload)
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
        print("BLOCK: invalid manifest or incomplete local service receipt")
        return 1
    print("VALID_CONTRACT: execution and human acceptance are not certified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
