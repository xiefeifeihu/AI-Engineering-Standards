#!/usr/bin/env python3
"""Formal Shared AI Infrastructure Ownership Cutover & Evidence Validator (STD-002 v2.0.0 / STD-033).

Separates five independent verification verdicts (never substituting Schema PASS or precheck for formal certification):
  1. ROOT_SCHEMA_VALIDATION       (`root_schema_status`): Root compatibility validation against
                                    schemas/shared-infra-ownership-transition.schema.json (historical readability preserved)
  2. STRICT_SCHEMA_GATE           (`strict_gate_status`): Strict formal gate validation against #/$defs/effective_gate
  3. PHYSICAL_EVIDENCE_VALIDATION (`physical_evidence_status`): Controlled-root physical evidence verification
                                    (existence, readability, path normalization, containment, symlink/reparse blocking,
                                    SHA-256 digest classification/conflict rejection, T01-T10 single-source or cross-repo
                                    8+2 append-only joint evidence traceability, F05 result/status consistency and
                                    duplicate-case rejection, independent CPA/Ollama/Vault smoke invariant proof scope,
                                    append-only M5 supplement linkage, and F06 approval artifact verification)
  4. LISTENER_CLASSIFICATION      (`listener_classification_status`): Formal 18317/18318 listener observation &
                                    Docker bridge lifecycle verification via check-shared-inference.py (F04 / F07)
  5. FORMAL_CUTOVER_CERTIFICATION (`formal_cutover_certification_status` & `overall_cutover_certified`):
                                    True ONLY when ALL required gates empirically PASS (never True on NOT_RUN, UNKNOWN,
                                    NOT_VERIFIABLE, FAIL, or BLOCK)

Zero host-specific absolute production paths are hardcoded. Callers supply `--evidence-root` explicitly.
Never fabricates Owner approvals, test executions, or runtime probes. Never mutates original M5 or source evidence files.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA_PATH = REPO_ROOT / "schemas" / "shared-infra-ownership-transition.schema.json"
CHECK_INFERENCE_PATH = REPO_ROOT / "tools" / "check-shared-inference.py"

CANONICAL_JSON_METHOD = "SORT_KEYS_COMPACT_UTF8_ALLOW_NAN_FALSE"
OFFICIAL_CLOUD_CPA_ENDPOINT = "https://cpa.in.ecarx.eu.org/v1"
OFFICIAL_VAULT_ENDPOINTS = frozenset({"https://127.0.0.1:8443", "127.0.0.1:8443"})

SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REQUIRED_T_CASES = [f"T{i:02d}" for i in range(1, 11)]
REQUIRED_T_CASE_SET = frozenset(REQUIRED_T_CASES)
REQUIRED_COMPONENTS = ("cpa", "ollama", "vault")
REQUIRED_EFFECTIVE_DECISIONS = (
    "DECISION-STD",
    "DECISION-M2",
    "DECISION-M3",
    "DECISION-M3-CPA",
    "DECISION-M3-OLLAMA",
    "DECISION-M4",
    "DECISION-M4-VAULT",
    "DECISION-M5",
)
VALID_VERDICT_VALUES = frozenset(
    {"PASS", "FAIL", "BLOCK", "SKIPPED", "NOT_RUN", "IN_PROGRESS", "UNKNOWN"}
)
EXTERNAL_URI_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")

# F08: Controlled task-level case ownership registry & runtime configuration requirements.
# Future cross-repo tasks can supply an external controlled `--case-ownership-manifest`
# instead of hardcoding all tasks to one split. Evidence under verification MUST NOT
# self-declare its own expected ownership mapping.
CONTROLLED_REPO_CANONICAL_ALIASES: dict[str, frozenset[str]] = {
    "ai-engineering-hub": frozenset({"ai-engineering-hub", "xiefeifeihu/ai-engineering-hub", "hub"}),
    "ai-kb-infra": frozenset({"ai-kb-infra", "xiefeifeihu/ai-kb", "ai-kb"}),
}
CONTROLLED_SUITE_CASE_OWNERSHIP: dict[str, dict[str, str]] = {
    "shared-infra-decoupling-t01-t10": {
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
    }
}
SELF_DECLARED_OWNERSHIP_KEYS = frozenset(
    {
        "expected_case_ownership",
        "case_ownership_map",
        "case_ownership_manifest",
        "self_declared_case_ownership",
        "expected_case_owners",
    }
)
REQUIRED_RUNTIME_CONFIG_FIELDS = (
    "ownership_state",
    "cloud_cpa_endpoint",
    "vault_endpoint",
    "standards_contract_version",
    "config_epoch",
)
FORBIDDEN_PLACEHOLDER_EPOCHS = frozenset(
    {
        "",
        "unknown",
        "none",
        "null",
        "n/a",
        "na",
        "fake",
        "fabricated",
        "default",
        "placeholder",
        "auto",
        "tbd",
        "backfilled",
        "manual-fake",
    }
)

# F09: Explicit canonical formal invariants and positive-only exact whitelist aliases.
# Substring matching (e.g. `"mtls" in token`, `"revocation" in token`, `"audit" in token`)
# is strictly prohibited.
COMPONENT_REQUIRED_INVARIANTS: dict[str, tuple[str, ...]] = {
    "vault": ("mtls", "monotonic_revocation", "audit_append_only"),
    "cpa": ("official_direct_https_endpoint", "auth_boundary_enforced", "hub_owner_control_plane"),
    "ollama": ("service_health_verified", "hub_owner_boundary"),
}
COMPONENT_POSITIVE_INVARIANT_ALIASES: dict[str, dict[str, str]] = {
    "vault": {
        "mtls": "mtls",
        "mtls_enforced": "mtls",
        "mtls_verified": "mtls",
        "vault_mtls_enforced": "mtls",
        "vault_mtls_verified": "mtls",
        "monotonic_revocation": "monotonic_revocation",
        "monotonic_revocation_verified": "monotonic_revocation",
        "monotonic_revocation_enabled": "monotonic_revocation",
        "vault_monotonic_revocation_verified": "monotonic_revocation",
        "audit_append_only": "audit_append_only",
        "audit_log_append_only": "audit_append_only",
        "audit_log_append_only_verified": "audit_append_only",
        "audit_append_only_verified": "audit_append_only",
        "vault_audit_append_only_verified": "audit_append_only",
        "loopback_8443_only": "loopback_8443_only",
        "standalone_loopback_8443": "loopback_8443_only",
        "no_hub_plaintext_credential_mount": "no_hub_plaintext_credential_mount",
    },
    "cpa": {
        "official_direct_https_endpoint": "official_direct_https_endpoint",
        "direct_https_endpoint_verified": "official_direct_https_endpoint",
        "cloud_cpa_direct_https_verified": "official_direct_https_endpoint",
        "cpa_direct_https_verified": "official_direct_https_endpoint",
        "auth_boundary_enforced": "auth_boundary_enforced",
        "cpa_auth_boundary_enforced": "auth_boundary_enforced",
        "authenticated_control_plane_verified": "auth_boundary_enforced",
        "hub_owner_control_plane": "hub_owner_control_plane",
        "controlled_owner_verified": "hub_owner_control_plane",
        "cpa_hub_owner_verified": "hub_owner_control_plane",
        "cpa_owner_boundary_verified": "hub_owner_control_plane",
        "legacy_tunnel_absent": "legacy_tunnel_absent",
        "local_cpa_18117_verified": "local_cpa_18117_verified",
        "service_health_verified": "service_health_verified",
    },
    "ollama": {
        "service_health_verified": "service_health_verified",
        "control_plane_health_verified": "service_health_verified",
        "ollama_control_plane_healthy": "service_health_verified",
        "ollama_service_health_verified": "service_health_verified",
        "hub_owner_boundary": "hub_owner_boundary",
        "controlled_owner_verified": "hub_owner_boundary",
        "ollama_hub_owner_verified": "hub_owner_boundary",
        "legacy_aikb_writes_disabled_verified": "hub_owner_boundary",
        "model_catalog_readable": "model_catalog_readable",
        "ollama_catalog_readable": "model_catalog_readable",
        "model_dir_preserved_no_relocation": "model_dir_preserved_no_relocation",
    },
}
COMPONENT_REACHABILITY_ONLY_TOKENS: dict[str, frozenset[str]] = {
    "vault": frozenset({"tcp_connect", "tcp", "systemd_active", "process_active"}),
    "cpa": frozenset({"http_401", "tcp_connect", "tcp", "unauthenticated_401", "ping_only"}),
    "ollama": frozenset(
        {"model_catalog_readable", "ollama_catalog_readable", "api_tags_200", "http_200", "tcp_connect", "tcp"}
    ),
}
NEGATIVE_INVARIANT_SUFFIXES = (
    "_disabled",
    "_failed",
    "_fail",
    "_unverified",
    "_not_verified",
    "_bypassed",
    "_skipped",
    "_missing",
    "_false",
    "_off",
    "_error",
    "_invalid",
)
VALID_VERIFICATION_LEVELS = frozenset(
    {"BASIC_REACHABILITY", "FORMAL_INVARIANT_VERIFICATION", "NOT_VERIFIABLE"}
)


def _load_inference_checker():
    spec = importlib.util.spec_from_file_location("check_shared_inference_runtime", CHECK_INFERENCE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {CHECK_INFERENCE_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def canonical_json_bytes(obj: Any) -> bytes:
    """Deterministic UTF-8 canonical JSON serialization (sort_keys=True, compact separators, allow_nan=False)."""
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def canonical_json_sha256(obj: Any) -> str:
    """Compute SHA-256 hex digest over deterministic canonical JSON bytes."""
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest().lower()


def classify_sha256(value: Any) -> tuple[str, str | None]:
    """Explicitly distinguish MISSING, INVALID, and VALID SHA-256 digests (F06).

    Returns (state, normalized_hex_or_None):
      - ("MISSING", None) when value is None
      - ("INVALID", None) when value is non-string, empty/whitespace, or not 64-hex (after optional 'sha256:')
      - ("VALID", lower_64_hex) when valid
    """
    if value is None:
        return "MISSING", None
    if not isinstance(value, str):
        return "INVALID", None
    raw = value.strip()
    if not raw:
        return "INVALID", None
    if raw.lower().startswith("sha256:"):
        raw = raw[7:].strip()
    if not SHA256_RE.fullmatch(raw):
        return "INVALID", None
    return "VALID", raw.lower()


def _normalize_sha256(value: Any) -> str | None:
    state, norm = classify_sha256(value)
    return norm if state == "VALID" else None


def _parse_iso8601_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else None


def _is_valid_iso8601_utc(value: Any) -> bool:
    return _parse_iso8601_utc(value) is not None


def _is_strict_non_negative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def evaluate_result_status_pair(
    rec: dict[str, Any],
    context: str,
) -> tuple[bool, str | None, list[str]]:
    """Evaluate paired `result` and `status` fields consistently without letting PASS mask FAIL/BLOCK/SKIPPED/UNKNOWN (F05).

    Rules:
      - At least one of `result` or `status` MUST be present.
      - Any present field MUST be a valid string verdict in VALID_VERDICT_VALUES (rejects None, empty, bool, int, list, dict).
      - When both `result` and `status` are present, they MUST match semantically (e.g. PASS/PASS).
      - Any contradiction (FAIL/PASS, PASS/FAIL, BLOCK/PASS, PASS/SKIPPED, UNKNOWN/PASS, etc.) is rejected.
      - Returns (is_pass, canonical_verdict_or_None, error_messages).
    """
    errors: list[str] = []
    has_result = "result" in rec
    has_status = "status" in rec

    if not has_result and not has_status:
        return False, None, [f"{context}_MISSING_RESULT_AND_STATUS"]

    parsed: dict[str, str] = {}
    for field_name, present in (("result", has_result), ("status", has_status)):
        if not present:
            continue
        raw_val = rec.get(field_name)
        if not isinstance(raw_val, str):
            errors.append(
                f"{context}_INVALID_{field_name.upper()}_TYPE: expected non-empty verdict string, got {type(raw_val).__name__}"
            )
            continue
        norm = raw_val.strip().upper()
        if not norm:
            errors.append(f"{context}_EMPTY_{field_name.upper()}")
            continue
        if norm not in VALID_VERDICT_VALUES:
            errors.append(f"{context}_UNRECOGNIZED_{field_name.upper()}: {raw_val!r}")
            continue
        parsed[field_name] = norm

    if errors:
        return False, None, errors

    if "result" in parsed and "status" in parsed:
        if parsed["result"] != parsed["status"]:
            return (
                False,
                "CONFLICT",
                [
                    f"{context}_CONFLICTING_RESULT_AND_STATUS: result={parsed['result']!r} conflicts with status={parsed['status']!r}"
                ],
            )
        verdict = parsed["result"]
    else:
        verdict = parsed.get("result") or parsed.get("status")

    if verdict != "PASS":
        return False, verdict, [f"{context}_NOT_PASS: verdict={verdict!r}"]

    return True, "PASS", []


def _split_evidence_ref(ref: str) -> tuple[str, str | None]:
    if "#" in ref:
        path_part, record_id = ref.split("#", 1)
        return path_part, record_id
    return ref, None


def _is_reparse_point_or_symlink(path: Path) -> bool:
    """Detect POSIX/Windows symlinks AND Windows NTFS junctions / mount points / reparse points."""
    try:
        if path.is_symlink():
            return True
        if hasattr(path, "is_junction") and path.is_junction():
            return True
    except OSError:
        return True
    try:
        st_l = os.lstat(path)
        if hasattr(st_l, "st_file_attributes") and (st_l.st_file_attributes & 0x0400):
            return True
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return False


def _win32_get_long_path_existing(path_str: str) -> str:
    """Expand Windows 8.3 short names (e.g. RUNNER~1 -> runneradmin) on an existing path via
    Win32 GetLongPathNameW WITHOUT following symlinks, NTFS junctions, or mount points.
    """
    if os.name != "nt" or not path_str:
        return path_str
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        get_long = kernel32.GetLongPathNameW
        get_long.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
        get_long.restype = ctypes.c_uint

        def _query(raw: str) -> str | None:
            buf_len = max(len(raw) + 256, 1024)
            buf = ctypes.create_unicode_buffer(buf_len)
            res = get_long(raw, buf, buf_len)
            if res > buf_len:
                buf = ctypes.create_unicode_buffer(res + 1)
                res = get_long(raw, buf, res + 1)
            if 0 < res <= len(buf):
                return buf.value
            return None

        expanded = _query(path_str)
        if expanded:
            return expanded
        if not path_str.startswith("\\\\?\\") and len(path_str) >= 240:
            if path_str.startswith("\\\\"):
                ext_out = _query("\\\\?\\UNC\\" + path_str[2:])
                if ext_out and ext_out.startswith("\\\\?\\UNC\\"):
                    return "\\\\" + ext_out[8:]
            else:
                ext_out = _query("\\\\?\\" + path_str)
                if ext_out and ext_out.startswith("\\\\?\\"):
                    return ext_out[4:]
    except Exception:
        pass
    return path_str


def _expand_short_path_no_follow(path_str: str) -> str:
    """Expand Windows 8.3 short names along the deepest existing prefix of `path_str`
    without following symlinks or NTFS reparse points, preserving any non-existent trailing segments.
    """
    if os.name != "nt" or not path_str:
        return path_str
    cur = Path(path_str)
    tail_parts: list[str] = []
    while True:
        cur_str = str(cur)
        if os.path.lexists(cur_str):
            expanded_base = Path(_win32_get_long_path_existing(cur_str))
            for seg in reversed(tail_parts):
                expanded_base = expanded_base / seg
            return str(expanded_base)
        parent = cur.parent
        if parent == cur:
            return path_str
        tail_parts.append(cur.name)
        cur = parent


def validate_controlled_target_path(
    evidence_root: Path,
    file_path: Path,
    *,
    label: str = "CONTROLLED_INPUT",
    must_exist: bool = True,
) -> tuple[bool, Path | None, str | None, str]:
    """Validate that a filesystem target stays strictly within `evidence_root` (F10 / D2-F02).

    Separates lexical checks (NUL bytes, cross-drive, drive-relative, raw `..`) from canonical
    Windows 8.3 short-path expansion and segment-by-segment symlink/junction/reparse-point checks.
    When `must_exist=False` (e.g. `merge-joint --output`), verifies all existing parent/leaf
    components for symlinks/reparse points (including dangling symlinks) and validates remaining
    non-existent segments lexically.
    """
    if "\x00" in str(evidence_root):
        return False, None, None, "EVIDENCE_ROOT_NUL_BYTE_FORBIDDEN"
    if not evidence_root.exists() or not evidence_root.is_dir():
        return False, None, None, f"EVIDENCE_ROOT_NOT_FOUND: '{evidence_root}'"
    if _is_reparse_point_or_symlink(evidence_root):
        return False, None, None, "EVIDENCE_ROOT_SYMLINK_OR_REPARSE_FORBIDDEN"

    try:
        resolved_root = evidence_root.resolve(strict=True)
    except OSError as exc:
        return False, None, None, f"EVIDENCE_ROOT_RESOLVE_ERROR: {exc}"

    root_abs_raw = Path(os.path.abspath(str(evidence_root)))
    root_lex_expanded = Path(_expand_short_path_no_follow(str(root_abs_raw)))
    if ".artifacts" in {part.lower() for part in resolved_root.parts} or ".artifacts" in {
        part.lower() for part in root_lex_expanded.parts
    }:
        return False, None, None, "EVIDENCE_ROOT_EPHEMERAL_ARTIFACTS_FORBIDDEN"

    raw_str = str(file_path)
    if "\x00" in raw_str:
        return False, None, None, f"{label}_NUL_BYTE_FORBIDDEN"
    if not raw_str or not raw_str.strip():
        return False, None, None, f"{label}_EMPTY_RELATIVE_PATH"

    raw_tokens = [tok for tok in re.split(r"[\\/]+", raw_str) if tok]
    has_raw_dotdot = ".." in raw_tokens

    if (raw_str.startswith("\\\\") or raw_str.startswith("//")) and not str(resolved_root).startswith("\\\\"):
        return (
            False,
            None,
            None,
            f"{label}_OUTSIDE_EVIDENCE_ROOT: '{file_path}' escapes controlled evidence root '{resolved_root}'",
        )

    if file_path.drive:
        if resolved_root.drive and file_path.drive.lower() != resolved_root.drive.lower():
            return (
                False,
                None,
                None,
                f"{label}_CROSS_DRIVE_FORBIDDEN: '{file_path}' (drive {file_path.drive}) != evidence_root (drive {resolved_root.drive})",
            )
        if not file_path.is_absolute():
            return False, None, None, f"{label}_DRIVE_RELATIVE_FORBIDDEN: '{file_path}'"

    # Compute lexical absolute path WITHOUT following symlinks/junctions
    if file_path.is_absolute():
        abs_candidate = Path(os.path.abspath(raw_str))
    else:
        abs_candidate = Path(os.path.abspath(str(resolved_root / file_path)))

    if abs_candidate.drive and resolved_root.drive:
        if abs_candidate.drive.lower() != resolved_root.drive.lower():
            return (
                False,
                None,
                None,
                f"{label}_CROSS_DRIVE_FORBIDDEN: '{file_path}' (drive {abs_candidate.drive}) != evidence_root (drive {resolved_root.drive})",
            )

    # Expand Windows 8.3 short names (RUNNER~1 -> runneradmin) without following symlinks/junctions
    cand_expanded = Path(_expand_short_path_no_follow(str(abs_candidate)))

    allowed_roots: list[Path] = [resolved_root]
    if os.path.normcase(str(root_lex_expanded)) != os.path.normcase(str(resolved_root)):
        allowed_roots.append(root_lex_expanded)

    cand_trimmed_norm = os.path.normcase(str(cand_expanded).rstrip("\\/"))
    cand_full_str = str(cand_expanded)
    cand_full_norm = os.path.normcase(cand_full_str)
    matched_rel_str: str | None = None
    equals_root = False

    for base_root in allowed_roots:
        base_trimmed = str(base_root).rstrip("\\/")
        base_norm = os.path.normcase(base_trimmed)
        if cand_trimmed_norm == base_norm:
            equals_root = True
            break
        prefix_norm = base_norm + os.sep
        if cand_full_norm.startswith(prefix_norm):
            matched_rel_str = cand_full_str[len(prefix_norm) :]
            break

    # Defense-in-depth fallback: directory-identity check (os.path.samefile) rejecting any unshared reparse ancestor
    if matched_rel_str is None and not equals_root:
        shared_root_ancestors = {
            os.path.normcase(str(p)) for p in [root_abs_raw, *root_abs_raw.parents, resolved_root, *resolved_root.parents]
        }
        for anc in [cand_expanded, *cand_expanded.parents]:
            anc_str = str(anc)
            if not os.path.lexists(anc_str):
                continue
            if _is_reparse_point_or_symlink(anc):
                break
            if any(
                os.path.normcase(str(p)) not in shared_root_ancestors and _is_reparse_point_or_symlink(p)
                for p in anc.parents
                if os.path.lexists(str(p))
            ):
                break
            try:
                if os.path.samefile(anc_str, str(resolved_root)):
                    if anc == cand_expanded:
                        equals_root = True
                    else:
                        matched_rel_str = str(cand_expanded.relative_to(anc))
                    break
            except OSError:
                continue

    if equals_root:
        if has_raw_dotdot:
            return False, None, None, f"{label}_TRAVERSAL_FORBIDDEN: '{file_path}'"
        return False, None, None, f"{label}_EQUALS_EVIDENCE_ROOT: '{file_path}'"

    if matched_rel_str is None:
        return (
            False,
            None,
            None,
            f"{label}_OUTSIDE_EVIDENCE_ROOT: '{file_path}' escapes controlled evidence root '{resolved_root}'",
        )

    # Block intra-root raw `..` traversal (prevents `evil_junction/../real` lexical collapse)
    if has_raw_dotdot:
        return False, None, None, f"{label}_TRAVERSAL_FORBIDDEN: '{file_path}'"

    rel_parts = [p for p in Path(matched_rel_str).parts if p not in ("", ".")]
    if not rel_parts:
        return False, None, None, f"{label}_EMPTY_RELATIVE_PATH"

    cursor = resolved_root
    missing_started = False
    deepest_existing = resolved_root
    for seg in rel_parts:
        if seg == "..":
            return False, None, None, f"{label}_TRAVERSAL_FORBIDDEN: '{file_path}'"
        if seg.lower() == ".artifacts":
            return False, None, None, f"{label}_EPHEMERAL_ARTIFACTS_FORBIDDEN: '{file_path}'"
        cursor = cursor / seg
        if missing_started:
            continue
        if cursor.is_symlink():
            return False, None, None, f"{label}_SYMLINK_FORBIDDEN: '{file_path}'"
        try:
            st_l = os.lstat(cursor)
            if (hasattr(cursor, "is_junction") and cursor.is_junction()) or (
                hasattr(st_l, "st_file_attributes") and (st_l.st_file_attributes & 0x0400)
            ):
                return False, None, None, f"{label}_REPARSE_POINT_FORBIDDEN: '{file_path}'"
            deepest_existing = cursor
        except FileNotFoundError:
            if must_exist:
                return False, None, None, f"{label}_NOT_FOUND: '{file_path}'"
            missing_started = True
            continue
        except OSError as exc:
            return False, None, None, f"{label}_STAT_ERROR: {exc}"

    try:
        resolved_existing = deepest_existing.resolve(strict=True)
        resolved_existing.relative_to(resolved_root)
    except ValueError:
        return False, None, None, f"{label}_ROOT_ESCAPE: '{file_path}'"
    except OSError as exc:
        return False, None, None, f"{label}_RESOLVE_ERROR: {exc}"

    if missing_started:
        target_uncreated = resolved_root.joinpath(*rel_parts)
        rel_uncreated = target_uncreated.relative_to(resolved_root)
        if any(part.lower() == ".artifacts" for part in rel_uncreated.parts):
            return False, None, None, f"{label}_EPHEMERAL_ARTIFACTS_FORBIDDEN: '{file_path}'"
        return True, target_uncreated, rel_uncreated.as_posix(), "OK"

    resolved_file = resolved_existing
    rel_resolved = resolved_file.relative_to(resolved_root)
    if any(part.lower() == ".artifacts" for part in rel_resolved.parts):
        return False, None, None, f"{label}_EPHEMERAL_ARTIFACTS_FORBIDDEN: '{file_path}'"

    if must_exist:
        if not resolved_file.is_file():
            return False, None, None, f"{label}_NOT_A_FILE: '{file_path}'"
        try:
            with resolved_file.open("rb") as f:
                f.read(1)
        except OSError as exc:
            return False, None, None, f"{label}_UNREADABLE: {exc}"
    else:
        if resolved_file.is_dir():
            return False, None, None, f"{label}_NOT_A_FILE: '{file_path}'"

    return True, resolved_file, rel_resolved.as_posix(), "OK"


def validate_controlled_file_path(
    evidence_root: Path,
    file_path: Path,
    *,
    label: str = "CONTROLLED_INPUT",
) -> tuple[bool, Path | None, str | None, str]:
    """Validate that an existing readable file stays strictly within `evidence_root` (F10)."""
    return validate_controlled_target_path(evidence_root, file_path, label=label, must_exist=True)


def resolve_controlled_evidence_path(
    evidence_root: Path,
    evidence_ref: str,
) -> tuple[bool, Path | None, str | None, str]:
    """Validate and resolve a durable evidence reference strictly inside `evidence_root`.

    Blocks:
      - empty/whitespace strings or leading/trailing whitespace
      - absolute paths, drive letters, UNC paths, NUL bytes
      - '.' or '..' traversal segments
      - ephemeral `.artifacts` path segments
      - symlinks / junctions / Windows reparse points anywhere along the path
      - missing or unreadable files
    """
    if not isinstance(evidence_ref, str) or not evidence_ref or evidence_ref != evidence_ref.strip():
        return False, None, None, "EVIDENCE_REF_EMPTY_OR_WHITESPACE"

    path_part, record_id = _split_evidence_ref(evidence_ref)
    if not path_part or path_part != path_part.strip():
        return False, None, None, "EVIDENCE_REF_EMPTY_PATH"
    if record_id is not None and (not record_id or record_id != record_id.strip()):
        return False, None, None, "EVIDENCE_REF_INVALID_LOCATOR"
    if "\x00" in path_part:
        return False, None, None, "EVIDENCE_REF_NUL_BYTE"
    if path_part.startswith("/") or path_part.startswith("\\") or re.match(r"^[A-Za-z]:", path_part):
        return False, None, None, f"EVIDENCE_REF_ABSOLUTE_PATH_FORBIDDEN: '{path_part}'"
    if "\\" in path_part:
        return False, None, None, f"EVIDENCE_REF_BACKSLASH_FORBIDDEN: '{path_part}'"

    segments = path_part.split("/")
    for seg in segments:
        if seg in ("", ".", ".."):
            return False, None, None, f"EVIDENCE_REF_TRAVERSAL_FORBIDDEN: '{path_part}'"
        if seg.lower() == ".artifacts":
            return False, None, None, f"EVIDENCE_REF_EPHEMERAL_ARTIFACTS_FORBIDDEN: '{path_part}'"

    if not evidence_root.exists() or not evidence_root.is_dir():
        return False, None, None, f"EVIDENCE_ROOT_NOT_FOUND: '{evidence_root}'"
    if _is_reparse_point_or_symlink(evidence_root):
        return False, None, None, "EVIDENCE_ROOT_SYMLINK_FORBIDDEN"

    resolved_root = evidence_root.resolve(strict=True)
    if ".artifacts" in {part.lower() for part in resolved_root.parts}:
        return False, None, None, "EVIDENCE_ROOT_EPHEMERAL_ARTIFACTS_FORBIDDEN"

    cursor = resolved_root
    for seg in segments:
        cursor = cursor / seg
        if cursor.is_symlink():
            return False, None, None, f"EVIDENCE_REF_SYMLINK_FORBIDDEN: '{path_part}'"
        try:
            st_l = os.lstat(cursor)
            if hasattr(st_l, "st_file_attributes") and (st_l.st_file_attributes & 0x0400):
                return False, None, None, f"EVIDENCE_REF_REPARSE_POINT_FORBIDDEN: '{path_part}'"
        except FileNotFoundError:
            return False, None, None, f"EVIDENCE_FILE_NOT_FOUND: '{path_part}'"
        except OSError as exc:
            return False, None, None, f"EVIDENCE_FILE_STAT_ERROR: {exc}"

    try:
        resolved_file = cursor.resolve(strict=True)
    except OSError as exc:
        return False, None, None, f"EVIDENCE_FILE_RESOLVE_ERROR: {exc}"

    try:
        resolved_file.relative_to(resolved_root)
    except ValueError:
        return False, None, None, f"EVIDENCE_REF_ROOT_ESCAPE: '{path_part}'"

    if not resolved_file.is_file():
        return False, None, None, f"EVIDENCE_REF_NOT_A_FILE: '{path_part}'"

    try:
        with resolved_file.open("rb") as f:
            f.read(1)
    except OSError as exc:
        return False, None, None, f"EVIDENCE_FILE_UNREADABLE: {exc}"

    return True, resolved_file, record_id, "OK"


def _locate_record_in_evidence_file(
    file_path: Path,
    record_id: str | None,
) -> tuple[bool, dict[str, Any] | None, str]:
    """Read a JSON evidence file and return the target record object (top-level or addressed by `#record_id`)."""
    try:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, None, f"EVIDENCE_JSON_PARSE_ERROR: {file_path.name}: {exc}"

    if not isinstance(payload, dict):
        return False, None, f"EVIDENCE_JSON_NOT_OBJECT: {file_path.name}"

    if record_id is None:
        return True, payload, "OK"

    records = payload.get("records")
    if isinstance(records, dict) and record_id in records and isinstance(records[record_id], dict):
        return True, records[record_id], "OK"
    if isinstance(records, list):
        for entry in records:
            if isinstance(entry, dict) and entry.get("record_id") == record_id:
                return True, entry, "OK"

    components = payload.get("components")
    if isinstance(components, dict) and record_id in components and isinstance(components[record_id], dict):
        return True, components[record_id], "OK"

    if record_id in payload and isinstance(payload[record_id], dict):
        return True, payload[record_id], "OK"

    tc = payload.get("transition_criteria")
    if isinstance(tc, dict) and record_id in tc and isinstance(tc[record_id], dict):
        return True, tc[record_id], "OK"

    return False, None, f"EVIDENCE_RECORD_LOCATOR_NOT_FOUND: '{record_id}' in '{file_path.name}'"


def _merge_expected_digests(
    evidence_digests: dict[str, str] | None,
    supplement_record: dict[str, Any] | None,
    errors: list[str],
) -> dict[str, str]:
    """Merge expected SHA-256 maps from caller and supplement_record, strictly rejecting invalid or conflicting digests (F06)."""
    merged: dict[str, str] = {}
    sources: list[tuple[str, Any]] = []
    if evidence_digests is not None:
        if not isinstance(evidence_digests, dict):
            errors.append("EVIDENCE_DIGESTS_INVALID_TYPE: expected mapping")
        else:
            sources.append(("evidence_digests", evidence_digests))
    if supplement_record is not None and "evidence_sha256" in supplement_record:
        supp_map = supplement_record.get("evidence_sha256")
        if supp_map is not None:
            if not isinstance(supp_map, dict):
                errors.append("SUPPLEMENT_EVIDENCE_SHA256_INVALID_TYPE: expected mapping")
            else:
                sources.append(("supplement.evidence_sha256", supp_map))

    for src_name, raw_map in sources:
        for raw_path, raw_digest in raw_map.items():
            rel_path = str(raw_path).strip()
            if not rel_path:
                errors.append(f"EVIDENCE_DIGEST_EMPTY_PATH [{src_name}]")
                continue
            state, norm = classify_sha256(raw_digest)
            if state != "VALID" or norm is None:
                errors.append(
                    f"EVIDENCE_DIGEST_INVALID [{src_name}]: path='{rel_path}', state={state}, value={raw_digest!r}"
                )
                continue
            if rel_path in merged and merged[rel_path] != norm:
                errors.append(
                    f"EVIDENCE_DIGEST_CONFLICT: path='{rel_path}' has conflicting SHA-256 digests "
                    f"({merged[rel_path]} vs {norm} from {src_name})"
                )
                continue
            merged[rel_path] = norm

    return merged


def _verify_file_digest_if_indexed(
    rel_file_path: str,
    resolved_file: Path,
    expected_digests: dict[str, str],
) -> tuple[bool, str, str]:
    actual_sha = sha256_file(resolved_file)
    if not expected_digests or rel_file_path not in expected_digests:
        return False, actual_sha, f"MISSING_SHA256_MANIFEST_ENTRY: '{rel_file_path}'"
    expected_raw = expected_digests.get(rel_file_path)
    state, expected_sha = classify_sha256(expected_raw)
    if state != "VALID" or expected_sha is None:
        return False, actual_sha, f"INVALID_EXPECTED_SHA256 ({state}): '{rel_file_path}'"
    if actual_sha != expected_sha:
        return (
            False,
            actual_sha,
            f"SHA256_MISMATCH for '{rel_file_path}': expected {expected_sha}, actual {actual_sha}",
        )
    return True, actual_sha, "OK"


def _load_schema_validators(schema_path: Path = DEFAULT_SCHEMA_PATH):
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    root_validator = jsonschema.validators.validator_for(schema)(schema)
    strict_validator = root_validator.evolve(schema={"$ref": "#/$defs/effective_gate"})
    return root_validator, strict_validator


def merge_cross_repo_decoupling_evidence(
    *,
    evidence_root: Path,
    source_descriptors: list[dict[str, Any]],
    historical_evidence_status: str = "NOT_FOUND",
    retroactive_backfill_claimed: bool = False,
    merged_at: str | None = None,
) -> dict[str, Any]:
    """Read-only merge of independent per-repo decoupling evidence files (e.g. Hub 8 + AI-KB 2) into an append-only joint snapshot.

    Never modifies any original Hub or AI-KB source evidence file. Preserves each repo's own commit_sha,
    executed_at, source_repo, evidence_ref, and original SHA-256 digest.
    """
    errors: list[str] = []
    merged_cases: list[dict[str, Any]] = []
    seen_case_sources: dict[str, str] = {}
    recorded_sources: list[dict[str, Any]] = []

    if not isinstance(source_descriptors, list) or not source_descriptors:
        raise ValueError("source_descriptors must be a non-empty list")

    for idx, desc in enumerate(source_descriptors):
        if not isinstance(desc, dict):
            raise ValueError(f"source_descriptors[{idx}] must be a dict")
        eref = str(desc.get("evidence_ref") or "").strip()
        ok_p, resolved, rec_id, reason = resolve_controlled_evidence_path(evidence_root, eref)
        if not ok_p or resolved is None:
            raise ValueError(f"Invalid source evidence_ref '{eref}': {reason}")
        actual_sha = sha256_file(resolved)
        if "sha256" in desc and desc["sha256"] is not None:
            st, decl = classify_sha256(desc["sha256"])
            if st != "VALID" or decl != actual_sha:
                raise ValueError(f"SHA-256 mismatch for source '{eref}'")
        ok_r, payload, r_reason = _locate_record_in_evidence_file(resolved, rec_id)
        if not ok_r or payload is None:
            raise ValueError(f"Cannot read source '{eref}': {r_reason}")

        src_repo = str(desc.get("source_repo") or payload.get("source_repo") or "").strip()
        src_commit = str(desc.get("commit_sha") or payload.get("commit_sha") or "").strip()
        src_exec_at = str(desc.get("executed_at") or payload.get("executed_at") or "").strip()
        if not src_repo:
            raise ValueError(f"Missing source_repo for '{eref}'")
        if not COMMIT_SHA_RE.fullmatch(src_commit):
            raise ValueError(f"Invalid commit_sha for '{eref}': {src_commit!r}")
        if not _is_valid_iso8601_utc(src_exec_at):
            raise ValueError(f"Invalid executed_at for '{eref}': {src_exec_at!r}")

        cases = payload.get("cases")
        if not isinstance(cases, list):
            raise ValueError(f"Source '{eref}' missing cases list")

        case_ids_in_src: list[str] = []
        for item in cases:
            if not isinstance(item, dict):
                raise ValueError(f"Non-object case entry in '{eref}'")
            cid = str(item.get("case_id") or "").strip()
            if cid in seen_case_sources:
                raise ValueError(f"Duplicate case_id '{cid}' across sources ({seen_case_sources[cid]} vs {src_repo})")
            seen_case_sources[cid] = src_repo
            case_ids_in_src.append(cid)
            merged_entry = dict(item)
            merged_entry.setdefault("source_repo", src_repo)
            merged_entry.setdefault("commit_sha", src_commit)
            merged_entry.setdefault("executed_at", src_exec_at)
            merged_entry["source_evidence_ref"] = eref
            merged_cases.append(merged_entry)

        src_record: dict[str, Any] = {
            "source_repo": src_repo,
            "commit_sha": src_commit,
            "executed_at": src_exec_at,
            "evidence_ref": eref,
            "sha256": actual_sha,
            "case_ids": case_ids_in_src,
        }
        if isinstance(payload.get("runtime_config"), dict):
            src_record["runtime_config"] = dict(payload["runtime_config"])
        elif isinstance(desc.get("runtime_config"), dict):
            src_record["runtime_config"] = dict(desc["runtime_config"])
        if isinstance(desc.get("runtime_config_binding"), dict):
            src_record["runtime_config_binding"] = dict(desc["runtime_config_binding"])
        recorded_sources.append(src_record)

    merged_cases.sort(key=lambda c: str(c.get("case_id") or ""))
    eff_merged_at = merged_at or max(s["executed_at"] for s in recorded_sources)
    passed_cnt = sum(1 for c in merged_cases if evaluate_result_status_pair(c, "MERGE")[0])
    failed_cnt = len(merged_cases) - passed_cnt
    overall_verdict = "PASS" if (len(merged_cases) == 10 and passed_cnt == 10 and not errors) else "FAIL"

    joint_doc: dict[str, Any] = {
        "record_type": "CROSS_REPO_JOINT_DECOUPLING_EVIDENCE",
        "suite_id": "shared-infra-decoupling-t01-t10",
        "executed_at": eff_merged_at,
        "merged_at": eff_merged_at,
        "result": overall_verdict,
        "status": overall_verdict,
        "historical_evidence_status": historical_evidence_status,
        "retroactive_backfill_claimed": bool(retroactive_backfill_claimed),
        "sources": recorded_sources,
        "summary": {
            "total_cases": len(merged_cases),
            "tests_passed": passed_cnt,
            "tests_failed": failed_cnt,
            "tests_skipped": 0,
        },
        "cases": merged_cases,
    }
    return joint_doc


def _canonicalize_repo_owner(
    raw_repo: str,
    extra_aliases: dict[str, set[str]] | None = None,
) -> str:
    norm = str(raw_repo or "").strip().lower()
    if not norm:
        return ""
    for canonical, aliases in CONTROLLED_REPO_CANONICAL_ALIASES.items():
        if norm == canonical or norm in aliases:
            return canonical
    if extra_aliases:
        for canonical, aliases in extra_aliases.items():
            if norm == canonical or norm in aliases:
                return canonical
    return norm


def _resolve_controlled_case_ownership(
    *,
    suite_id: str,
    case_ownership_manifest: dict[str, Any] | None,
    rec: dict[str, Any],
    errors: list[str],
) -> tuple[str, dict[str, set[str]] | None, dict[str, set[str]], str]:
    """Resolve authoritative task-level case ownership mapping from controlled plan/registry (F08).

    NEVER trusts ownership mappings self-declared inside the evidence record under verification.
    Returns (status, allowed_owners_by_case, extra_aliases, mapping_source).
    """
    extra_aliases: dict[str, set[str]] = {}

    # Reject any attempt by the evidence under verification to self-declare its own expected ownership.
    self_decl_found = [k for k in SELF_DECLARED_OWNERSHIP_KEYS if k in rec]
    if self_decl_found:
        errors.append(
            f"CROSS_REPO_CASE_OWNERSHIP_SELF_DECLARATION_FORBIDDEN: evidence under verification "
            f"must not self-declare expected ownership keys {sorted(self_decl_found)}"
        )

    if case_ownership_manifest is not None:
        if not isinstance(case_ownership_manifest, dict):
            errors.append("CROSS_REPO_CASE_OWNERSHIP_UNVERIFIED: case_ownership_manifest must be an object")
            return "NOT_VERIFIABLE", None, extra_aliases, "UNVERIFIED"
        if case_ownership_manifest.get("self_declared") is True or str(
            case_ownership_manifest.get("manifest_source") or ""
        ).strip().upper() == "SELF_DECLARED":
            errors.append(
                "CROSS_REPO_CASE_OWNERSHIP_SELF_DECLARATION_FORBIDDEN: case_ownership_manifest cannot be self-declared"
            )
            return "BLOCK", None, extra_aliases, "UNVERIFIED"

        manifest_source = str(
            case_ownership_manifest.get("manifest_source")
            or case_ownership_manifest.get("controlled_plan_ref")
            or case_ownership_manifest.get("plan_id")
            or ""
        ).strip()
        if not manifest_source:
            errors.append(
                "CROSS_REPO_CASE_OWNERSHIP_UNVERIFIED: controlled case_ownership_manifest lacks manifest_source/controlled_plan_ref/plan_id"
            )
            return "NOT_VERIFIABLE", None, extra_aliases, "UNVERIFIED"

        manifest_suite = case_ownership_manifest.get("suite_id")
        if manifest_suite is not None and str(manifest_suite).strip() != suite_id:
            errors.append(
                f"CROSS_REPO_CASE_OWNERSHIP_UNVERIFIED: manifest suite_id={manifest_suite!r} != evidence suite_id={suite_id!r}"
            )
            return "NOT_VERIFIABLE", None, extra_aliases, "UNVERIFIED"

        raw_aliases = case_ownership_manifest.get("repo_aliases")
        if isinstance(raw_aliases, dict):
            for canonical_key, alias_list in raw_aliases.items():
                ck = str(canonical_key).strip().lower()
                if ck and isinstance(alias_list, list):
                    extra_aliases[ck] = {str(a).strip().lower() for a in alias_list if isinstance(a, str) and a.strip()}

        raw_map = case_ownership_manifest.get("case_owners")
        if not isinstance(raw_map, dict) or not raw_map:
            errors.append(
                "CROSS_REPO_CASE_OWNERSHIP_UNVERIFIED: controlled case_ownership_manifest missing non-empty case_owners mapping"
            )
            return "NOT_VERIFIABLE", None, extra_aliases, "UNVERIFIED"

        parsed_map: dict[str, set[str]] = {}
        for req_cid in REQUIRED_T_CASES:
            raw_owner = raw_map.get(req_cid)
            if isinstance(raw_owner, str) and raw_owner.strip():
                parsed_map[req_cid] = {_canonicalize_repo_owner(raw_owner, extra_aliases)}
            elif isinstance(raw_owner, list) and raw_owner:
                owners = {
                    _canonicalize_repo_owner(o, extra_aliases)
                    for o in raw_owner
                    if isinstance(o, str) and o.strip()
                }
                if owners:
                    parsed_map[req_cid] = owners
        missing_in_manifest = [cid for cid in REQUIRED_T_CASES if cid not in parsed_map]
        if missing_in_manifest:
            errors.append(
                f"CROSS_REPO_CASE_OWNERSHIP_UNVERIFIED: controlled case_ownership_manifest missing mappings for {missing_in_manifest}"
            )
            return "NOT_VERIFIABLE", None, extra_aliases, "UNVERIFIED"

        return "RESOLVED", parsed_map, extra_aliases, f"CONTROLLED_MANIFEST:{manifest_source}"

    # Fallback to verified built-in controlled suite registry (Std-030 verified Hub 8 + AI-KB 2 mapping)
    if suite_id in CONTROLLED_SUITE_CASE_OWNERSHIP:
        reg = CONTROLLED_SUITE_CASE_OWNERSHIP[suite_id]
        parsed_map = {cid: {owner} for cid, owner in reg.items()}
        return "RESOLVED", parsed_map, extra_aliases, "STD030_CONTROLLED_REGISTRY"

    errors.append(
        f"CROSS_REPO_CASE_OWNERSHIP_UNVERIFIED: no controlled case ownership mapping available for suite_id={suite_id!r}"
    )
    return "NOT_VERIFIABLE", None, extra_aliases, "UNVERIFIED"


def _verify_append_only_runtime_config_binding(
    *,
    source_label: str,
    src_commit: str,
    src_exec_at: str,
    src_dt: datetime,
    actual_src_sha: str,
    binding: Any,
    evidence_root: Path,
    expected_digests: dict[str, str],
    verified_files: dict[str, str],
    errors: list[str],
) -> dict[str, Any] | None:
    """Verify an append-only runtime_config binding for an immutable legacy source lacking embedded runtime_config (F08)."""
    if not isinstance(binding, dict):
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: runtime_config_binding must be an object"
        )
        return None

    if binding.get("backfilled_from_current_config") is not False:
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_BACKFILL_FORBIDDEN [{source_label}]: "
            "backfilled_from_current_config must explicitly be false"
        )
        return None
    if binding.get("retroactive_backfill_claimed") is True:
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_BACKFILL_FORBIDDEN [{source_label}]: retroactive_backfill_claimed must be false"
        )
        return None

    if str(binding.get("bound_source_commit_sha") or "").strip() != src_commit:
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: "
            f"bound_source_commit_sha={binding.get('bound_source_commit_sha')!r} != {src_commit!r}"
        )
        return None
    if str(binding.get("bound_source_executed_at") or "").strip() != str(src_exec_at).strip():
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: "
            f"bound_source_executed_at={binding.get('bound_source_executed_at')!r} != {src_exec_at!r}"
        )
        return None
    st_bsha, norm_bsha = classify_sha256(binding.get("bound_source_sha256"))
    if st_bsha != "VALID" or norm_bsha != actual_src_sha:
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: "
            f"bound_source_sha256 does not match immutable source SHA-256"
        )
        return None

    captured_at = binding.get("captured_at")
    cap_dt = _parse_iso8601_utc(captured_at)
    if cap_dt is None:
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: invalid or missing captured_at timestamp"
        )
        return None
    # Prevent retroactively backfilling a newer/current runtime configuration onto an older historical test run.
    if cap_dt > src_dt:
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_BACKFILL_FORBIDDEN [{source_label}]: "
            f"captured_at={captured_at!r} is later than original test executed_at={src_exec_at!r}; "
            "current configuration cannot be backfilled onto older test runs"
        )
        return None

    prov_ref = binding.get("provenance_ref")
    if not isinstance(prov_ref, str) or not prov_ref.strip():
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: "
            "append-only runtime_config binding requires controlled provenance_ref proving original execution environment"
        )
        return None

    ok_p, resolved_prov, prov_rec_id, prov_reason = resolve_controlled_evidence_path(evidence_root, prov_ref)
    if not ok_p or resolved_prov is None:
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: provenance_ref invalid ({prov_reason})"
        )
        return None

    rel_prov_file, _ = _split_evidence_ref(prov_ref)
    actual_prov_sha = sha256_file(resolved_prov)
    cand_digests: list[str] = []
    if binding.get("provenance_sha256") is not None:
        pst, pnorm = classify_sha256(binding.get("provenance_sha256"))
        if pst != "VALID" or pnorm is None:
            errors.append(
                f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: invalid provenance_sha256"
            )
            return None
        cand_digests.append(pnorm)
    if rel_prov_file in expected_digests:
        cand_digests.append(expected_digests[rel_prov_file])
    if not cand_digests:
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: "
            f"missing SHA-256 digest for provenance_ref '{rel_prov_file}'"
        )
        return None
    if len(set(cand_digests)) > 1 or cand_digests[0] != actual_prov_sha:
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: "
            f"provenance_ref SHA-256 mismatch or conflict for '{rel_prov_file}'"
        )
        return None
    verified_files[rel_prov_file] = actual_prov_sha

    ok_r, prov_payload, prov_r_reason = _locate_record_in_evidence_file(resolved_prov, prov_rec_id)
    if not ok_r or prov_payload is None:
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: cannot read provenance_ref ({prov_r_reason})"
        )
        return None

    prov_commit = prov_payload.get("commit_sha")
    if prov_commit is not None and str(prov_commit).strip() != src_commit:
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: "
            f"provenance_ref commit_sha={prov_commit!r} != source commit_sha={src_commit!r}"
        )
        return None

    prov_rt = prov_payload.get("runtime_config") if isinstance(prov_payload.get("runtime_config"), dict) else prov_payload
    bound_rt = binding.get("runtime_config") if isinstance(binding.get("runtime_config"), dict) else prov_rt
    if not isinstance(bound_rt, dict):
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: resolved runtime_config must be object"
        )
        return None
    # Verify declared bound_rt agrees with provenance file on every core field present in provenance file
    for fkey in REQUIRED_RUNTIME_CONFIG_FIELDS:
        if fkey in prov_rt and prov_rt[fkey] is not None and fkey in bound_rt and bound_rt[fkey] is not None:
            if str(prov_rt[fkey]).strip() != str(bound_rt[fkey]).strip():
                errors.append(
                    f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{source_label}]: "
                    f"field {fkey!r} in binding ({bound_rt[fkey]!r}) conflicts with provenance file ({prov_rt[fkey]!r})"
                )
                return None

    merged_rt = dict(prov_rt)
    merged_rt.update(bound_rt)
    return merged_rt


def _verify_runtime_config_compatibility(
    *,
    source_label: str,
    runtime_config: dict[str, Any],
    snapshot: dict[str, Any],
    evidence_root: Path,
    expected_digests: dict[str, str],
    verified_files: dict[str, str],
    errors: list[str],
) -> dict[str, Any]:
    """Validate mandatory runtime_config fields, controlled digests/refs, and anti-backfill/anti-fabrication rules (F08)."""
    summary: dict[str, Any] = {"valid": True, "config_epoch": None, "config_digest": None}

    if runtime_config.get("config_compatible") is False or runtime_config.get("incompatible_config_change") is True:
        errors.append(f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: marked incompatible")
        summary["valid"] = False
    if runtime_config.get("legacy_tunnel_active") is True:
        errors.append(f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: legacy_tunnel_active=true")
        summary["valid"] = False
    if runtime_config.get("backfilled_from_current_config") is True:
        errors.append(
            f"CROSS_REPO_RUNTIME_CONFIG_BACKFILL_FORBIDDEN [{source_label}]: backfilled_from_current_config=true"
        )
        summary["valid"] = False
    if runtime_config.get("fabricated_epoch") is True:
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: fabricated_epoch=true"
        )
        summary["valid"] = False

    bridge_mode = runtime_config.get("bridge_mode")
    if bridge_mode is not None and str(bridge_mode).strip().upper() in (
        "LEGACY_SSH_TUNNEL",
        "SSH_TUNNEL",
        "DEPRECATED_18317_18318_SSH",
    ):
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: forbidden bridge_mode={bridge_mode!r}"
        )
        summary["valid"] = False

    # All 5 core runtime_config fields are mandatory for cross-repo compatibility verification (R07 / F08)
    missing_fields = [
        k for k in REQUIRED_RUNTIME_CONFIG_FIELDS if k not in runtime_config or runtime_config.get(k) is None
    ]
    if missing_fields:
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: "
            f"missing mandatory runtime_config fields {missing_fields}"
        )
        summary["valid"] = False

    contract_ver = runtime_config.get("standards_contract_version")
    if contract_ver is not None and not re.fullmatch(
        r"^3\.(?:[2-9]|[1-9][0-9]+)\.[0-9]+$", str(contract_ver).strip().lstrip("v")
    ):
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: incompatible standards_contract_version={contract_ver!r}"
        )
        summary["valid"] = False

    cpa_ep = runtime_config.get("cloud_cpa_endpoint")
    if cpa_ep is not None and str(cpa_ep).strip().rstrip("/") != OFFICIAL_CLOUD_CPA_ENDPOINT:
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: cloud_cpa_endpoint={cpa_ep!r} != {OFFICIAL_CLOUD_CPA_ENDPOINT!r}"
        )
        summary["valid"] = False

    vault_ep = runtime_config.get("vault_endpoint")
    if vault_ep is not None and str(vault_ep).strip().rstrip("/") not in OFFICIAL_VAULT_ENDPOINTS:
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: vault_endpoint={vault_ep!r} invalid"
        )
        summary["valid"] = False

    snap_state = snapshot.get("ownership_state") if isinstance(snapshot, dict) else None
    src_state = runtime_config.get("ownership_state")
    if src_state is not None and str(src_state).strip() not in ("TRANSITION", "EFFECTIVE"):
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: invalid ownership_state={src_state!r}"
        )
        summary["valid"] = False
    elif snap_state == "EFFECTIVE" and src_state is not None and str(src_state).strip() not in ("TRANSITION", "EFFECTIVE"):
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: incompatible ownership_state={src_state!r}"
        )
        summary["valid"] = False

    raw_epoch = runtime_config.get("config_epoch")
    if raw_epoch is not None:
        epoch_val = str(raw_epoch).strip()
        if not epoch_val or epoch_val.lower() in FORBIDDEN_PLACEHOLDER_EPOCHS:
            errors.append(
                f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: invalid or placeholder config_epoch={raw_epoch!r}"
            )
            summary["valid"] = False
        else:
            summary["config_epoch"] = epoch_val

    # Validate optional config digest and controlled runtime_config_ref when provided
    raw_cfg_sha = runtime_config.get("runtime_config_sha256")
    if raw_cfg_sha is None:
        raw_cfg_sha = runtime_config.get("config_sha256")
    norm_cfg_sha: str | None = None
    if raw_cfg_sha is not None:
        cst, norm_cfg_sha = classify_sha256(raw_cfg_sha)
        if cst != "VALID" or norm_cfg_sha is None:
            errors.append(
                f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: invalid config_sha256={raw_cfg_sha!r}"
            )
            summary["valid"] = False
        else:
            summary["config_digest"] = norm_cfg_sha

    raw_cfg_ref = runtime_config.get("runtime_config_ref")
    if raw_cfg_ref is not None:
        if not isinstance(raw_cfg_ref, str) or not raw_cfg_ref.strip():
            errors.append(
                f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: empty runtime_config_ref"
            )
            summary["valid"] = False
        else:
            ok_p, resolved_cfg, _, cfg_reason = resolve_controlled_evidence_path(evidence_root, raw_cfg_ref)
            if not ok_p or resolved_cfg is None:
                errors.append(
                    f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: runtime_config_ref invalid ({cfg_reason})"
                )
                summary["valid"] = False
            else:
                rel_cfg_file, _ = _split_evidence_ref(raw_cfg_ref)
                actual_cfg_sha = sha256_file(resolved_cfg)
                if norm_cfg_sha is not None and actual_cfg_sha != norm_cfg_sha:
                    errors.append(
                        f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: "
                        f"runtime_config_ref SHA-256 mismatch (declared={norm_cfg_sha}, actual={actual_cfg_sha})"
                    )
                    summary["valid"] = False
                if rel_cfg_file in expected_digests and expected_digests[rel_cfg_file] != actual_cfg_sha:
                    errors.append(
                        f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: "
                        f"runtime_config_ref manifest SHA-256 conflict for '{rel_cfg_file}'"
                    )
                    summary["valid"] = False
                if norm_cfg_sha is None and rel_cfg_file not in expected_digests:
                    errors.append(
                        f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: "
                        f"runtime_config_ref '{rel_cfg_file}' lacks SHA-256 digest verification"
                    )
                    summary["valid"] = False
                else:
                    verified_files[rel_cfg_file] = actual_cfg_sha
                    summary["config_digest"] = actual_cfg_sha

    if summary["config_digest"] is None:
        core_view = {k: runtime_config.get(k) for k in REQUIRED_RUNTIME_CONFIG_FIELDS if k in runtime_config}
        summary["config_digest"] = canonical_json_sha256(core_view)

    return summary


def _verify_cross_source_epochs(
    *,
    source_epochs: dict[str, str],
    rec: dict[str, Any],
    evidence_root: Path,
    expected_digests: dict[str, str],
    verified_files: dict[str, str],
    errors: list[str],
) -> tuple[bool, dict[str, Any]]:
    """Verify config_epoch consistency across cross-repo sources or validate explicit verifiable compatibility window (F08)."""
    unique_epochs = sorted({ep for ep in source_epochs.values() if ep})
    info: dict[str, Any] = {
        "source_epochs": dict(source_epochs),
        "unique_epochs": unique_epochs,
        "compatibility_window_verified": False,
        "status": "VERIFIED",
    }
    if len(unique_epochs) <= 1:
        return True, info

    compat = rec.get("epoch_compatibility")
    if not isinstance(compat, dict):
        info["status"] = "BLOCK"
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG: conflicting config_epoch across sources {source_epochs} "
            "without verifiable epoch_compatibility scope"
        )
        return False, info

    if compat.get("auto_generated") is not False:
        info["status"] = "BLOCK"
        errors.append(
            "CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG: epoch_compatibility requires auto_generated=false"
        )
        return False, info
    if compat.get("breaking_config_changes") is not False:
        info["status"] = "BLOCK"
        errors.append(
            "CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG: epoch_compatibility requires breaking_config_changes=false"
        )
        return False, info
    basis = compat.get("compatibility_basis")
    if not isinstance(basis, str) or not basis.strip():
        info["status"] = "NOT_VERIFIABLE"
        errors.append(
            "CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG: epoch_compatibility missing non-empty compatibility_basis"
        )
        return False, info

    declared_epochs = compat.get("compatible_epochs")
    if not isinstance(declared_epochs, list) or not set(unique_epochs).issubset(
        {str(e).strip() for e in declared_epochs if isinstance(e, str) and e.strip()}
    ):
        info["status"] = "BLOCK"
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG: epoch_compatibility.compatible_epochs={declared_epochs!r} "
            f"does not cover observed epochs {unique_epochs}"
        )
        return False, info

    ev_ref = compat.get("evidence_ref")
    if not isinstance(ev_ref, str) or not ev_ref.strip():
        info["status"] = "NOT_VERIFIABLE"
        errors.append(
            "CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG: epoch_compatibility requires controlled evidence_ref"
        )
        return False, info

    ok_p, resolved_ev, ev_rec_id, ev_reason = resolve_controlled_evidence_path(evidence_root, ev_ref)
    if not ok_p or resolved_ev is None:
        info["status"] = "BLOCK"
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG: epoch_compatibility evidence_ref invalid ({ev_reason})"
        )
        return False, info

    rel_ev_file, _ = _split_evidence_ref(ev_ref)
    actual_ev_sha = sha256_file(resolved_ev)
    cand_digests: list[str] = []
    if compat.get("evidence_sha256") is not None:
        est, enorm = classify_sha256(compat.get("evidence_sha256"))
        if est != "VALID" or enorm is None:
            info["status"] = "BLOCK"
            errors.append("CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG: invalid epoch_compatibility.evidence_sha256")
            return False, info
        cand_digests.append(enorm)
    if rel_ev_file in expected_digests:
        cand_digests.append(expected_digests[rel_ev_file])
    if not cand_digests or len(set(cand_digests)) > 1 or cand_digests[0] != actual_ev_sha:
        info["status"] = "BLOCK"
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG: epoch_compatibility evidence_ref '{rel_ev_file}' SHA-256 missing or mismatched"
        )
        return False, info

    ok_r, ev_payload, ev_r_reason = _locate_record_in_evidence_file(resolved_ev, ev_rec_id)
    if not ok_r or ev_payload is None:
        info["status"] = "BLOCK"
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG: cannot read epoch_compatibility evidence ({ev_r_reason})"
        )
        return False, info

    file_epochs = ev_payload.get("compatible_epochs")
    if (
        ev_payload.get("breaking_config_changes") is not False
        or not isinstance(file_epochs, list)
        or not set(unique_epochs).issubset({str(e).strip() for e in file_epochs if isinstance(e, str) and e.strip()})
    ):
        info["status"] = "BLOCK"
        errors.append(
            "CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG: epoch_compatibility evidence file does not confirm non-breaking compatibility for observed epochs"
        )
        return False, info

    verified_files[rel_ev_file] = actual_ev_sha
    info["compatibility_window_verified"] = True
    info["compatibility_basis"] = basis.strip()
    info["evidence_ref"] = ev_ref
    return True, info


def _verify_single_case_entry(
    entry: dict[str, Any],
    *,
    expected_cid: str,
    default_executed_at: Any,
    expected_source_repo: str | None,
    expected_commit_sha: str | None,
    errors: list[str],
) -> tuple[bool, str | None]:
    """Validate one unique T01-T10 case entry including F05 result/status consistency and controlled retry history."""
    ok_verdict, verdict, v_errs = evaluate_result_status_pair(entry, f"DECOUPLING_CASE[{expected_cid}]")
    errors.extend(v_errs)

    test_id = entry.get("test_id")
    if not isinstance(test_id, str) or not test_id.strip():
        errors.append(f"DECOUPLING_CASE_MISSING_TEST_ID: {expected_cid}")

    if "executed_at" in entry:
        if not _is_valid_iso8601_utc(entry.get("executed_at")):
            errors.append(f"DECOUPLING_CASE_INVALID_TIMESTAMP: {expected_cid}")
    elif not _is_valid_iso8601_utc(default_executed_at):
        errors.append(f"DECOUPLING_CASE_INVALID_TIMESTAMP: {expected_cid}")

    if "source_repo" in entry:
        c_repo = entry.get("source_repo")
        if not isinstance(c_repo, str) or not c_repo.strip():
            errors.append(f"DECOUPLING_CASE_INVALID_SOURCE_REPO: {expected_cid}")
        elif expected_source_repo and c_repo.strip() != expected_source_repo:
            errors.append(
                f"DECOUPLING_CASE_SOURCE_MISMATCH: {expected_cid} declares source_repo={c_repo!r} != expected {expected_source_repo!r}"
            )

    if "commit_sha" in entry:
        c_sha = entry.get("commit_sha")
        if not isinstance(c_sha, str) or not COMMIT_SHA_RE.fullmatch(c_sha.strip()):
            errors.append(f"DECOUPLING_CASE_INVALID_COMMIT_SHA: {expected_cid}")
        elif expected_commit_sha and c_sha.strip() != expected_commit_sha:
            errors.append(
                f"DECOUPLING_CASE_COMMIT_MISMATCH: {expected_cid} declares commit_sha={c_sha!r} != expected {expected_commit_sha!r}"
            )

    # Controlled retry history (optional `attempts` list inside one unique case entry)
    if "attempts" in entry:
        attempts = entry.get("attempts")
        retry_policy = entry.get("retry_policy", "LATEST_ATTEMPT_AUTHORITATIVE")
        if retry_policy != "LATEST_ATTEMPT_AUTHORITATIVE":
            errors.append(f"DECOUPLING_RETRY_UNSUPPORTED_POLICY [{expected_cid}]: {retry_policy!r}")
        if not isinstance(attempts, list) or len(attempts) == 0:
            errors.append(f"DECOUPLING_RETRY_INVALID_ATTEMPTS [{expected_cid}]: must be non-empty list")
        else:
            prev_dt: datetime | None = None
            last_verdict: str | None = None
            last_exec_at: Any = None
            for idx, att in enumerate(attempts, start=1):
                if not isinstance(att, dict):
                    errors.append(f"DECOUPLING_RETRY_ATTEMPT_NOT_OBJECT [{expected_cid}#{idx}]")
                    continue
                att_num = att.get("attempt")
                if not isinstance(att_num, int) or isinstance(att_num, bool) or att_num != idx:
                    errors.append(
                        f"DECOUPLING_RETRY_INVALID_ATTEMPT_NUMBER [{expected_cid}#{idx}]: expected {idx}, got {att_num!r}"
                    )
                if not isinstance(att.get("test_id"), str) or not att["test_id"].strip():
                    errors.append(f"DECOUPLING_RETRY_MISSING_TEST_ID [{expected_cid}#{idx}]")
                cur_dt = _parse_iso8601_utc(att.get("executed_at"))
                if cur_dt is None:
                    errors.append(f"DECOUPLING_RETRY_INVALID_TIMESTAMP [{expected_cid}#{idx}]")
                else:
                    if prev_dt is not None and cur_dt < prev_dt:
                        errors.append(f"DECOUPLING_RETRY_NON_MONOTONIC_TIMESTAMP [{expected_cid}#{idx}]")
                    prev_dt = cur_dt
                    last_exec_at = att.get("executed_at")

                # Validate internal result/status consistency of each attempt (earlier attempts may be FAIL/BLOCK/SKIPPED)
                att_ok, att_verdict, att_errs = evaluate_result_status_pair(
                    att, f"DECOUPLING_RETRY_ATTEMPT[{expected_cid}#{idx}]"
                )
                # Keep structural/conflict errors; non-PASS on earlier attempts is allowed as historical attempt record
                for ae in att_errs:
                    if "_NOT_PASS:" not in ae:
                        errors.append(ae)
                last_verdict = att_verdict

            if last_verdict is not None and verdict is not None and last_verdict != verdict:
                errors.append(
                    f"DECOUPLING_RETRY_FINAL_CONTRADICTION [{expected_cid}]: "
                    f"latest attempt verdict={last_verdict!r} != declared case verdict={verdict!r}"
                )
            if last_exec_at is not None and "executed_at" in entry and entry.get("executed_at") != last_exec_at:
                errors.append(
                    f"DECOUPLING_RETRY_TIMESTAMP_MISMATCH [{expected_cid}]: "
                    f"case executed_at={entry.get('executed_at')!r} != latest attempt executed_at={last_exec_at!r}"
                )

    return ok_verdict, verdict


def _verify_decoupling_evidence_record(
    rec: dict[str, Any],
    *,
    snapshot: dict[str, Any],
    evidence_root: Path,
    expected_digests: dict[str, str],
    verified_files: dict[str, str],
    errors: list[str],
    case_ownership_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate single-source OR cross-repo append-only joint (e.g. 8+2) T01-T10 decoupling evidence."""
    ok_suite, _, suite_errs = evaluate_result_status_pair(rec, "DECOUPLING_SUITE")
    errors.extend(suite_errs)

    if not _is_valid_iso8601_utc(rec.get("executed_at")):
        errors.append("DECOUPLING_RECORD_INVALID_EXECUTED_AT")
    if rec.get("suite_id") != "shared-infra-decoupling-t01-t10":
        errors.append(f"DECOUPLING_RECORD_SUITE_MISMATCH: {rec.get('suite_id')!r}")

    if rec.get("retroactive_backfill_claimed") is True:
        errors.append("DECOUPLING_RETROACTIVE_BACKFILL_FORBIDDEN")

    suite_source_repo: str | None = None
    if "source_repo" in rec and rec["source_repo"] is not None:
        if not isinstance(rec["source_repo"], str) or not rec["source_repo"].strip():
            errors.append("DECOUPLING_RECORD_INVALID_SOURCE_REPO")
        else:
            suite_source_repo = rec["source_repo"].strip()

    suite_commit_sha: str | None = None
    if "commit_sha" in rec and rec["commit_sha"] is not None:
        if not isinstance(rec["commit_sha"], str) or not COMMIT_SHA_RE.fullmatch(rec["commit_sha"].strip()):
            errors.append("DECOUPLING_RECORD_INVALID_COMMIT_SHA")
        else:
            suite_commit_sha = rec["commit_sha"].strip()

    # Branch A: Cross-Repo Append-Only Joint Evidence (e.g. Hub 8 + AI-KB 2)
    is_joint = rec.get("record_type") == "CROSS_REPO_JOINT_DECOUPLING_EVIDENCE" or "sources" in rec
    if is_joint:
        return _verify_cross_repo_joint_decoupling(
            rec=rec,
            snapshot=snapshot,
            evidence_root=evidence_root,
            expected_digests=expected_digests,
            verified_files=verified_files,
            errors=errors,
            case_ownership_manifest=case_ownership_manifest,
        )

    # Branch B: Single-source T01-T10 evidence record
    cases = rec.get("cases")
    if not isinstance(cases, list):
        errors.append("DECOUPLING_RECORD_CASES_INVALID: expected list of T01-T10 case entries")
        return {"mode": "SINGLE_SOURCE", "cases_verified": 0}

    grouped: dict[str, list[dict[str, Any]]] = {}
    for idx, item in enumerate(cases):
        if not isinstance(item, dict):
            errors.append(f"DECOUPLING_CASE_NOT_OBJECT: index={idx}")
            continue
        cid = item.get("case_id")
        if not isinstance(cid, str) or not cid.strip():
            errors.append(f"DECOUPLING_CASE_INVALID_ID: index={idx}")
            continue
        cid_clean = cid.strip()
        if cid_clean not in REQUIRED_T_CASE_SET:
            errors.append(f"DECOUPLING_CASE_UNKNOWN_ID: {cid_clean!r}")
            continue
        grouped.setdefault(cid_clean, []).append(item)

    passed_count = 0
    failed_count = 0
    skipped_count = 0
    for req_id in REQUIRED_T_CASES:
        entries = grouped.get(req_id, [])
        if not entries:
            errors.append(f"DECOUPLING_CASE_MISSING: {req_id}")
            continue
        if len(entries) > 1:
            verdicts = [f"(result={e.get('result')!r}, status={e.get('status')!r})" for e in entries]
            errors.append(
                f"DECOUPLING_DUPLICATE_CASE_ID: {req_id} appeared {len(entries)} times {verdicts}; silent overwrite forbidden"
            )
            # Still validate each entry so any hidden failures are reported
            for dup_entry in entries:
                _verify_single_case_entry(
                    dup_entry,
                    expected_cid=req_id,
                    default_executed_at=rec.get("executed_at"),
                    expected_source_repo=suite_source_repo,
                    expected_commit_sha=suite_commit_sha,
                    errors=errors,
                )
            continue
        ok_c, v_c = _verify_single_case_entry(
            entries[0],
            expected_cid=req_id,
            default_executed_at=rec.get("executed_at"),
            expected_source_repo=suite_source_repo,
            expected_commit_sha=suite_commit_sha,
            errors=errors,
        )
        if ok_c:
            passed_count += 1
        elif v_c == "SKIPPED":
            skipped_count += 1
        else:
            failed_count += 1

    # Verify optional summary counts inside record if declared
    summary_obj = rec.get("summary") if isinstance(rec.get("summary"), dict) else rec
    for count_key, actual_val in (
        ("tests_passed", passed_count),
        ("tests_failed", failed_count),
        ("tests_skipped", skipped_count),
        ("total_cases", len(cases)),
    ):
        if count_key in summary_obj and summary_obj[count_key] is not None:
            declared_val = summary_obj[count_key]
            if not _is_strict_non_negative_int(declared_val) or declared_val != actual_val:
                errors.append(
                    f"DECOUPLING_SUMMARY_MISMATCH: {count_key} declared={declared_val!r} != actual={actual_val}"
                )

    return {
        "mode": "SINGLE_SOURCE",
        "suite_passed": ok_suite,
        "cases_verified": passed_count,
        "historical_evidence_status": rec.get("historical_evidence_status", "UNSPECIFIED"),
        "current_reverification_status": "PASS" if passed_count == 10 and not errors else "FAIL",
    }


def _verify_cross_repo_joint_decoupling(
    *,
    rec: dict[str, Any],
    snapshot: dict[str, Any],
    evidence_root: Path,
    expected_digests: dict[str, str],
    verified_files: dict[str, str],
    errors: list[str],
    case_ownership_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify append-only cross-repo joint T01-T10 evidence (e.g. Hub 8 + AI-KB 2) with F08 case ownership and runtime_config checks."""
    sources = rec.get("sources")
    hist_status = str(rec.get("historical_evidence_status") or "UNSPECIFIED").strip()
    suite_id = str(rec.get("suite_id") or "").strip()
    details: dict[str, Any] = {
        "mode": "CROSS_REPO_JOINT",
        "historical_evidence_status": hist_status,
        "current_reverification_status": "FAIL",
        "sources": [],
        "merged_case_sources": {},
        "case_ownership_verification": {
            "status": "NOT_VERIFIABLE",
            "mapping_source": "UNVERIFIED",
            "mismatches": [],
        },
        "runtime_config_verification": {
            "status": "NOT_VERIFIABLE",
            "source_digests": {},
            "epoch_check": {},
        },
        "applicability_scope": {},
    }

    own_status, allowed_owners_by_case, extra_aliases, mapping_source = _resolve_controlled_case_ownership(
        suite_id=suite_id,
        case_ownership_manifest=case_ownership_manifest,
        rec=rec,
        errors=errors,
    )
    details["case_ownership_verification"]["mapping_source"] = mapping_source
    details["case_ownership_verification"]["status"] = own_status

    if not isinstance(sources, list) or len(sources) == 0:
        errors.append("CROSS_REPO_JOINT_SOURCES_MISSING: 'sources' must be a non-empty list")
        return details

    merged_cases_by_id: dict[str, tuple[str, dict[str, Any], str | None]] = {}
    source_epochs: dict[str, str] = {}
    source_cfg_digests: dict[str, str] = {}
    source_timestamps: list[datetime] = []
    source_scope_rows: list[dict[str, Any]] = []
    ownership_mismatches: list[dict[str, Any]] = []
    any_rt_missing = False
    any_rt_invalid = False

    for idx, src_desc in enumerate(sources):
        src_tag = f"source[{idx}]"
        if not isinstance(src_desc, dict):
            errors.append(f"CROSS_REPO_SOURCE_NOT_OBJECT: {src_tag}")
            continue

        src_repo = src_desc.get("source_repo")
        src_commit = src_desc.get("commit_sha")
        src_exec_at = src_desc.get("executed_at")
        src_ref = src_desc.get("evidence_ref")
        src_sha_raw = src_desc.get("sha256")

        if not isinstance(src_repo, str) or not src_repo.strip():
            errors.append(f"CROSS_REPO_SOURCE_MISSING_REPO: {src_tag}")
            continue
        src_repo = src_repo.strip()
        src_tag = src_repo

        if not isinstance(src_commit, str) or not COMMIT_SHA_RE.fullmatch(src_commit.strip()):
            errors.append(f"CROSS_REPO_SOURCE_INVALID_COMMIT_SHA [{src_tag}]: {src_commit!r}")
            continue
        src_commit = src_commit.strip()

        src_dt = _parse_iso8601_utc(src_exec_at)
        if src_dt is None:
            errors.append(f"CROSS_REPO_SOURCE_INVALID_EXECUTED_AT [{src_tag}]: {src_exec_at!r}")
            continue
        source_timestamps.append(src_dt)

        if not isinstance(src_ref, str) or not src_ref.strip():
            errors.append(f"CROSS_REPO_SOURCE_MISSING_EVIDENCE_REF [{src_tag}]")
            continue

        ok_p, resolved_src, src_rec_id, path_reason = resolve_controlled_evidence_path(evidence_root, src_ref)
        if not ok_p or resolved_src is None:
            errors.append(f"CROSS_REPO_SOURCE_PATH_INVALID [{src_tag}]: {path_reason}")
            continue

        rel_src_file, _ = _split_evidence_ref(src_ref)
        actual_src_sha = sha256_file(resolved_src)
        sha_state, decl_src_sha = classify_sha256(src_sha_raw)
        if sha_state != "VALID" or decl_src_sha is None:
            errors.append(f"CROSS_REPO_SOURCE_INVALID_SHA256 [{src_tag}]: state={sha_state}, value={src_sha_raw!r}")
        elif actual_src_sha != decl_src_sha:
            errors.append(
                f"CROSS_REPO_SOURCE_SHA256_MISMATCH [{src_tag}]: declared={decl_src_sha}, actual={actual_src_sha}"
            )
        else:
            verified_files[rel_src_file] = actual_src_sha

        # Cross-check against expected_digests if indexed there (reject conflict!)
        if rel_src_file in expected_digests and expected_digests[rel_src_file] != actual_src_sha:
            errors.append(
                f"CROSS_REPO_SOURCE_MANIFEST_SHA256_CONFLICT [{src_tag}]: "
                f"manifest={expected_digests[rel_src_file]}, actual={actual_src_sha}"
            )
        elif rel_src_file in expected_digests and decl_src_sha and expected_digests[rel_src_file] != decl_src_sha:
            errors.append(
                f"CROSS_REPO_SOURCE_DIGEST_CONFLICT [{src_tag}]: "
                f"manifest={expected_digests[rel_src_file]}, source_descriptor={decl_src_sha}"
            )

        ok_rec, src_payload, rec_reason = _locate_record_in_evidence_file(resolved_src, src_rec_id)
        if not ok_rec or src_payload is None:
            errors.append(f"CROSS_REPO_SOURCE_CONTENT_INVALID [{src_tag}]: {rec_reason}")
            continue

        # Validate source file identity matches source descriptor
        file_repo = src_payload.get("source_repo")
        if not isinstance(file_repo, str) or file_repo.strip() != src_repo:
            errors.append(
                f"CROSS_REPO_SOURCE_REPO_MISMATCH [{src_tag}]: descriptor={src_repo!r} != file={file_repo!r}"
            )
        file_commit = src_payload.get("commit_sha")
        if not isinstance(file_commit, str) or file_commit.strip() != src_commit:
            errors.append(
                f"CROSS_REPO_SOURCE_COMMIT_MISMATCH [{src_tag}]: descriptor={src_commit!r} != file={file_commit!r}"
            )
        file_exec_at = src_payload.get("executed_at")
        if not _is_valid_iso8601_utc(file_exec_at) or str(file_exec_at).strip() != str(src_exec_at).strip():
            errors.append(
                f"CROSS_REPO_SOURCE_TIMESTAMP_MISMATCH [{src_tag}]: descriptor={src_exec_at!r} != file={file_exec_at!r}"
            )

        _, _, src_v_errs = evaluate_result_status_pair(src_payload, f"CROSS_REPO_SOURCE[{src_tag}]")
        errors.extend(src_v_errs)

        # F08 / R07: Mandatory runtime configuration compatibility verification (never silently skipped!)
        file_rt = src_payload.get("runtime_config")
        desc_rt = src_desc.get("runtime_config")
        desc_binding = src_desc.get("runtime_config_binding")
        resolved_rt_cfg: dict[str, Any] | None = None
        rt_source_mode = "MISSING"

        if file_rt is not None:
            if not isinstance(file_rt, dict):
                errors.append(f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{src_tag}]: runtime_config must be object")
                any_rt_invalid = True
            else:
                if desc_rt is not None and isinstance(desc_rt, dict):
                    for ck in REQUIRED_RUNTIME_CONFIG_FIELDS:
                        if ck in file_rt and ck in desc_rt and str(file_rt[ck]).strip() != str(desc_rt[ck]).strip():
                            errors.append(
                                f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{src_tag}]: "
                                f"descriptor runtime_config.{ck}={desc_rt[ck]!r} conflicts with immutable source file {file_rt[ck]!r}"
                            )
                            any_rt_invalid = True
                resolved_rt_cfg = file_rt
                rt_source_mode = "EMBEDDED_IN_SOURCE"
        elif desc_binding is not None:
            resolved_rt_cfg = _verify_append_only_runtime_config_binding(
                source_label=src_tag,
                src_commit=src_commit,
                src_exec_at=str(src_exec_at),
                src_dt=src_dt,
                actual_src_sha=actual_src_sha,
                binding=desc_binding,
                evidence_root=evidence_root,
                expected_digests=expected_digests,
                verified_files=verified_files,
                errors=errors,
            )
            rt_source_mode = "APPEND_ONLY_PROVENANCE_BINDING"
            if resolved_rt_cfg is None:
                any_rt_invalid = True
        elif desc_rt is not None:
            # Bare runtime_config injected only in joint descriptor without execution-environment provenance binding is rejected
            errors.append(
                f"CROSS_REPO_RUNTIME_CONFIG_UNPROVEN_BINDING [{src_tag}]: "
                "immutable source file lacks runtime_config; append-only runtime_config_binding with original execution provenance_ref is required (bare backfill forbidden)"
            )
            any_rt_invalid = True
            rt_source_mode = "UNPROVEN_DESCRIPTOR_ONLY"
        else:
            errors.append(
                f"CROSS_REPO_RUNTIME_CONFIG_MISSING [{src_tag}]: "
                "formal cross-repo joint evidence requires verifiable runtime_config (cannot silently skip compatibility check)"
            )
            any_rt_missing = True

        if resolved_rt_cfg is not None:
            rt_summary = _verify_runtime_config_compatibility(
                source_label=src_tag,
                runtime_config=resolved_rt_cfg,
                snapshot=snapshot,
                evidence_root=evidence_root,
                expected_digests=expected_digests,
                verified_files=verified_files,
                errors=errors,
            )
            if not rt_summary["valid"]:
                any_rt_invalid = True
            if rt_summary.get("config_epoch"):
                source_epochs[src_tag] = rt_summary["config_epoch"]
            if rt_summary.get("config_digest"):
                source_cfg_digests[src_tag] = rt_summary["config_digest"]

        src_cases = src_payload.get("cases")
        if not isinstance(src_cases, list) or len(src_cases) == 0:
            errors.append(f"CROSS_REPO_SOURCE_CASES_EMPTY [{src_tag}]")
            continue

        actual_owner_canonical = _canonicalize_repo_owner(src_repo, extra_aliases)
        seen_in_this_source: set[str] = set()
        for c_idx, c_item in enumerate(src_cases):
            if not isinstance(c_item, dict):
                errors.append(f"CROSS_REPO_CASE_NOT_OBJECT [{src_tag}#{c_idx}]")
                continue
            cid = c_item.get("case_id")
            if not isinstance(cid, str) or cid.strip() not in REQUIRED_T_CASE_SET:
                errors.append(f"CROSS_REPO_CASE_INVALID_ID [{src_tag}#{c_idx}]: {cid!r}")
                continue
            cid = cid.strip()

            ok_c, v_c = _verify_single_case_entry(
                c_item,
                expected_cid=cid,
                default_executed_at=file_exec_at,
                expected_source_repo=src_repo,
                expected_commit_sha=src_commit,
                errors=errors,
            )

            if cid in seen_in_this_source:
                errors.append(f"CROSS_REPO_DUPLICATE_CASE_IN_SOURCE [{src_tag}]: duplicate {cid}")
                continue
            seen_in_this_source.add(cid)

            # F08 / R06: Task-level controlled case ownership verification
            if allowed_owners_by_case is not None:
                allowed_owners = allowed_owners_by_case.get(cid, set())
                if actual_owner_canonical not in allowed_owners:
                    mismatch_rec = {
                        "case_id": cid,
                        "actual_source_repo": src_repo,
                        "actual_canonical_owner": actual_owner_canonical,
                        "expected_canonical_owners": sorted(allowed_owners),
                    }
                    ownership_mismatches.append(mismatch_rec)
                    errors.append(
                        f"CROSS_REPO_CASE_OWNERSHIP_MISMATCH: case {cid} reported by {src_repo!r} "
                        f"(canonical={actual_owner_canonical!r}), expected controlled owner in {sorted(allowed_owners)!r}"
                    )

            if cid in merged_cases_by_id:
                prev_repo, _, prev_verdict = merged_cases_by_id[cid]
                if prev_verdict != v_c:
                    errors.append(
                        f"CROSS_REPO_CONFLICTING_CASE_RESULT: {cid} has contradictory results across repos "
                        f"({prev_repo}={prev_verdict!r} vs {src_repo}={v_c!r})"
                    )
                else:
                    errors.append(
                        f"CROSS_REPO_DUPLICATE_CASE_ACROSS_SOURCES: {cid} reported by both {prev_repo!r} and {src_repo!r}"
                    )
                continue

            merged_cases_by_id[cid] = (src_repo, c_item, v_c)
            details["merged_case_sources"][cid] = {
                "source_repo": src_repo,
                "canonical_owner": actual_owner_canonical,
                "commit_sha": src_commit,
                "executed_at": c_item.get("executed_at") or file_exec_at,
                "verdict": v_c,
                "evidence_ref": src_ref,
            }

        source_scope_rows.append(
            {
                "source_repo": src_repo,
                "canonical_owner": actual_owner_canonical,
                "commit_sha": src_commit,
                "executed_at": src_exec_at,
                "evidence_ref": src_ref,
                "sha256": actual_src_sha,
                "case_count": len(seen_in_this_source),
                "runtime_config_mode": rt_source_mode,
                "runtime_config": resolved_rt_cfg if isinstance(resolved_rt_cfg, dict) else None,
                "runtime_config_digest": source_cfg_digests.get(src_tag),
            }
        )

    # Cross-source config_epoch compatibility verification (F08)
    epochs_ok, epoch_info = _verify_cross_source_epochs(
        source_epochs=source_epochs,
        rec=rec,
        evidence_root=evidence_root,
        expected_digests=expected_digests,
        verified_files=verified_files,
        errors=errors,
    )
    details["runtime_config_verification"]["source_digests"] = source_cfg_digests
    details["runtime_config_verification"]["epoch_check"] = epoch_info
    if any_rt_invalid or not epochs_ok:
        details["runtime_config_verification"]["status"] = "FAIL"
    elif any_rt_missing or len(source_epochs) < len(sources):
        details["runtime_config_verification"]["status"] = "NOT_VERIFIABLE"
    else:
        details["runtime_config_verification"]["status"] = "VERIFIED"

    details["case_ownership_verification"]["mismatches"] = ownership_mismatches
    if ownership_mismatches or any("SELF_DECLARATION_FORBIDDEN" in e for e in errors):
        details["case_ownership_verification"]["status"] = "BLOCK"
    elif own_status == "RESOLVED" and len(merged_cases_by_id) == 10:
        details["case_ownership_verification"]["status"] = "VERIFIED"
    elif own_status == "RESOLVED":
        details["case_ownership_verification"]["status"] = "INCOMPLETE"

    # Verify all T01-T10 are present after cross-repo aggregation
    for req_id in REQUIRED_T_CASES:
        if req_id not in merged_cases_by_id:
            errors.append(f"DECOUPLING_CASE_MISSING: {req_id}")

    # Also cross-check optional top-level merged `cases` array if included in the joint file
    if "cases" in rec and rec["cases"] is not None:
        top_cases = rec["cases"]
        if not isinstance(top_cases, list):
            errors.append("CROSS_REPO_JOINT_TOP_CASES_INVALID")
        else:
            seen_top: set[str] = set()
            for item in top_cases:
                if not isinstance(item, dict):
                    errors.append("CROSS_REPO_JOINT_TOP_CASE_NOT_OBJECT")
                    continue
                cid = str(item.get("case_id") or "").strip()
                if cid in seen_top:
                    errors.append(f"DECOUPLING_DUPLICATE_CASE_ID: {cid} duplicated in joint cases array")
                    continue
                seen_top.add(cid)
                if cid in merged_cases_by_id:
                    src_repo_orig, orig_entry, orig_v = merged_cases_by_id[cid]
                    _, top_v, top_errs = evaluate_result_status_pair(item, f"CROSS_REPO_JOINT_TOP[{cid}]")
                    errors.extend(top_errs)
                    if top_v != orig_v:
                        errors.append(
                            f"CROSS_REPO_JOINT_SUMMARY_CONTRADICTION: {cid} top-level={top_v!r} != source({src_repo_orig})={orig_v!r}"
                        )
                    if item.get("source_repo") and str(item.get("source_repo")).strip() != src_repo_orig:
                        errors.append(
                            f"CROSS_REPO_JOINT_SOURCE_CONTRADICTION: {cid} top-level source={item.get('source_repo')!r} != {src_repo_orig!r}"
                        )

    details["sources"] = source_scope_rows
    time_span_seconds = (
        int((max(source_timestamps) - min(source_timestamps)).total_seconds())
        if len(source_timestamps) >= 2
        else 0
    )
    details["applicability_scope"] = {
        "distinct_repos": sorted({row["source_repo"] for row in source_scope_rows}),
        "distinct_commits": {row["source_repo"]: row["commit_sha"] for row in source_scope_rows},
        "time_span_seconds": time_span_seconds,
        "shared_config_epochs": source_epochs,
        "epoch_compatibility_verified": epoch_info.get("compatibility_window_verified", False),
        "runtime_config_digests": source_cfg_digests,
        "case_ownership_mapping_source": mapping_source,
        "historical_evidence_status": hist_status,
        "retroactive_backfill_claimed": False,
    }
    details["current_reverification_status"] = (
        "PASS"
        if len(merged_cases_by_id) == 10
        and all(v == "PASS" for _, _, v in merged_cases_by_id.values())
        and details["case_ownership_verification"]["status"] == "VERIFIED"
        and details["runtime_config_verification"]["status"] == "VERIFIED"
        and not errors
        else "FAIL"
    )
    return details


def _parse_component_invariants_strict(
    *,
    expected_component: str,
    rec: dict[str, Any],
    current_rel_file: str,
    evidence_root: Path,
    expected_digests: dict[str, str],
    verified_files: dict[str, str],
    errors: list[str],
    context_tag: str,
) -> tuple[set[str], set[str], list[str], bool]:
    """Strictly parse component checked_invariants and structured invariant_proofs without substring matching (F09).

    Returns (verified_canonical_ids, reachability_only_tokens, rejected_tokens, had_failure).
    """
    alias_map = COMPONENT_POSITIVE_INVARIANT_ALIASES.get(expected_component, {})
    reach_tokens = COMPONENT_REACHABILITY_ONLY_TOKENS.get(expected_component, frozenset())
    verified_ids: set[str] = set()
    observed_reach_only: set[str] = set()
    rejected_tokens: list[str] = []
    had_failure = False

    def _validate_structured_proof(proof: dict[str, Any], idx_label: str) -> None:
        nonlocal had_failure
        raw_id = proof.get("invariant_id")
        if not isinstance(raw_id, str) or not raw_id.strip():
            errors.append(f"SMOKE_INVARIANT_PROOF_MISSING_ID [{context_tag}#{idx_label}]")
            had_failure = True
            return
        tok_low = raw_id.strip().lower()
        canonical = alias_map.get(tok_low)
        if canonical is None:
            if any(tok_low.endswith(suf) for suf in NEGATIVE_INVARIANT_SUFFIXES):
                errors.append(
                    f"SMOKE_NEGATIVE_INVARIANT_TOKEN [{context_tag}#{idx_label}]: negative invariant_id={raw_id!r}"
                )
            else:
                errors.append(
                    f"SMOKE_UNKNOWN_INVARIANT [{context_tag}#{idx_label}]: unrecognized invariant_id={raw_id!r}"
                )
            rejected_tokens.append(raw_id)
            had_failure = True
            return

        # Result / status consistency check
        ok_p_res, p_verdict, p_errs = evaluate_result_status_pair(
            proof, f"SMOKE_INVARIANT_PROOF[{context_tag}:{canonical}]"
        )
        if not ok_p_res:
            errors.extend(p_errs)
            had_failure = True
            return

        if not _is_valid_iso8601_utc(proof.get("verified_at")):
            errors.append(f"SMOKE_INVARIANT_PROOF_INVALID_VERIFIED_AT [{context_tag}:{canonical}]")
            had_failure = True
            return

        src_commit = proof.get("source_commit")
        if not isinstance(src_commit, str) or not COMMIT_SHA_RE.fullmatch(src_commit.strip()):
            errors.append(
                f"SMOKE_INVARIANT_PROOF_INVALID_SOURCE_COMMIT [{context_tag}:{canonical}]: {src_commit!r}"
            )
            had_failure = True
            return

        ev_ref = proof.get("evidence_ref")
        if not isinstance(ev_ref, str) or not ev_ref.strip():
            errors.append(f"SMOKE_INVARIANT_PROOF_MISSING_EVIDENCE_REF [{context_tag}:{canonical}]")
            had_failure = True
            return
        ev_ref_clean = ev_ref.strip()
        ev_file_part, ev_rec_id = _split_evidence_ref(ev_ref_clean)

        # Distinguish self-contained proof (avoids self-referential SHA-256 loop) vs external evidence file
        is_self_contained = ev_ref_clean.upper() == "SELF" or ev_file_part == current_rel_file
        if is_self_contained:
            # Integrity of current file is externally verified via expected_digests/supplement.evidence_sha256.
            # If caller optionally supplied evidence_sha256 on a self-contained record, reject invalid format.
            if proof.get("evidence_sha256") is not None:
                st_s, _ = classify_sha256(proof.get("evidence_sha256"))
                if st_s != "VALID":
                    errors.append(
                        f"SMOKE_INVARIANT_PROOF_INVALID_SHA256 [{context_tag}:{canonical}]: state={st_s}"
                    )
                    had_failure = True
                    return
        else:
            ok_ep, resolved_ep, ep_rec_id, ep_reason = resolve_controlled_evidence_path(evidence_root, ev_ref_clean)
            if not ok_ep or resolved_ep is None:
                errors.append(
                    f"SMOKE_INVARIANT_PROOF_EVIDENCE_INVALID [{context_tag}:{canonical}]: {ep_reason}"
                )
                had_failure = True
                return
            actual_ep_sha = sha256_file(resolved_ep)
            st_e, decl_ep_sha = classify_sha256(proof.get("evidence_sha256"))
            if st_e != "VALID" or decl_ep_sha is None:
                errors.append(
                    f"SMOKE_INVARIANT_PROOF_MISSING_OR_INVALID_SHA256 [{context_tag}:{canonical}]: state={st_e}"
                )
                had_failure = True
                return
            if actual_ep_sha != decl_ep_sha:
                errors.append(
                    f"SMOKE_INVARIANT_PROOF_SHA256_MISMATCH [{context_tag}:{canonical}]: "
                    f"declared={decl_ep_sha}, actual={actual_ep_sha}"
                )
                had_failure = True
                return
            if ev_file_part in expected_digests and expected_digests[ev_file_part] != actual_ep_sha:
                errors.append(
                    f"SMOKE_INVARIANT_PROOF_DIGEST_CONFLICT [{context_tag}:{canonical}]: "
                    f"manifest={expected_digests[ev_file_part]} != actual={actual_ep_sha}"
                )
                had_failure = True
                return
            ok_er, ep_obj, ep_r_reason = _locate_record_in_evidence_file(resolved_ep, ep_rec_id)
            if not ok_er or ep_obj is None:
                errors.append(
                    f"SMOKE_INVARIANT_PROOF_CONTENT_INVALID [{context_tag}:{canonical}]: {ep_r_reason}"
                )
                had_failure = True
                return
            if "component" in ep_obj and str(ep_obj.get("component") or "").strip().lower() != expected_component:
                errors.append(
                    f"SMOKE_INVARIANT_PROOF_COMPONENT_MISMATCH [{context_tag}:{canonical}]: "
                    f"external evidence declares component={ep_obj.get('component')!r} != {expected_component!r}"
                )
                had_failure = True
                return
            if "result" in ep_obj or "status" in ep_obj:
                ok_ext_v, _, ext_v_errs = evaluate_result_status_pair(
                    ep_obj, f"SMOKE_INVARIANT_EXT_EVIDENCE[{context_tag}:{canonical}]"
                )
                if not ok_ext_v:
                    errors.extend(ext_v_errs)
                    had_failure = True
                    return
            verified_files[ev_file_part] = actual_ep_sha

        verified_ids.add(canonical)
        if tok_low in reach_tokens or canonical in reach_tokens:
            observed_reach_only.add(canonical)

    # 1. Parse checked_invariants (explicit positive whitelist strings OR structured dicts; NO substring matching!)
    raw_checked = rec.get("checked_invariants")
    if raw_checked is not None:
        if not isinstance(raw_checked, list):
            errors.append(f"SMOKE_CHECKED_INVARIANTS_INVALID_TYPE [{context_tag}]: expected list")
            had_failure = True
        else:
            for idx, item in enumerate(raw_checked):
                if isinstance(item, dict):
                    _validate_structured_proof(item, f"checked[{idx}]")
                    continue
                if not isinstance(item, str) or not item.strip():
                    errors.append(f"SMOKE_INVALID_INVARIANT_TOKEN [{context_tag}#{idx}]: {item!r}")
                    had_failure = True
                    continue
                tok_low = item.strip().lower()
                if tok_low in reach_tokens and tok_low not in alias_map:
                    observed_reach_only.add(tok_low)
                    continue
                canonical = alias_map.get(tok_low)
                if canonical is None:
                    if any(tok_low.endswith(suf) for suf in NEGATIVE_INVARIANT_SUFFIXES):
                        errors.append(
                            f"SMOKE_NEGATIVE_INVARIANT_TOKEN [{context_tag}]: "
                            f"negative or failed invariant token {item!r} cannot satisfy formal certification"
                        )
                    else:
                        errors.append(
                            f"SMOKE_UNKNOWN_INVARIANT [{context_tag}]: "
                            f"unrecognized invariant token {item!r} is not in explicit positive whitelist"
                        )
                    rejected_tokens.append(item)
                    had_failure = True
                    continue
                verified_ids.add(canonical)
                if tok_low in reach_tokens or canonical in reach_tokens:
                    observed_reach_only.add(canonical)

    # 2. Parse optional dedicated structured invariant_proofs list
    raw_proofs = rec.get("invariant_proofs")
    if raw_proofs is not None:
        if not isinstance(raw_proofs, list):
            errors.append(f"SMOKE_INVARIANT_PROOFS_INVALID_TYPE [{context_tag}]: expected list")
            had_failure = True
        else:
            for idx, proof in enumerate(raw_proofs):
                if not isinstance(proof, dict):
                    errors.append(f"SMOKE_INVARIANT_PROOF_NOT_OBJECT [{context_tag}#{idx}]")
                    had_failure = True
                    continue
                _validate_structured_proof(proof, f"proof[{idx}]")

    return verified_ids, observed_reach_only, rejected_tokens, had_failure


def _verify_reused_acceptance_evidence(
    *,
    expected_component: str,
    rec: dict[str, Any],
    evidence_root: Path,
    expected_digests: dict[str, str],
    verified_files: dict[str, str],
    errors: list[str],
) -> tuple[dict[str, Any], set[str], bool]:
    """Verify reused prior M3/M4 acceptance evidence ref: physical existence, SHA-256, component, and proof scope (F09).

    `reused_acceptance_evidence_ref` MUST NEVER act as an unverified display string that passes formal certification.
    """
    raw_ref = rec.get("reused_acceptance_evidence_ref")
    if raw_ref is None:
        return {"status": "NOT_USED", "ref": None, "sha256": None}, set(), False

    info: dict[str, Any] = {"status": "FAIL", "ref": raw_ref, "sha256": None}
    if not isinstance(raw_ref, str) or not raw_ref.strip():
        errors.append(f"SMOKE_REUSED_EVIDENCE_INVALID_REF [{expected_component}]: empty or non-string ref")
        return info, set(), True

    reused_ref = raw_ref.strip()
    ok_p, resolved_reused, reused_rec_id, path_reason = resolve_controlled_evidence_path(evidence_root, reused_ref)
    if not ok_p or resolved_reused is None:
        errors.append(
            f"SMOKE_REUSED_EVIDENCE_PATH_INVALID [{expected_component}]: '{reused_ref}' ({path_reason})"
        )
        return info, set(), True

    rel_reused_file, _ = _split_evidence_ref(reused_ref)
    actual_sha = sha256_file(resolved_reused)
    cand_digests: list[tuple[str, str]] = []
    if rec.get("reused_acceptance_evidence_sha256") is not None:
        rst, rnorm = classify_sha256(rec.get("reused_acceptance_evidence_sha256"))
        if rst != "VALID" or rnorm is None:
            errors.append(
                f"SMOKE_REUSED_EVIDENCE_INVALID_SHA256 [{expected_component}]: state={rst}, value={rec.get('reused_acceptance_evidence_sha256')!r}"
            )
            return info, set(), True
        cand_digests.append(("reused_acceptance_evidence_sha256", rnorm))
    if rel_reused_file in expected_digests:
        cand_digests.append(("expected_digests", expected_digests[rel_reused_file]))

    if not cand_digests:
        info["status"] = "NOT_VERIFIABLE"
        errors.append(
            f"SMOKE_REUSED_EVIDENCE_MISSING_SHA256 [{expected_component}]: '{rel_reused_file}' lacks SHA-256 digest"
        )
        return info, set(), True

    unique_expected = {d for _, d in cand_digests}
    if len(unique_expected) > 1:
        errors.append(
            f"SMOKE_REUSED_EVIDENCE_DIGEST_CONFLICT [{expected_component}]: '{rel_reused_file}' conflicting digests {cand_digests}"
        )
        return info, set(), True

    expected_sha = next(iter(unique_expected))
    if actual_sha != expected_sha:
        errors.append(
            f"SMOKE_REUSED_EVIDENCE_SHA256_MISMATCH [{expected_component}]: "
            f"'{rel_reused_file}' expected={expected_sha}, actual={actual_sha}"
        )
        return info, set(), True

    ok_rec, reused_obj, rec_reason = _locate_record_in_evidence_file(resolved_reused, reused_rec_id)
    if not ok_rec or reused_obj is None:
        errors.append(
            f"SMOKE_REUSED_EVIDENCE_CONTENT_INVALID [{expected_component}]: {rec_reason}"
        )
        return info, set(), True

    reused_comp = str(reused_obj.get("component") or "").strip().lower()
    if reused_comp != expected_component:
        errors.append(
            f"SMOKE_REUSED_EVIDENCE_COMPONENT_MISMATCH [{expected_component}]: "
            f"reused evidence '{reused_ref}' declares component={reused_comp!r}"
        )
        return info, set(), True

    ok_v, _, v_errs = evaluate_result_status_pair(reused_obj, f"SMOKE_REUSED_EVIDENCE[{expected_component}]")
    if not ok_v:
        errors.extend(v_errs)
        return info, set(), True

    reused_level = str(reused_obj.get("verification_level") or "FORMAL_INVARIANT_VERIFICATION").strip().upper()
    if reused_level != "FORMAL_INVARIANT_VERIFICATION":
        errors.append(
            f"SMOKE_REUSED_EVIDENCE_SCOPE_INSUFFICIENT [{expected_component}]: "
            f"reused evidence has verification_level={reused_level!r}, expected FORMAL_INVARIANT_VERIFICATION"
        )
        return info, set(), True

    reused_invs, _, _, reused_failed = _parse_component_invariants_strict(
        expected_component=expected_component,
        rec=reused_obj,
        current_rel_file=rel_reused_file,
        evidence_root=evidence_root,
        expected_digests=expected_digests,
        verified_files=verified_files,
        errors=errors,
        context_tag=f"{expected_component}:reused",
    )
    if reused_failed:
        return info, set(), True

    verified_files[rel_reused_file] = actual_sha
    info["status"] = "VERIFIED"
    info["sha256"] = actual_sha
    info["verified_invariants"] = sorted(reused_invs)
    return info, reused_invs, False


def _verify_component_smoke_record(
    expected_component: str,
    rec: dict[str, Any],
    errors: list[str],
    *,
    evidence_root: Path | None = None,
    current_rel_file: str = "",
    expected_digests: dict[str, str] | None = None,
    verified_files: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Verify component smoke record result/status consistency and F09 formal invariant proof scope."""
    eff_digests = expected_digests if expected_digests is not None else {}
    eff_verified = verified_files if verified_files is not None else {}

    ver_level = str(rec.get("verification_level") or "UNSPECIFIED").strip().upper()
    scope_info: dict[str, Any] = {
        "component": expected_component,
        "verification_level": ver_level,
        "basic_smoke_status": "FAIL",
        "formal_invariant_status": "NOT_VERIFIABLE",
        "proof_scope": "UNKNOWN",
        "verified_invariants": [],
        "missing_invariants": list(COMPONENT_REQUIRED_INVARIANTS.get(expected_component, ())),
        "reused_acceptance_evidence_ref": rec.get("reused_acceptance_evidence_ref"),
        "reused_evidence_verification": {"status": "NOT_USED", "ref": None, "sha256": None},
    }

    comp_val = str(rec.get("component") or "").strip().lower()
    if comp_val != expected_component:
        errors.append(
            f"SMOKE_RECORD_COMPONENT_MISMATCH [{expected_component}]: record declares component='{comp_val}'"
        )
    test_id = rec.get("test_id")
    if not isinstance(test_id, str) or not test_id.strip():
        errors.append(f"SMOKE_RECORD_MISSING_TEST_ID [{expected_component}]")
    if not _is_valid_iso8601_utc(rec.get("executed_at")):
        errors.append(f"SMOKE_RECORD_INVALID_EXECUTED_AT [{expected_component}]")

    ok_verdict, _, v_errs = evaluate_result_status_pair(rec, f"SMOKE_RECORD[{expected_component}]")
    errors.extend(v_errs)
    scope_info["basic_smoke_status"] = "PASS" if (ok_verdict and comp_val == expected_component) else "FAIL"

    probe_endpoint = str(rec.get("probe_endpoint") or "").strip().lower()
    http_status = rec.get("http_status")

    # Parse raw checked_invariants + structured invariant_proofs strictly (no substring matching!)
    if evidence_root is not None:
        direct_invs, reach_tokens_seen, rejected_tokens, inv_failed = _parse_component_invariants_strict(
            expected_component=expected_component,
            rec=rec,
            current_rel_file=current_rel_file,
            evidence_root=evidence_root,
            expected_digests=eff_digests,
            verified_files=eff_verified,
            errors=errors,
            context_tag=expected_component,
        )
    else:
        direct_invs, reach_tokens_seen, rejected_tokens, inv_failed = set(), set(), [], False

    # Verify reused M3/M4 acceptance evidence if referenced (never allowed as unverified display string!)
    reused_invs: set[str] = set()
    reused_failed = False
    if rec.get("reused_acceptance_evidence_ref") is not None:
        if evidence_root is None:
            errors.append(
                f"SMOKE_REUSED_EVIDENCE_UNVERIFIABLE_NO_ROOT [{expected_component}]: evidence_root required to verify reused ref"
            )
            reused_failed = True
        else:
            reused_info, reused_invs, reused_failed = _verify_reused_acceptance_evidence(
                expected_component=expected_component,
                rec=rec,
                evidence_root=evidence_root,
                expected_digests=eff_digests,
                verified_files=eff_verified,
                errors=errors,
            )
            scope_info["reused_evidence_verification"] = reused_info

    all_verified_invs = direct_invs | reused_invs
    required_invs = COMPONENT_REQUIRED_INVARIANTS.get(expected_component, ())
    missing_invs = [inv for inv in required_invs if inv not in all_verified_invs]
    scope_info["verified_invariants"] = sorted(all_verified_invs)
    scope_info["missing_invariants"] = missing_invs

    # Detect explicit overclaims forbidden by STD-002 / §12
    if expected_component == "cpa":
        if http_status == 401 and rec.get("authorized_inference_verified") is True:
            errors.append(
                "SMOKE_OVERCLAIM_HTTP_401_NOT_AUTHORIZED_INFERENCE [cpa]: HTTP 401 only proves reachability and unauthenticated rejection, not authorized inference"
            )
            scope_info["proof_scope"] = "OVERCLAIMED_REACHABILITY"
            scope_info["formal_invariant_status"] = "FAIL"
            return scope_info
    elif expected_component == "ollama":
        if probe_endpoint == "/api/tags" and rec.get("inference_verified") is True:
            errors.append(
                "SMOKE_OVERCLAIM_TAGS_200_NOT_INFERENCE [ollama]: /api/tags HTTP 200 proves catalog readability only, not real inference"
            )
            scope_info["proof_scope"] = "OVERCLAIMED_REACHABILITY"
            scope_info["formal_invariant_status"] = "FAIL"
            return scope_info
    elif expected_component == "vault":
        liveness_only = (not all_verified_invs) and bool(reach_tokens_seen)
        if rec.get("invariants_verified") is True and (not all_verified_invs or liveness_only):
            errors.append(
                "SMOKE_OVERCLAIM_LIVENESS_NOT_VAULT_INVARIANTS [vault]: TCP + systemd active only proves liveness, not mTLS, monotonic revocation, and append-only audit"
            )
            scope_info["proof_scope"] = "OVERCLAIMED_REACHABILITY"
            scope_info["formal_invariant_status"] = "FAIL"
            return scope_info

    # Explicit NOT_VERIFIABLE level
    if ver_level == "NOT_VERIFIABLE":
        scope_info["proof_scope"] = "NOT_VERIFIABLE"
        scope_info["formal_invariant_status"] = "NOT_VERIFIABLE"
        errors.append(
            f"SMOKE_FORMAL_INVARIANTS_NOT_VERIFIABLE [{expected_component}]: verification_level is NOT_VERIFIABLE"
        )
        return scope_info

    # Basic reachability alone cannot certify formal component invariants (keeps basic_smoke_status=PASS when verdict PASS)
    if ver_level == "BASIC_REACHABILITY" or rec.get("probe_only") is True:
        scope_info["proof_scope"] = "BASIC_REACHABILITY_ONLY"
        scope_info["formal_invariant_status"] = "NOT_VERIFIABLE"
        errors.append(
            f"SMOKE_BASIC_REACHABILITY_INSUFFICIENT_FOR_CERTIFICATION [{expected_component}]: "
            "basic reachability alone does not satisfy formal component invariant certification"
        )
        return scope_info

    if ver_level != "FORMAL_INVARIANT_VERIFICATION":
        scope_info["proof_scope"] = "UNSPECIFIED_SCOPE"
        scope_info["formal_invariant_status"] = "NOT_VERIFIABLE"
        errors.append(
            f"SMOKE_{expected_component.upper()}_SCOPE_UNSPECIFIED [{expected_component}]: "
            f"must declare verification_level=FORMAL_INVARIANT_VERIFICATION (got {ver_level!r})"
        )
        return scope_info

    # Contradiction between FORMAL_INVARIANT_VERIFICATION claim and negative/failed/unknown invariants or failed record verdict
    if not ok_verdict or inv_failed or reused_failed or rejected_tokens:
        scope_info["proof_scope"] = "FAILED_INVARIANT_PROOF"
        scope_info["formal_invariant_status"] = "FAIL"
        if not ok_verdict or rejected_tokens:
            errors.append(
                f"SMOKE_FORMAL_LEVEL_CONTRADICTION [{expected_component}]: "
                "verification_level=FORMAL_INVARIANT_VERIFICATION contradicts failed/negative/unverified invariant evidence"
            )
        return scope_info

    # Reachability-only tokens masquerading as FORMAL_INVARIANT_VERIFICATION (e.g. R09 Ollama catalog-only, CPA 401-only, Vault TCP+systemd)
    non_reach_verified = all_verified_invs - COMPONENT_REACHABILITY_ONLY_TOKENS.get(expected_component, frozenset())
    if not all_verified_invs and not reach_tokens_seen:
        scope_info["proof_scope"] = "EMPTY_INVARIANTS"
        scope_info["formal_invariant_status"] = "NOT_VERIFIABLE"
        errors.append(
            f"SMOKE_{expected_component.upper()}_INVARIANTS_EMPTY [{expected_component}]: "
            "checked_invariants/invariant_proofs cannot be empty for formal certification"
        )
        return scope_info

    if not non_reach_verified and (reach_tokens_seen or all_verified_invs):
        scope_info["proof_scope"] = "BASIC_REACHABILITY_ONLY"
        scope_info["formal_invariant_status"] = "NOT_VERIFIABLE"
        if expected_component == "ollama":
            errors.append(
                "SMOKE_OLLAMA_REACHABILITY_ONLY [ollama]: model_catalog_readable (/api/tags) alone cannot certify formal Ollama invariants; "
                "requires control-plane health (service_health_verified) and ownership boundary (hub_owner_boundary)"
            )
        elif expected_component == "cpa":
            errors.append(
                "SMOKE_CPA_REACHABILITY_ONLY [cpa]: HTTP 401 / TCP reachability alone cannot certify formal CPA component invariants"
            )
        else:
            errors.append(
                f"SMOKE_{expected_component.upper()}_REACHABILITY_ONLY [{expected_component}]: "
                "reachability/liveness probes alone cannot certify formal component invariants"
            )
        return scope_info

    if missing_invs:
        scope_info["proof_scope"] = f"INCOMPLETE_{expected_component.upper()}_INVARIANTS"
        scope_info["formal_invariant_status"] = "NOT_VERIFIABLE"
        errors.append(
            f"SMOKE_{expected_component.upper()}_INVARIANTS_INCOMPLETE [{expected_component}]: "
            f"missing required formal invariants {missing_invs}; verified={sorted(all_verified_invs)}"
        )
        return scope_info

    scope_info["proof_scope"] = "FORMAL_INVARIANT_VERIFIED"
    scope_info["formal_invariant_status"] = "PASS"
    return scope_info


def _extract_approval_decisions_and_meta(
    payload: dict[str, Any],
    record_id: str | None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Extract decision status map and provenance metadata from a controlled approval artifact or trusted export."""
    meta: dict[str, Any] = {}
    for k in ("approver", "approval_source", "source", "approved_at", "auto_generated", "external_source", "exported_at"):
        if k in payload:
            meta[k] = payload[k]

    target = payload
    if record_id is not None:
        if isinstance(payload.get("records"), dict) and isinstance(payload["records"].get(record_id), dict):
            target = payload["records"][record_id]
        elif record_id in payload and isinstance(payload[record_id], dict):
            target = payload[record_id]
        elif isinstance(payload.get("transition_criteria"), dict) and isinstance(payload["transition_criteria"].get(record_id), dict):
            target = payload["transition_criteria"][record_id]

    if isinstance(target, dict):
        for k in ("approver", "approval_source", "source", "approved_at", "auto_generated", "external_source", "exported_at"):
            if k in target:
                meta[k] = target[k]

    if isinstance(target, dict):
        if isinstance(target.get("decisions"), dict):
            return target["decisions"], meta
        if isinstance(target.get("owner_approvals"), dict):
            return target["owner_approvals"], meta
        if any(dec in target for dec in REQUIRED_EFFECTIVE_DECISIONS):
            return target, meta

    return None, meta


def _verify_owner_approval_evidence(
    *,
    owner_trace: dict[str, Any] | None,
    evidence_root: Path,
    expected_digests: dict[str, str],
    original_m5_ref: str | None,
    actual_original_m5_sha: str | None,
    verified_files: dict[str, str],
    errors: list[str],
) -> dict[str, Any]:
    """Verify Owner approval evidence separating ref declaration, verified entity, and unverifiable status (F06)."""
    report: dict[str, Any] = {
        "approval_ref_declared": False,
        "approval_evidence_status": "NOT_VERIFIABLE",
        "verification_mode": "MISSING",
        "approval_ref": None,
        "verified_decisions": [],
        "missing_or_unapproved_decisions": [],
    }

    if not isinstance(owner_trace, dict):
        errors.append("APPROVAL_EVIDENCE_TRACEABILITY_MISSING")
        return report

    if owner_trace.get("auto_generated") is not False:
        report["approval_evidence_status"] = "FAIL"
        errors.append("M5_SUPPLEMENT_AUTO_GENERATED_APPROVAL_FORBIDDEN")
        return report

    orig_approval_ref = owner_trace.get("original_approval_ref")
    if not isinstance(orig_approval_ref, str) or not orig_approval_ref.strip():
        report["approval_evidence_status"] = "FAIL"
        errors.append("M5_SUPPLEMENT_MISSING_ORIGINAL_APPROVAL_REF")
        return report

    orig_approval_ref = orig_approval_ref.strip()
    report["approval_ref_declared"] = True
    report["approval_ref"] = orig_approval_ref

    declared_mode = str(owner_trace.get("verification_mode") or "").strip().upper()
    is_external = declared_mode == "EXTERNAL_TRUSTED_EXPORT" or bool(EXTERNAL_URI_RE.match(orig_approval_ref))

    if is_external:
        trusted_export_ref = owner_trace.get("trusted_export_ref")
        trusted_export_sha = owner_trace.get("trusted_export_sha256")
        if not isinstance(trusted_export_ref, str) or not trusted_export_ref.strip():
            report["verification_mode"] = "UNVERIFIED_EXTERNAL_REF"
            report["approval_evidence_status"] = "NOT_VERIFIABLE"
            errors.append(
                f"APPROVAL_EXTERNAL_UNVERIFIABLE: external approval ref '{orig_approval_ref}' lacks trusted_export_ref; cannot certify"
            )
            return report

        report["verification_mode"] = "EXTERNAL_TRUSTED_EXPORT"
        target_ref = trusted_export_ref.strip()
        declared_sha_raw = trusted_export_sha
    else:
        report["verification_mode"] = "LOCAL_CONTROLLED_REF"
        target_ref = orig_approval_ref
        declared_sha_raw = owner_trace.get("original_approval_sha256")

    ok_p, resolved_appr, rec_id, path_reason = resolve_controlled_evidence_path(evidence_root, target_ref)
    if not ok_p or resolved_appr is None:
        report["approval_evidence_status"] = "FAIL"
        errors.append(f"APPROVAL_EVIDENCE_PATH_INVALID: '{target_ref}' ({path_reason})")
        return report

    rel_appr_file, _ = _split_evidence_ref(target_ref)
    actual_appr_sha = sha256_file(resolved_appr)

    # Digest verification: require at least one valid matching digest (declared_sha, expected_digests, or matching original_m5_sha)
    candidate_digests: list[tuple[str, str]] = []
    if declared_sha_raw is not None:
        st, norm = classify_sha256(declared_sha_raw)
        if st != "VALID" or norm is None:
            report["approval_evidence_status"] = "FAIL"
            errors.append(f"APPROVAL_EVIDENCE_INVALID_SHA256: state={st}, value={declared_sha_raw!r}")
            return report
        candidate_digests.append(("owner_approval_traceability", norm))
    if rel_appr_file in expected_digests:
        candidate_digests.append(("expected_digests", expected_digests[rel_appr_file]))
    if original_m5_ref and _split_evidence_ref(original_m5_ref)[0] == rel_appr_file and actual_original_m5_sha:
        candidate_digests.append(("original_m5_sha256", actual_original_m5_sha))

    if not candidate_digests:
        report["approval_evidence_status"] = "NOT_VERIFIABLE"
        errors.append(
            f"APPROVAL_EVIDENCE_MISSING_SHA256: '{rel_appr_file}' has no declared SHA-256 digest for integrity verification"
        )
        return report

    unique_expected = {d for _, d in candidate_digests}
    if len(unique_expected) > 1:
        report["approval_evidence_status"] = "FAIL"
        errors.append(f"APPROVAL_EVIDENCE_DIGEST_CONFLICT: '{rel_appr_file}' has conflicting expected digests {candidate_digests}")
        return report

    expected_sha = next(iter(unique_expected))
    if actual_appr_sha != expected_sha:
        report["approval_evidence_status"] = "FAIL"
        errors.append(
            f"APPROVAL_EVIDENCE_SHA256_MISMATCH: '{rel_appr_file}' expected={expected_sha}, actual={actual_appr_sha}"
        )
        return report

    verified_files[rel_appr_file] = actual_appr_sha
    report["verified_sha256"] = actual_appr_sha

    try:
        full_payload = json.loads(resolved_appr.read_text(encoding="utf-8"))
    except Exception as exc:
        report["approval_evidence_status"] = "FAIL"
        errors.append(f"APPROVAL_EVIDENCE_JSON_PARSE_ERROR: {exc}")
        return report

    if not isinstance(full_payload, dict):
        report["approval_evidence_status"] = "FAIL"
        errors.append("APPROVAL_EVIDENCE_NOT_OBJECT")
        return report

    # Confirm locator exists if `#record_id` was specified
    if rec_id is not None:
        ok_loc, _, loc_reason = _locate_record_in_evidence_file(resolved_appr, rec_id)
        if not ok_loc:
            report["approval_evidence_status"] = "FAIL"
            errors.append(f"APPROVAL_EVIDENCE_LOCATOR_NOT_FOUND: {loc_reason}")
            return report

    decisions_map, meta = _extract_approval_decisions_and_meta(full_payload, rec_id)
    if not isinstance(decisions_map, dict):
        report["approval_evidence_status"] = "FAIL"
        errors.append("APPROVAL_EVIDENCE_DECISIONS_NOT_FOUND")
        return report

    if meta.get("auto_generated") is True:
        report["approval_evidence_status"] = "FAIL"
        errors.append("APPROVAL_EVIDENCE_AUTO_GENERATED_FORBIDDEN")
        return report

    # Provenance fields on approval artifact / trusted export
    approver = meta.get("approver")
    approval_source = meta.get("approval_source") or meta.get("source") or meta.get("external_source")
    approved_at = meta.get("approved_at") or meta.get("exported_at")

    missing_prov: list[str] = []
    if not isinstance(approver, str) or not approver.strip():
        missing_prov.append("approver")
    if not isinstance(approval_source, str) or not approval_source.strip():
        missing_prov.append("approval_source")
    if not _is_valid_iso8601_utc(approved_at):
        missing_prov.append("approved_at")

    if is_external and not _is_valid_iso8601_utc(meta.get("exported_at")):
        missing_prov.append("exported_at")

    if missing_prov:
        report["approval_evidence_status"] = "NOT_VERIFIABLE"
        errors.append(
            f"APPROVAL_EVIDENCE_PROVENANCE_INCOMPLETE: '{target_ref}' missing provenance fields {missing_prov}"
        )
        return report

    forbidden_non_owner_tokens = {
        "CODING_AGENT",
        "CODING_AGENT_SELF_DECLARED",
        "AGENT",
        "CLAUDE_CODE",
        "CLAUDE-CODE",
        "CODEX",
        "ANTIGRAVITY",
        "ANTIGRAVITY_SELF",
        "VIBECODING",
        "VIBE_CODING",
        "VIBE-CODING",
        "CURSOR",
        "SELF",
        "SELF_DECLARED",
        "CHATGPT",
        "INDEPENDENT_AI_REVIEWER",
        "AI_REVIEWER",
        "LLM_REVIEWER",
        "ISOLATED-TEST-SIGNER",
    }
    assert isinstance(approver, str) and isinstance(approval_source, str)
    approver_up = approver.strip().upper()
    source_up = approval_source.strip().upper()
    if (
        approver_up in forbidden_non_owner_tokens
        or source_up in forbidden_non_owner_tokens
        or any(tok in source_up for tok in ("CODING_AGENT", "ANTIGRAVITY_SELF", "SELF_DECLARED", "ISOLATED-TEST-SIGNER"))
    ):
        report["approval_evidence_status"] = "FAIL"
        errors.append(
            f"APPROVAL_EVIDENCE_FORGED_SELF_OR_AI_APPROVER: approver={approver!r}, approval_source={approval_source!r}"
        )
        return report

    verified_decs: list[str] = []
    bad_decs: list[str] = []
    for dec_id in REQUIRED_EFFECTIVE_DECISIONS:
        raw_entry = decisions_map.get(dec_id)
        if isinstance(raw_entry, dict):
            st_val = raw_entry.get("status")
        else:
            st_val = raw_entry
        if st_val == "OWNER_APPROVED":
            verified_decs.append(dec_id)
        else:
            bad_decs.append(f"{dec_id}={st_val!r}")

    report["verified_decisions"] = verified_decs
    report["missing_or_unapproved_decisions"] = bad_decs
    report["approver"] = approver
    report["approval_source"] = approval_source

    if bad_decs:
        report["approval_evidence_status"] = "FAIL"
        errors.append(f"APPROVAL_EVIDENCE_DECISIONS_NOT_APPROVED: {bad_decs}")
        return report

    report["approval_evidence_status"] = "VERIFIED"
    return report


def _verify_m5_supplement_record(
    *,
    supplement_record: dict[str, Any],
    snapshot: dict[str, Any],
    evidence_root: Path,
    original_m5_path: Path | None,
    expected_digests: dict[str, str],
    verified_files: dict[str, str],
    errors: list[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate append-only M5 supplement record binding original immutable M5 SHA-256, verification snapshot SHA-256, and approval entity."""
    details: dict[str, Any] = {
        "valid": True,
        "canonical_json_method": CANONICAL_JSON_METHOD,
        "original_m5_sha256_state": "MISSING",
        "verification_snapshot_sha256_state": "MISSING",
    }

    if supplement_record.get("record_type") != "M5_APPEND_ONLY_SUPPLEMENT":
        errors.append("M5_SUPPLEMENT_INVALID_RECORD_TYPE")
        details["valid"] = False

    if supplement_record.get("original_m5_immutable") is not True:
        errors.append("M5_SUPPLEMENT_MUTATION_FLAG_REQUIRED: original_m5_immutable must be true")
        details["valid"] = False

    if supplement_record.get("retroactive_backfill_claimed") is True:
        errors.append(
            "M5_SUPPLEMENT_RETROACTIVE_BACKFILL_FORBIDDEN: new tests cannot retroactively certify historical missing evidence"
        )
        details["valid"] = False

    # Original M5 SHA-256 classification (F06: MISSING vs INVALID vs VALID vs MISMATCH)
    orig_sha_state, orig_sha_declared = classify_sha256(supplement_record.get("original_m5_sha256"))
    details["original_m5_sha256_state"] = orig_sha_state
    if orig_sha_state == "MISSING":
        errors.append("M5_SUPPLEMENT_MISSING_ORIGINAL_SHA256")
        details["valid"] = False
    elif orig_sha_state == "INVALID":
        errors.append(
            f"M5_SUPPLEMENT_INVALID_ORIGINAL_SHA256: value={supplement_record.get('original_m5_sha256')!r}"
        )
        details["valid"] = False

    actual_orig_sha: str | None = None
    orig_m5_ref = supplement_record.get("original_m5_ref") if isinstance(supplement_record.get("original_m5_ref"), str) else None
    resolved_orig_from_path: Path | None = None
    rel_orig_from_path: str | None = None
    resolved_orig_from_ref: Path | None = None
    rel_orig_from_ref: str | None = None

    # F10: Explicit `original_m5_path` MUST NOT bypass controlled-root containment, symlink/junction/reparse-point, or `.artifacts` checks!
    if original_m5_path is not None:
        ok_op, resolved_orig_from_path, rel_orig_from_path, op_reason = validate_controlled_file_path(
            evidence_root, original_m5_path, label="M5_ORIGINAL_PATH"
        )
        if not ok_op or resolved_orig_from_path is None:
            errors.append(f"M5_ORIGINAL_PATH_INVALID: {op_reason}")
            details["valid"] = False
    if orig_m5_ref:
        ok_p, resolved_orig_from_ref, _, reason = resolve_controlled_evidence_path(evidence_root, orig_m5_ref)
        if not ok_p or resolved_orig_from_ref is None:
            errors.append(f"M5_ORIGINAL_REF_INVALID: {reason}")
            details["valid"] = False
        else:
            rel_orig_from_ref, _ = _split_evidence_ref(orig_m5_ref)

    if resolved_orig_from_path is not None and resolved_orig_from_ref is not None:
        if resolved_orig_from_path != resolved_orig_from_ref:
            errors.append(
                f"M5_ORIGINAL_PATH_REF_CONFLICT: --original-m5 '{resolved_orig_from_path}' "
                f"does not match original_m5_ref '{orig_m5_ref}' -> '{resolved_orig_from_ref}'"
            )
            details["valid"] = False

    resolved_orig_final = resolved_orig_from_path or resolved_orig_from_ref
    rel_orig_final = rel_orig_from_path or rel_orig_from_ref
    if resolved_orig_final is not None:
        actual_orig_sha = sha256_file(resolved_orig_final)
        details["actual_original_m5_sha256"] = actual_orig_sha
        if rel_orig_final:
            details["original_m5_rel_path"] = rel_orig_final
        if orig_sha_declared is not None:
            if orig_sha_declared != actual_orig_sha:
                details["original_m5_sha256_state"] = "VALID_MISMATCH"
                errors.append(
                    f"M5_ORIGINAL_SHA256_MISMATCH: declared={orig_sha_declared}, actual={actual_orig_sha}"
                )
                details["valid"] = False
            else:
                details["original_m5_sha256_state"] = "VALID_MATCH"
        # Cross-check against expected_digests if indexed there (reject conflict!)
        if rel_orig_final and rel_orig_final in expected_digests:
            if expected_digests[rel_orig_final] != actual_orig_sha:
                errors.append(
                    f"M5_ORIGINAL_MANIFEST_SHA256_CONFLICT: manifest={expected_digests[rel_orig_final]}, actual={actual_orig_sha}"
                )
                details["valid"] = False
            elif orig_sha_declared is not None and expected_digests[rel_orig_final] != orig_sha_declared:
                errors.append(
                    f"M5_ORIGINAL_DIGEST_CONFLICT: manifest={expected_digests[rel_orig_final]}, supplement={orig_sha_declared}"
                )
                details["valid"] = False
        if details["valid"] and rel_orig_final:
            verified_files[rel_orig_final] = actual_orig_sha
    elif original_m5_path is None and not orig_m5_ref:
        errors.append("M5_ORIGINAL_REFERENCE_MISSING: supply original_m5_ref or --original-m5")
        details["valid"] = False

    if not _is_valid_iso8601_utc(supplement_record.get("reverified_at")):
        errors.append("M5_SUPPLEMENT_INVALID_REVERIFIED_AT")
        details["valid"] = False

    code_id = supplement_record.get("code_identity")
    if not isinstance(code_id, dict) or not COMMIT_SHA_RE.fullmatch(str(code_id.get("commit_sha") or "")):
        errors.append("M5_SUPPLEMENT_INVALID_CODE_IDENTITY: 40-char commit_sha required")
        details["valid"] = False

    # Verification snapshot SHA-256 MUST be present, valid, and match canonical JSON digest (F06 / R02)
    snap_raw = supplement_record.get("verification_snapshot_sha256")
    snap_state, snap_sha_declared = classify_sha256(snap_raw)
    details["verification_snapshot_sha256_state"] = snap_state
    try:
        actual_snap_sha = canonical_json_sha256(snapshot)
        details["actual_verification_snapshot_sha256"] = actual_snap_sha
    except (TypeError, ValueError) as exc:
        actual_snap_sha = None
        errors.append(f"M5_VERIFICATION_SNAPSHOT_CANONICALIZATION_ERROR: {exc}")
        details["valid"] = False

    if snap_state == "MISSING":
        errors.append("M5_VERIFICATION_SNAPSHOT_SHA256_MISSING: formal append-only supplement requires verification_snapshot_sha256")
        details["valid"] = False
    elif snap_state == "INVALID":
        errors.append(
            f"M5_VERIFICATION_SNAPSHOT_SHA256_INVALID: value={snap_raw!r} is not a valid 64-hex SHA-256 digest"
        )
        details["valid"] = False
    elif actual_snap_sha is not None:
        if snap_sha_declared != actual_snap_sha:
            details["verification_snapshot_sha256_state"] = "VALID_MISMATCH"
            errors.append(
                f"M5_VERIFICATION_SNAPSHOT_SHA256_MISMATCH: declared={snap_sha_declared}, actual={actual_snap_sha}"
            )
            details["valid"] = False
        else:
            details["verification_snapshot_sha256_state"] = "VALID_MATCH"

    # Owner approval evidence physical/trusted-export verification (F06 / R03)
    owner_trace = supplement_record.get("owner_approval_traceability")
    approval_report = _verify_owner_approval_evidence(
        owner_trace=owner_trace if isinstance(owner_trace, dict) else None,
        evidence_root=evidence_root,
        expected_digests=expected_digests,
        original_m5_ref=orig_m5_ref,
        actual_original_m5_sha=actual_orig_sha,
        verified_files=verified_files,
        errors=errors,
    )
    if approval_report["approval_evidence_status"] != "VERIFIED":
        details["valid"] = False

    return details, approval_report


def validate_cutover_evidence(
    *,
    snapshot: dict[str, Any],
    evidence_root: Path | None = None,
    evidence_digests: dict[str, str] | None = None,
    supplement_record: dict[str, Any] | None = None,
    original_m5_path: Path | None = None,
    listener_observations: dict[str, Any] | list[dict[str, Any]] | None = None,
    approval_traceability: dict[str, Any] | None = None,
    case_ownership_manifest: dict[str, Any] | None = None,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> dict[str, Any]:
    """Validate a shared-infra ownership snapshot across five independent layers (F04–F07).

    Returns a structured verdict dictionary with separate:
      - `root_schema_status`: PASS | FAIL
      - `strict_gate_status`: PASS | FAIL
      - `physical_evidence_status`: PASS | FAIL | NOT_RUN
      - `listener_classification_status`: PASS | FAIL | NOT_RUN | NOT_VERIFIABLE | UNKNOWN | BLOCK
      - `formal_cutover_certification_status`: PASS | FAIL | NOT_RUN | NOT_VERIFIABLE | BLOCK
      - `gates`: explicit mapping of the 5 canonical gate names
      - `overall_cutover_certified`: bool (True ONLY when ALL required gates empirically PASS)
    """
    root_validator, strict_validator = _load_schema_validators(schema_path)

    root_errors = [
        f"ROOT_SCHEMA_ERROR: {e.message} (path={'/'.join(str(p) for p in e.absolute_path)})"
        for e in root_validator.iter_errors(snapshot)
    ]
    strict_errors = [
        f"STRICT_GATE_ERROR: {e.message} (path={'/'.join(str(p) for p in e.absolute_path)})"
        for e in strict_validator.iter_errors(snapshot)
    ]

    root_status = "PASS" if not root_errors else "FAIL"
    strict_status = "PASS" if not strict_errors else "FAIL"

    physical_errors: list[str] = []
    verified_files: dict[str, str] = {}
    supplement_details: dict[str, Any] | None = None
    decoupling_details: dict[str, Any] | None = None
    component_smoke_scopes: dict[str, Any] = {}
    approval_report: dict[str, Any] = {
        "approval_ref_declared": False,
        "approval_evidence_status": "NOT_RUN",
        "verification_mode": "MISSING",
    }

    # 1. Listener observation & Docker bridge classification (F04 / F07)
    checker = _load_inference_checker()
    listener_report = checker.evaluate_listener_observation_evidence(listener_observations)
    cpa_ep = (
        snapshot.get("cloud_cpa_policy", {}).get("official_endpoint")
        if isinstance(snapshot, dict)
        else None
    )
    ok_cpa, cpa_reason = checker.validate_cloud_cpa_endpoint(str(cpa_ep or ""))
    if not ok_cpa:
        listener_report["passed"] = False
        listener_report["status"] = "FAIL"
        listener_report["cloud_cpa_endpoint_error"] = cpa_reason
        listener_report.setdefault("errors", []).append(f"CLOUD_CPA_ENDPOINT_INVALID: {cpa_reason}")

    listener_status = str(listener_report.get("status") or "UNKNOWN")

    if evidence_root is None:
        physical_status = "NOT_RUN"
        formal_status = "NOT_RUN" if (root_status == "PASS" and strict_status == "PASS") else "FAIL"
        return {
            "root_schema_status": root_status,
            "strict_gate_status": strict_status,
            "physical_evidence_status": physical_status,
            "listener_classification_status": listener_status,
            "formal_cutover_certification_status": formal_status,
            "gates": {
                "ROOT_SCHEMA_VALIDATION": root_status,
                "STRICT_SCHEMA_GATE": strict_status,
                "PHYSICAL_EVIDENCE_VALIDATION": physical_status,
                "LISTENER_CLASSIFICATION": listener_status,
                "FORMAL_CUTOVER_CERTIFICATION": formal_status,
            },
            "overall_cutover_certified": False,
            "root_schema_errors": root_errors,
            "strict_gate_errors": strict_errors,
            "physical_evidence_errors": [
                "PHYSICAL_EVIDENCE_NOT_RUN: evidence_root not provided; schema PASS does not certify cutover"
            ],
            "listener_errors": list(listener_report.get("errors") or []),
            "verified_files": verified_files,
            "supplement_verification": supplement_details,
            "approval_verification": approval_report,
            "decoupling_verification": decoupling_details,
            "component_smoke_scope": component_smoke_scopes,
            "listener_classification": listener_report,
        }

    # Build expected SHA-256 index with strict conflict detection (F06)
    expected_digests = _merge_expected_digests(evidence_digests, supplement_record, physical_errors)

    # 2. Verify append-only M5 supplement record & Owner approval evidence (F06)
    if supplement_record is not None:
        supplement_details, approval_report = _verify_m5_supplement_record(
            supplement_record=supplement_record,
            snapshot=snapshot,
            evidence_root=evidence_root,
            original_m5_path=original_m5_path,
            expected_digests=expected_digests,
            verified_files=verified_files,
            errors=physical_errors,
        )
    else:
        approval_report = _verify_owner_approval_evidence(
            owner_trace=approval_traceability,
            evidence_root=evidence_root,
            expected_digests=expected_digests,
            original_m5_ref=None,
            actual_original_m5_sha=None,
            verified_files=verified_files,
            errors=physical_errors,
        )

    # 3. Verify T01-T10 decoupling test physical evidence (single-source or cross-repo 8+2 joint)
    tc = snapshot.get("transition_criteria", {}) if isinstance(snapshot, dict) else {}
    decoupling = tc.get("decoupling_tests", {}) if isinstance(tc, dict) else {}
    decoupling_ref = decoupling.get("evidence_ref")
    if not isinstance(decoupling_ref, str):
        physical_errors.append("DECOUPLING_EVIDENCE_REF_MISSING")
    else:
        ok_path, resolved_file, rec_id, path_reason = resolve_controlled_evidence_path(evidence_root, decoupling_ref)
        if not ok_path or resolved_file is None:
            physical_errors.append(f"DECOUPLING_EVIDENCE_PATH_INVALID: {path_reason}")
        else:
            rel_file_part, _ = _split_evidence_ref(decoupling_ref)
            ok_sha, actual_sha, sha_reason = _verify_file_digest_if_indexed(rel_file_part, resolved_file, expected_digests)
            if not ok_sha:
                physical_errors.append(f"DECOUPLING_EVIDENCE_DIGEST_INVALID: {sha_reason}")
            else:
                verified_files[rel_file_part] = actual_sha
            ok_rec, rec_obj, rec_reason = _locate_record_in_evidence_file(resolved_file, rec_id)
            if not ok_rec or rec_obj is None:
                physical_errors.append(f"DECOUPLING_EVIDENCE_CONTENT_INVALID: {rec_reason}")
            else:
                decoupling_details = _verify_decoupling_evidence_record(
                    rec_obj,
                    snapshot=snapshot,
                    evidence_root=evidence_root,
                    expected_digests=expected_digests,
                    verified_files=verified_files,
                    errors=physical_errors,
                    case_ownership_manifest=case_ownership_manifest,
                )

    # 4. Verify independent CPA, Ollama, Vault component smoke evidence & proof scope
    smoke_map = tc.get("component_smoke_evidence", {}) if isinstance(tc, dict) else {}
    if not isinstance(smoke_map, dict):
        physical_errors.append("COMPONENT_SMOKE_EVIDENCE_MISSING")
    else:
        seen_resolved_targets: dict[str, tuple[str, str | None]] = {}
        seen_record_fingerprints: dict[str, str] = {}
        for comp in REQUIRED_COMPONENTS:
            entry = smoke_map.get(comp)
            if not isinstance(entry, dict):
                physical_errors.append(f"SMOKE_EVIDENCE_MISSING_COMPONENT: {comp}")
                continue
            if entry.get("status") != "PASS":
                physical_errors.append(f"SMOKE_STATUS_NOT_PASS [{comp}]: {entry.get('status')!r}")
                continue
            eref = entry.get("evidence_ref")
            if not isinstance(eref, str):
                physical_errors.append(f"SMOKE_EVIDENCE_REF_MISSING [{comp}]")
                continue
            ok_path, resolved_file, rec_id, path_reason = resolve_controlled_evidence_path(evidence_root, eref)
            if not ok_path or resolved_file is None:
                physical_errors.append(f"SMOKE_EVIDENCE_PATH_INVALID [{comp}]: {path_reason}")
                continue
            rel_file_part, _ = _split_evidence_ref(eref)
            ok_sha, actual_sha, sha_reason = _verify_file_digest_if_indexed(rel_file_part, resolved_file, expected_digests)
            if not ok_sha:
                physical_errors.append(f"SMOKE_EVIDENCE_DIGEST_INVALID [{comp}]: {sha_reason}")
            else:
                verified_files[rel_file_part] = actual_sha

            target_key = (str(resolved_file), rec_id)
            for prev_comp, prev_key in seen_resolved_targets.items():
                if prev_key == target_key:
                    physical_errors.append(
                        f"SMOKE_EVIDENCE_DUPLICATE_UNPARTITIONED_TARGET: components '{prev_comp}' and '{comp}' "
                        f"point to identical evidence target '{eref}'"
                    )
            seen_resolved_targets[comp] = target_key

            ok_rec, rec_obj, rec_reason = _locate_record_in_evidence_file(resolved_file, rec_id)
            if not ok_rec or rec_obj is None:
                physical_errors.append(f"SMOKE_EVIDENCE_CONTENT_INVALID [{comp}]: {rec_reason}")
                continue

            component_smoke_scopes[comp] = _verify_component_smoke_record(
                comp,
                rec_obj,
                physical_errors,
                evidence_root=evidence_root,
                current_rel_file=rel_file_part,
                expected_digests=expected_digests,
                verified_files=verified_files,
            )
            rec_fp = json.dumps(rec_obj, sort_keys=True, ensure_ascii=False)
            if rec_fp in seen_record_fingerprints:
                physical_errors.append(
                    f"SMOKE_EVIDENCE_IDENTICAL_RECORD_REUSED: component '{comp}' duplicates '{seen_record_fingerprints[rec_fp]}'"
                )
            else:
                seen_record_fingerprints[rec_fp] = comp

    # 5. Verify Owner approval declarations in snapshot match required formal decisions
    approvals = tc.get("owner_approvals", {}) if isinstance(tc, dict) else {}
    for dec_key in REQUIRED_EFFECTIVE_DECISIONS:
        if approvals.get(dec_key) != "OWNER_APPROVED":
            physical_errors.append(f"OWNER_APPROVAL_NOT_SATISFIED: {dec_key}={approvals.get(dec_key)!r}")

    physical_status = "PASS" if not physical_errors else "FAIL"

    # F04: Formal certification requires ALL mandatory gates empirically PASS.
    # NOT_RUN, UNKNOWN, NOT_VERIFIABLE, FAIL, BLOCK MUST NEVER yield overall_cutover_certified=True.
    approval_verified = approval_report.get("approval_evidence_status") == "VERIFIED"
    overall_ok = (
        root_status == "PASS"
        and strict_status == "PASS"
        and physical_status == "PASS"
        and listener_status == "PASS"
        and approval_verified
    )

    if overall_ok:
        formal_status = "PASS"
    elif "FAIL" in (root_status, strict_status, physical_status, listener_status) or approval_report.get("approval_evidence_status") == "FAIL":
        formal_status = "FAIL"
    elif "BLOCK" in (root_status, strict_status, physical_status, listener_status):
        formal_status = "BLOCK"
    elif "NOT_VERIFIABLE" in (listener_status, approval_report.get("approval_evidence_status")):
        formal_status = "NOT_VERIFIABLE"
    else:
        formal_status = "NOT_RUN"

    return {
        "root_schema_status": root_status,
        "strict_gate_status": strict_status,
        "physical_evidence_status": physical_status,
        "listener_classification_status": listener_status,
        "formal_cutover_certification_status": formal_status,
        "gates": {
            "ROOT_SCHEMA_VALIDATION": root_status,
            "STRICT_SCHEMA_GATE": strict_status,
            "PHYSICAL_EVIDENCE_VALIDATION": physical_status,
            "LISTENER_CLASSIFICATION": listener_status,
            "FORMAL_CUTOVER_CERTIFICATION": formal_status,
        },
        "overall_cutover_certified": overall_ok,
        "root_schema_errors": root_errors,
        "strict_gate_errors": strict_errors,
        "physical_evidence_errors": physical_errors,
        "listener_errors": list(listener_report.get("errors") or []),
        "verified_files": verified_files,
        "supplement_verification": supplement_details,
        "approval_verification": approval_report,
        "decoupling_verification": decoupling_details,
        "component_smoke_scope": component_smoke_scopes,
        "listener_classification": listener_report,
    }


def _validate_tool_config_path(path: Path, *, label: str, forbid_artifacts: bool = False) -> tuple[bool, Path | None, str]:
    """Validate a tool configuration or manifest file path (reject symlinks/reparse points and optional `.artifacts`)."""
    if "\x00" in str(path):
        return False, None, f"{label}_NUL_BYTE_FORBIDDEN"
    if _is_reparse_point_or_symlink(path):
        return False, None, f"{label}_SYMLINK_OR_REPARSE_FORBIDDEN: '{path}'"
    if not path.exists():
        return False, None, f"{label}_NOT_FOUND: '{path}'"
    if not path.is_file():
        return False, None, f"{label}_NOT_A_FILE: '{path}'"
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        return False, None, f"{label}_RESOLVE_ERROR: {exc}"
    if forbid_artifacts and ".artifacts" in {part.lower() for part in resolved.parts}:
        return False, None, f"{label}_EPHEMERAL_ARTIFACTS_FORBIDDEN: '{path}'"
    return True, resolved, "OK"


def _resolve_cli_controlled_path(evidence_root: Path, raw_path: Path) -> Path:
    """Resolve CLI path: keep absolute/drive paths as-is; preserve raw `..` without lexical collapse;
    map clean relative paths under evidence_root unless they exist only at CWD outside evidence_root."""
    if raw_path.is_absolute() or raw_path.drive:
        return raw_path
    raw_str = str(raw_path)
    if ".." in re.split(r"[\\/]+", raw_str):
        return Path(os.getcwd()) / raw_path
    if os.path.lexists(str(evidence_root / raw_path)):
        return evidence_root / raw_path
    if os.path.lexists(raw_str):
        return Path(os.getcwd()) / raw_path
    return evidence_root / raw_path


def _run_merge_joint_cli(argv: list[str]) -> int:
    """Official CLI subcommand `merge-joint` to generate append-only cross-repo T01-T10 joint evidence read-only over sources."""
    parser = argparse.ArgumentParser(
        prog="validate_shared_infra_cutover.py merge-joint",
        description="Read-only merge of independent cross-repo decoupling evidence files (e.g. Hub 8 + AI-KB 2) into an append-only joint index inside --evidence-root.",
    )
    parser.add_argument("--evidence-root", type=Path, required=True, help="Controlled durable evidence root directory")
    parser.add_argument(
        "--source",
        action="append",
        required=True,
        help="Relative path inside --evidence-root to an immutable per-repo decoupling evidence JSON file (repeatable)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output path inside --evidence-root for the generated append-only joint index JSON (must not overwrite any source)",
    )
    parser.add_argument(
        "--historical-evidence-status",
        default="NOT_FOUND",
        help="Explicit historical evidence status (default: NOT_FOUND; never retroactively backfilled)",
    )
    parser.add_argument(
        "--runtime-config-binding",
        type=Path,
        default=None,
        help="Optional JSON file inside --evidence-root mapping source evidence_ref -> runtime_config_binding provenance",
    )
    parser.add_argument(
        "--epoch-compatibility",
        type=Path,
        default=None,
        help="Optional JSON file inside --evidence-root describing verified cross-epoch compatibility window",
    )
    parser.add_argument("--merged-at", default=None, help="Optional ISO-8601 UTC merged_at timestamp")
    parser.add_argument("--json", action="store_true", help="Output structured JSON merge summary")
    args = parser.parse_args(argv)

    ev_root = args.evidence_root
    if not ev_root.exists() or not ev_root.is_dir() or _is_reparse_point_or_symlink(ev_root):
        msg = f"MERGE_INVALID_EVIDENCE_ROOT: '{ev_root}'"
        print(json.dumps({"status": "FAIL", "error": msg}, indent=2) if args.json else f"ERROR: {msg}")
        return 1
    resolved_root = ev_root.resolve(strict=True)
    if ".artifacts" in {p.lower() for p in resolved_root.parts}:
        msg = f"MERGE_EPHEMERAL_EVIDENCE_ROOT_FORBIDDEN: '{ev_root}'"
        print(json.dumps({"status": "FAIL", "error": msg}, indent=2) if args.json else f"ERROR: {msg}")
        return 1

    bindings_map: dict[str, Any] = {}
    if args.runtime_config_binding is not None:
        b_path = _resolve_cli_controlled_path(resolved_root, args.runtime_config_binding)
        ok_b, resolved_b, _, b_reason = validate_controlled_file_path(
            resolved_root, b_path, label="MERGE_RUNTIME_CONFIG_BINDING"
        )
        if not ok_b or resolved_b is None:
            print(json.dumps({"status": "FAIL", "error": b_reason}, indent=2) if args.json else f"ERROR: {b_reason}")
            return 1
        bindings_map = json.loads(resolved_b.read_text(encoding="utf-8"))

    epoch_compat_obj: dict[str, Any] | None = None
    if args.epoch_compatibility is not None:
        ec_path = _resolve_cli_controlled_path(resolved_root, args.epoch_compatibility)
        ok_ec, resolved_ec, _, ec_reason = validate_controlled_file_path(
            resolved_root, ec_path, label="MERGE_EPOCH_COMPATIBILITY"
        )
        if not ok_ec or resolved_ec is None:
            print(json.dumps({"status": "FAIL", "error": ec_reason}, indent=2) if args.json else f"ERROR: {ec_reason}")
            return 1
        epoch_compat_obj = json.loads(resolved_ec.read_text(encoding="utf-8"))

    source_descriptors: list[dict[str, Any]] = []
    resolved_sources: set[Path] = set()
    for raw_src in args.source:
        src_ref = str(raw_src).strip().replace("\\", "/")
        ok_p, resolved_src, _, reason = resolve_controlled_evidence_path(resolved_root, src_ref)
        if not ok_p or resolved_src is None:
            msg = f"MERGE_SOURCE_INVALID: '{src_ref}' ({reason})"
            print(json.dumps({"status": "FAIL", "error": msg}, indent=2) if args.json else f"ERROR: {msg}")
            return 1
        resolved_sources.add(resolved_src)
        desc: dict[str, Any] = {
            "evidence_ref": src_ref,
            "sha256": sha256_file(resolved_src),
        }
        if src_ref in bindings_map and isinstance(bindings_map[src_ref], dict):
            desc["runtime_config_binding"] = bindings_map[src_ref]
        source_descriptors.append(desc)

    # Validate output path stays strictly inside evidence_root, no symlink/reparse/`.artifacts`, and never overwrites a source
    out_raw = args.output
    ok_out, cursor, out_rel_posix, out_reason = validate_controlled_target_path(
        ev_root, out_raw, label="MERGE_OUTPUT", must_exist=False
    )
    if not ok_out or cursor is None or not out_rel_posix:
        print(json.dumps({"status": "FAIL", "error": out_reason}, indent=2) if args.json else f"ERROR: {out_reason}")
        return 1
    if os.path.lexists(str(cursor)) and cursor.resolve(strict=True) in resolved_sources:
        msg = f"MERGE_OUTPUT_CANNOT_OVERWRITE_SOURCE: '{out_raw}'"
        print(json.dumps({"status": "FAIL", "error": msg}, indent=2) if args.json else f"ERROR: {msg}")
        return 1
    rel_out_parts = out_rel_posix.split("/")

    try:
        joint_doc = merge_cross_repo_decoupling_evidence(
            evidence_root=resolved_root,
            source_descriptors=source_descriptors,
            historical_evidence_status=args.historical_evidence_status,
            retroactive_backfill_claimed=False,
            merged_at=args.merged_at,
        )
    except Exception as exc:
        msg = f"MERGE_FAILED: {exc}"
        print(json.dumps({"status": "FAIL", "error": msg}, indent=2) if args.json else f"ERROR: {msg}")
        return 1

    if epoch_compat_obj is not None:
        joint_doc["epoch_compatibility"] = epoch_compat_obj

    cursor.parent.mkdir(parents=True, exist_ok=True)
    cursor.write_text(json.dumps(joint_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    out_sha = sha256_file(cursor)
    out_rel = "/".join(rel_out_parts)
    summary = {
        "status": "PASS",
        "output_ref": out_rel,
        "output_sha256": out_sha,
        "total_cases": joint_doc["summary"]["total_cases"],
        "tests_passed": joint_doc["summary"]["tests_passed"],
        "sources": [
            {
                "source_repo": s["source_repo"],
                "commit_sha": s["commit_sha"],
                "executed_at": s["executed_at"],
                "evidence_ref": s["evidence_ref"],
                "sha256": s["sha256"],
                "case_count": len(s["case_ids"]),
            }
            for s in joint_doc["sources"]
        ],
    }
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(f"status=PASS output_ref={out_rel} output_sha256={out_sha} total_cases={summary['total_cases']}")
    return 0


def _build_cli_boundary_failure_report(errors: list[str]) -> dict[str, Any]:
    return {
        "root_schema_status": "NOT_RUN",
        "strict_gate_status": "NOT_RUN",
        "physical_evidence_status": "FAIL",
        "listener_classification_status": "NOT_RUN",
        "formal_cutover_certification_status": "FAIL",
        "gates": {
            "ROOT_SCHEMA_VALIDATION": "NOT_RUN",
            "STRICT_SCHEMA_GATE": "NOT_RUN",
            "PHYSICAL_EVIDENCE_VALIDATION": "FAIL",
            "LISTENER_CLASSIFICATION": "NOT_RUN",
            "FORMAL_CUTOVER_CERTIFICATION": "FAIL",
        },
        "overall_cutover_certified": False,
        "root_schema_errors": [],
        "strict_gate_errors": [],
        "physical_evidence_errors": errors,
        "listener_errors": [],
        "verified_files": {},
        "supplement_verification": None,
        "approval_verification": {"approval_ref_declared": False, "approval_evidence_status": "NOT_RUN", "verification_mode": "MISSING"},
        "decoupling_verification": None,
        "component_smoke_scope": {},
        "listener_classification": None,
    }


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "merge-joint":
        return _run_merge_joint_cli(raw_argv[1:])

    parser = argparse.ArgumentParser(
        description=(
            "Validate STD-002 v2.0.0 shared-infra ownership snapshot, #/$defs/effective_gate, "
            "physical evidence, and listener observations. Use subcommand `merge-joint` to "
            "create an append-only cross-repo joint evidence index."
        )
    )
    parser.add_argument("snapshot", type=Path, help="Path to ownership transition snapshot JSON file")
    parser.add_argument(
        "--evidence-root",
        type=Path,
        default=None,
        help="Controlled durable evidence root directory (must not be inside .artifacts/)",
    )
    parser.add_argument(
        "--sha256-manifest",
        type=Path,
        default=None,
        help="Optional JSON mapping of relative evidence paths to expected SHA-256 hex digests",
    )
    parser.add_argument(
        "--supplement",
        type=Path,
        default=None,
        help="Optional append-only M5 supplement record JSON linking immutable original M5 SHA-256 (must stay inside --evidence-root in formal mode)",
    )
    parser.add_argument(
        "--original-m5",
        type=Path,
        default=None,
        help="Optional path to original immutable M5 record for direct SHA-256 verification (must stay inside --evidence-root in formal mode)",
    )
    parser.add_argument(
        "--listeners-json",
        type=Path,
        default=None,
        help="JSON file containing formal listener observation evidence (must stay inside --evidence-root in formal mode)",
    )
    parser.add_argument(
        "--approval-traceability-json",
        type=Path,
        default=None,
        help="Optional JSON file with owner_approval_traceability when --supplement is not used (must stay inside --evidence-root in formal mode)",
    )
    parser.add_argument(
        "--case-ownership-manifest",
        type=Path,
        default=None,
        help="Optional controlled task-level case ownership manifest JSON (defaults to verified Std-030 registry for shared-infra-decoupling-t01-t10)",
    )
    parser.add_argument(
        "--schema-precheck-only",
        action="store_true",
        help="Offline schema precheck mode only; NEVER certifies formal cutover (overall_cutover_certified stays False)",
    )
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH, help="Path to transition schema")
    parser.add_argument("--json", action="store_true", help="Output structured JSON report")
    args = parser.parse_args(raw_argv)

    # Validate tool config `--schema` (reject symlinks/reparse points; allowed outside evidence_root)
    ok_sc, resolved_schema, sc_err = _validate_tool_config_path(args.schema, label="SCHEMA_PATH", forbid_artifacts=False)
    if not ok_sc or resolved_schema is None:
        rep = _build_cli_boundary_failure_report([sc_err])
        print(json.dumps(rep, indent=2, ensure_ascii=False) if args.json else f"ERROR: {sc_err}")
        return 1

    if args.schema_precheck_only:
        ok_sn, resolved_sn, sn_err = _validate_tool_config_path(
            args.snapshot, label="PRECHECK_SNAPSHOT", forbid_artifacts=False
        )
        if not ok_sn or resolved_sn is None:
            rep = _build_cli_boundary_failure_report([sn_err])
            print(json.dumps(rep, indent=2, ensure_ascii=False) if args.json else f"ERROR: {sn_err}")
            return 1
        snapshot = json.loads(resolved_sn.read_text(encoding="utf-8"))
        report = validate_cutover_evidence(
            snapshot=snapshot,
            evidence_root=None,
            schema_path=resolved_schema,
        )
        precheck_ok = report["root_schema_status"] == "PASS" and report["strict_gate_status"] == "PASS"
        report["mode"] = "OFFLINE_SCHEMA_PRECHECK_ONLY"
        report["schema_precheck_passed"] = precheck_ok
        report["overall_cutover_certified"] = False
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print("mode=OFFLINE_SCHEMA_PRECHECK_ONLY (NOT FORMAL CERTIFICATION)")
            print(f"root_schema_status={report['root_schema_status']}")
            print(f"strict_gate_status={report['strict_gate_status']}")
            print(f"schema_precheck_passed={precheck_ok}")
            print("overall_cutover_certified=False")
        return 0 if precheck_ok else 1

    # Formal certification CLI mode (F10): enforce controlled-root containment & link safety on all durable credential inputs
    boundary_errors: list[str] = []
    ev_root = args.evidence_root
    cli_verified_digests: dict[str, tuple[str, str]] = {}

    if ev_root is not None:
        snap_cand = _resolve_cli_controlled_path(ev_root, args.snapshot)
        ok_snap, resolved_snap, rel_snap, snap_reason = validate_controlled_file_path(
            ev_root, snap_cand, label="CLI_SNAPSHOT"
        )
        if not ok_snap or resolved_snap is None:
            boundary_errors.append(f"CLI_CONTROLLED_INPUT_INVALID [snapshot]: {snap_reason}")
        elif rel_snap:
            cli_verified_digests[rel_snap] = ("snapshot", sha256_file(resolved_snap))
    else:
        ok_snap, resolved_snap, snap_reason = _validate_tool_config_path(
            args.snapshot, label="CLI_SNAPSHOT", forbid_artifacts=False
        )
        if not ok_snap or resolved_snap is None:
            boundary_errors.append(f"CLI_INPUT_INVALID [snapshot]: {snap_reason}")

    def _load_controlled_cli_json(
        raw_p: Path | None, label: str
    ) -> tuple[dict[str, Any] | list[Any] | None, Path | None, str | None]:
        if raw_p is None:
            return None, None, None
        if ev_root is not None:
            cand = _resolve_cli_controlled_path(ev_root, raw_p)
            ok_c, res_p, rel_p, reason_c = validate_controlled_file_path(ev_root, cand, label=f"CLI_{label.upper()}")
            if not ok_c or res_p is None:
                boundary_errors.append(f"CLI_CONTROLLED_INPUT_INVALID [{label}]: {reason_c}")
                return None, None, None
            if rel_p:
                cli_verified_digests[rel_p] = (label, sha256_file(res_p))
            return json.loads(res_p.read_text(encoding="utf-8")), res_p, rel_p
        ok_t, res_p, reason_t = _validate_tool_config_path(raw_p, label=f"CLI_{label.upper()}", forbid_artifacts=True)
        if not ok_t or res_p is None:
            boundary_errors.append(f"CLI_INPUT_INVALID [{label}]: {reason_t}")
            return None, None, None
        return json.loads(res_p.read_text(encoding="utf-8")), res_p, None

    # Tool-level manifest/plan inputs: reject symlinks/reparse points; reject `.artifacts` for durable sha256-manifest
    digests = None
    if args.sha256_manifest is not None:
        m_cand = _resolve_cli_controlled_path(ev_root, args.sha256_manifest) if ev_root is not None else args.sha256_manifest
        ok_m, res_m, m_err = _validate_tool_config_path(m_cand, label="CLI_SHA256_MANIFEST", forbid_artifacts=True)
        if not ok_m or res_m is None:
            boundary_errors.append(f"CLI_INPUT_INVALID [sha256-manifest]: {m_err}")
        else:
            digests = json.loads(res_m.read_text(encoding="utf-8"))

    case_ownership_manifest = None
    if args.case_ownership_manifest is not None:
        cm_cand = (
            _resolve_cli_controlled_path(ev_root, args.case_ownership_manifest)
            if ev_root is not None
            else args.case_ownership_manifest
        )
        ok_cm, res_cm, cm_err = _validate_tool_config_path(
            cm_cand, label="CLI_CASE_OWNERSHIP_MANIFEST", forbid_artifacts=(ev_root is not None)
        )
        if not ok_cm or res_cm is None:
            boundary_errors.append(f"CLI_INPUT_INVALID [case-ownership-manifest]: {cm_err}")
        else:
            case_ownership_manifest = json.loads(res_cm.read_text(encoding="utf-8"))

    supplement, _, _ = _load_controlled_cli_json(args.supplement, "supplement")
    approval_trace, _, _ = _load_controlled_cli_json(args.approval_traceability_json, "approval-traceability-json")
    listeners, _, _ = _load_controlled_cli_json(args.listeners_json, "listeners-json")

    for flag_label, loaded_obj in (
        ("sha256-manifest", digests),
        ("case-ownership-manifest", case_ownership_manifest),
        ("supplement", supplement),
        ("approval-traceability-json", approval_trace),
    ):
        if loaded_obj is not None and not isinstance(loaded_obj, dict):
            boundary_errors.append(
                f"CLI_INPUT_INVALID [{flag_label}]: JSON root must be an object (dict), got {type(loaded_obj).__name__}"
            )

    orig_m5_resolved_arg = args.original_m5
    if args.original_m5 is not None and ev_root is not None:
        orig_cand = _resolve_cli_controlled_path(ev_root, args.original_m5)
        ok_om, res_om, rel_om, om_reason = validate_controlled_file_path(ev_root, orig_cand, label="CLI_ORIGINAL_M5")
        if not ok_om or res_om is None:
            boundary_errors.append(f"CLI_CONTROLLED_INPUT_INVALID [original-m5]: {om_reason}")
        else:
            orig_m5_resolved_arg = res_om
            if rel_om:
                cli_verified_digests[rel_om] = ("original-m5", sha256_file(res_om))

    if boundary_errors:
        report = _build_cli_boundary_failure_report(boundary_errors)
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print("physical_evidence_status=FAIL")
            print("formal_cutover_certification_status=FAIL")
            print("overall_cutover_certified=False")
            for err in boundary_errors:
                print(f"  ERROR: {err}")
        return 1

    assert resolved_snap is not None
    snapshot = json.loads(resolved_snap.read_text(encoding="utf-8"))
    if not isinstance(snapshot, dict):
        report = _build_cli_boundary_failure_report(
            [f"CLI_INPUT_INVALID [snapshot]: JSON root must be an object (dict), got {type(snapshot).__name__}"]
        )
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print("physical_evidence_status=FAIL")
            print("formal_cutover_certification_status=FAIL")
            print("overall_cutover_certified=False")
        return 1

    report = validate_cutover_evidence(
        snapshot=snapshot,
        evidence_root=ev_root,
        evidence_digests=digests,
        supplement_record=supplement,
        original_m5_path=orig_m5_resolved_arg,
        listener_observations=listeners,
        approval_traceability=approval_trace,
        case_ownership_manifest=case_ownership_manifest,
        schema_path=resolved_schema,
    )

    # Cross-check CLI-supplied formal credential files against expected digests if indexed there
    if ev_root is not None and cli_verified_digests:
        combined_manifest: dict[str, str] = {}
        if isinstance(digests, dict):
            for k, v in digests.items():
                st, norm = classify_sha256(v)
                if st == "VALID" and norm:
                    combined_manifest[str(k).strip()] = norm
        if isinstance(supplement, dict) and isinstance(supplement.get("evidence_sha256"), dict):
            for k, v in supplement["evidence_sha256"].items():
                st, norm = classify_sha256(v)
                if st == "VALID" and norm:
                    combined_manifest.setdefault(str(k).strip(), norm)
        for rel_p, (lbl, act_sha) in cli_verified_digests.items():
            if rel_p in combined_manifest and combined_manifest[rel_p] != act_sha:
                report["physical_evidence_errors"].append(
                    f"CLI_CONTROLLED_INPUT_SHA256_MISMATCH [{lbl}]: '{rel_p}' expected={combined_manifest[rel_p]}, actual={act_sha}"
                )
                report["physical_evidence_status"] = "FAIL"
                report["formal_cutover_certification_status"] = "FAIL"
                report["gates"]["PHYSICAL_EVIDENCE_VALIDATION"] = "FAIL"
                report["gates"]["FORMAL_CUTOVER_CERTIFICATION"] = "FAIL"
                report["overall_cutover_certified"] = False

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"root_schema_status={report['root_schema_status']}")
        print(f"strict_gate_status={report['strict_gate_status']}")
        print(f"physical_evidence_status={report['physical_evidence_status']}")
        print(f"listener_classification_status={report['listener_classification_status']}")
        print(f"formal_cutover_certification_status={report['formal_cutover_certification_status']}")
        print(f"overall_cutover_certified={report['overall_cutover_certified']}")
        for err in (
            report["root_schema_errors"]
            + report["strict_gate_errors"]
            + report["physical_evidence_errors"]
            + report["listener_errors"]
        ):
            print(f"  ERROR: {err}")

    return 0 if report["overall_cutover_certified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
