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
      - symlinks / junctions anywhere along the path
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
    if evidence_root.is_symlink():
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


def _verify_runtime_config_compatibility(
    *,
    source_label: str,
    runtime_config: dict[str, Any],
    snapshot: dict[str, Any],
    seen_epochs: dict[str, str],
    errors: list[str],
) -> None:
    if runtime_config.get("config_compatible") is False or runtime_config.get("incompatible_config_change") is True:
        errors.append(f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: marked incompatible")
    if runtime_config.get("legacy_tunnel_active") is True:
        errors.append(f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: legacy_tunnel_active=true")

    bridge_mode = runtime_config.get("bridge_mode")
    if bridge_mode is not None and str(bridge_mode).strip().upper() in ("LEGACY_SSH_TUNNEL", "SSH_TUNNEL", "DEPRECATED_18317_18318_SSH"):
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: forbidden bridge_mode={bridge_mode!r}"
        )

    contract_ver = runtime_config.get("standards_contract_version")
    if contract_ver is not None and not re.fullmatch(r"^3\.(?:[2-9]|[1-9][0-9]+)\.[0-9]+$", str(contract_ver).strip().lstrip("v")):
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: incompatible standards_contract_version={contract_ver!r}"
        )

    cpa_ep = runtime_config.get("cloud_cpa_endpoint")
    if cpa_ep is not None and str(cpa_ep).strip().rstrip("/") != OFFICIAL_CLOUD_CPA_ENDPOINT:
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: cloud_cpa_endpoint={cpa_ep!r} != {OFFICIAL_CLOUD_CPA_ENDPOINT!r}"
        )

    vault_ep = runtime_config.get("vault_endpoint")
    if vault_ep is not None and str(vault_ep).strip().rstrip("/") not in OFFICIAL_VAULT_ENDPOINTS:
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: vault_endpoint={vault_ep!r} invalid"
        )

    snap_state = snapshot.get("ownership_state") if isinstance(snapshot, dict) else None
    src_state = runtime_config.get("ownership_state")
    if src_state is not None and str(src_state).strip() not in ("TRANSITION", "EFFECTIVE"):
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: invalid ownership_state={src_state!r}"
        )
    elif snap_state == "EFFECTIVE" and src_state is not None and str(src_state).strip() not in ("TRANSITION", "EFFECTIVE"):
        errors.append(
            f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: incompatible ownership_state={src_state!r}"
        )

    for epoch_key in ("config_epoch", "compatibility_group"):
        if epoch_key in runtime_config and runtime_config[epoch_key] is not None:
            val = str(runtime_config[epoch_key]).strip()
            if not val:
                errors.append(f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: empty {epoch_key}")
            elif epoch_key in seen_epochs and seen_epochs[epoch_key] != val:
                errors.append(
                    f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{source_label}]: {epoch_key}={val!r} conflicts with prior source {seen_epochs[epoch_key]!r}"
                )
            else:
                seen_epochs[epoch_key] = val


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
) -> dict[str, Any]:
    """Verify append-only cross-repo joint T01-T10 evidence (e.g. Hub 8 + AI-KB 2) without requiring identical commits/timestamps."""
    sources = rec.get("sources")
    hist_status = str(rec.get("historical_evidence_status") or "UNSPECIFIED").strip()
    details: dict[str, Any] = {
        "mode": "CROSS_REPO_JOINT",
        "historical_evidence_status": hist_status,
        "current_reverification_status": "FAIL",
        "sources": [],
        "merged_case_sources": {},
        "applicability_scope": {},
    }

    if not isinstance(sources, list) or len(sources) == 0:
        errors.append("CROSS_REPO_JOINT_SOURCES_MISSING: 'sources' must be a non-empty list")
        return details

    merged_cases_by_id: dict[str, tuple[str, dict[str, Any], str | None]] = {}
    seen_epochs: dict[str, str] = {}
    source_timestamps: list[datetime] = []
    source_scope_rows: list[dict[str, Any]] = []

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

        # Runtime configuration compatibility verification
        rt_cfg = src_payload.get("runtime_config")
        if rt_cfg is None:
            rt_cfg = src_desc.get("runtime_config")
        if rt_cfg is not None:
            if not isinstance(rt_cfg, dict):
                errors.append(f"CROSS_REPO_INCOMPATIBLE_RUNTIME_CONFIG [{src_tag}]: runtime_config must be object")
            else:
                _verify_runtime_config_compatibility(
                    source_label=src_tag,
                    runtime_config=rt_cfg,
                    snapshot=snapshot,
                    seen_epochs=seen_epochs,
                    errors=errors,
                )

        src_cases = src_payload.get("cases")
        if not isinstance(src_cases, list) or len(src_cases) == 0:
            errors.append(f"CROSS_REPO_SOURCE_CASES_EMPTY [{src_tag}]")
            continue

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
                "commit_sha": src_commit,
                "executed_at": c_item.get("executed_at") or file_exec_at,
                "verdict": v_c,
                "evidence_ref": src_ref,
            }

        source_scope_rows.append(
            {
                "source_repo": src_repo,
                "commit_sha": src_commit,
                "executed_at": src_exec_at,
                "evidence_ref": src_ref,
                "sha256": actual_src_sha,
                "case_count": len(seen_in_this_source),
                "runtime_config": rt_cfg if isinstance(rt_cfg, dict) else None,
            }
        )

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
        "shared_config_epochs": seen_epochs,
        "historical_evidence_status": hist_status,
        "retroactive_backfill_claimed": False,
    }
    details["current_reverification_status"] = (
        "PASS"
        if len(merged_cases_by_id) == 10
        and all(v == "PASS" for _, _, v in merged_cases_by_id.values())
        and not errors
        else "FAIL"
    )
    return details


def _normalize_invariant_tokens(raw_invariants: Any) -> set[str]:
    if not isinstance(raw_invariants, list):
        return set()
    return {str(x).strip().lower() for x in raw_invariants if isinstance(x, str) and x.strip()}


def _verify_component_smoke_record(
    expected_component: str,
    rec: dict[str, Any],
    errors: list[str],
) -> dict[str, Any]:
    """Verify component smoke record result/status consistency and formal invariant proof scope (F05 / §12)."""
    scope_info: dict[str, Any] = {
        "component": expected_component,
        "verification_level": str(rec.get("verification_level") or "UNSPECIFIED").strip().upper(),
        "proof_scope": "UNKNOWN",
        "reused_acceptance_evidence_ref": rec.get("reused_acceptance_evidence_ref"),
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

    _, _, v_errs = evaluate_result_status_pair(rec, f"SMOKE_RECORD[{expected_component}]")
    errors.extend(v_errs)

    ver_level = scope_info["verification_level"]
    invariants = _normalize_invariant_tokens(rec.get("checked_invariants"))
    probe_endpoint = str(rec.get("probe_endpoint") or "").strip().lower()
    http_status = rec.get("http_status")

    # Detect explicit overclaims forbidden by STD-002 / §12
    if expected_component == "cpa":
        if http_status == 401 and rec.get("authorized_inference_verified") is True:
            errors.append(
                "SMOKE_OVERCLAIM_HTTP_401_NOT_AUTHORIZED_INFERENCE [cpa]: HTTP 401 only proves reachability and unauthenticated rejection, not authorized inference"
            )
            scope_info["proof_scope"] = "OVERCLAIMED_REACHABILITY"
            return scope_info
    elif expected_component == "ollama":
        if probe_endpoint == "/api/tags" and rec.get("inference_verified") is True:
            errors.append(
                "SMOKE_OVERCLAIM_TAGS_200_NOT_INFERENCE [ollama]: /api/tags HTTP 200 proves catalog readability only, not real inference"
            )
            scope_info["proof_scope"] = "OVERCLAIMED_REACHABILITY"
            return scope_info
    elif expected_component == "vault":
        liveness_only = invariants.issubset({"tcp_connect", "tcp", "systemd_active", "process_active"})
        if rec.get("invariants_verified") is True and (not invariants or liveness_only):
            errors.append(
                "SMOKE_OVERCLAIM_LIVENESS_NOT_VAULT_INVARIANTS [vault]: TCP + systemd active only proves liveness, not mTLS, monotonic revocation, and append-only audit"
            )
            scope_info["proof_scope"] = "OVERCLAIMED_REACHABILITY"
            return scope_info

    # Basic reachability alone cannot certify formal component invariants
    if ver_level == "BASIC_REACHABILITY" or rec.get("probe_only") is True:
        scope_info["proof_scope"] = "BASIC_REACHABILITY_ONLY"
        errors.append(
            f"SMOKE_BASIC_REACHABILITY_INSUFFICIENT_FOR_CERTIFICATION [{expected_component}]: "
            "basic reachability alone does not satisfy formal component invariant certification"
        )
        return scope_info

    # Check component-specific formal invariant coverage when declared or required
    if expected_component == "vault":
        if ver_level == "FORMAL_INVARIANT_VERIFICATION" or invariants:
            has_mtls = any("mtls" in t for t in invariants)
            has_revocation = any("revocation" in t for t in invariants)
            has_audit = any("audit" in t for t in invariants)
            if not (has_mtls and has_revocation and has_audit):
                scope_info["proof_scope"] = "INCOMPLETE_VAULT_INVARIANTS"
                errors.append(
                    "SMOKE_VAULT_INVARIANTS_INCOMPLETE [vault]: formal Vault verification requires mTLS, monotonic revocation, and append-only audit invariants"
                )
                return scope_info
            scope_info["proof_scope"] = "FORMAL_INVARIANT_VERIFIED"
            return scope_info
        scope_info["proof_scope"] = "UNSPECIFIED_SCOPE"
        errors.append(
            "SMOKE_VAULT_SCOPE_UNSPECIFIED [vault]: must declare verification_level=FORMAL_INVARIANT_VERIFICATION with mTLS, monotonic revocation, and append-only audit invariants"
        )
        return scope_info

    if expected_component == "cpa":
        if ver_level == "FORMAL_INVARIANT_VERIFICATION" and invariants:
            reachability_only = invariants.issubset({"http_401", "tcp_connect", "tcp", "unauthenticated_401"})
            if reachability_only:
                scope_info["proof_scope"] = "BASIC_REACHABILITY_ONLY"
                errors.append(
                    "SMOKE_CPA_REACHABILITY_ONLY [cpa]: HTTP 401 / TCP reachability alone cannot certify formal CPA component invariants"
                )
                return scope_info
            scope_info["proof_scope"] = "FORMAL_INVARIANT_VERIFIED"
            return scope_info
        scope_info["proof_scope"] = "UNSPECIFIED_SCOPE"
        errors.append(
            "SMOKE_CPA_SCOPE_UNSPECIFIED [cpa]: must declare verification_level=FORMAL_INVARIANT_VERIFICATION and checked_invariants"
        )
        return scope_info

    if expected_component == "ollama":
        if ver_level == "FORMAL_INVARIANT_VERIFICATION" and invariants:
            scope_info["proof_scope"] = "FORMAL_INVARIANT_VERIFIED"
            return scope_info
        scope_info["proof_scope"] = "UNSPECIFIED_SCOPE"
        errors.append(
            "SMOKE_OLLAMA_SCOPE_UNSPECIFIED [ollama]: must declare verification_level=FORMAL_INVARIANT_VERIFICATION and checked_invariants"
        )
        return scope_info

    scope_info["proof_scope"] = "FORMAL_INVARIANT_VERIFIED"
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
    if original_m5_path is not None:
        if not original_m5_path.exists() or not original_m5_path.is_file():
            errors.append(f"M5_ORIGINAL_FILE_NOT_FOUND: '{original_m5_path}'")
            details["valid"] = False
        else:
            actual_orig_sha = sha256_file(original_m5_path)
            details["actual_original_m5_sha256"] = actual_orig_sha
            if orig_sha_declared is not None:
                if orig_sha_declared != actual_orig_sha:
                    details["original_m5_sha256_state"] = "VALID_MISMATCH"
                    errors.append(
                        f"M5_ORIGINAL_SHA256_MISMATCH: declared={orig_sha_declared}, actual={actual_orig_sha}"
                    )
                    details["valid"] = False
                else:
                    details["original_m5_sha256_state"] = "VALID_MATCH"
    elif orig_m5_ref:
        ok_p, resolved_orig, _, reason = resolve_controlled_evidence_path(evidence_root, orig_m5_ref)
        if not ok_p or resolved_orig is None:
            errors.append(f"M5_ORIGINAL_REF_INVALID: {reason}")
            details["valid"] = False
        else:
            actual_orig_sha = sha256_file(resolved_orig)
            details["actual_original_m5_sha256"] = actual_orig_sha
            if orig_sha_declared is not None:
                if orig_sha_declared != actual_orig_sha:
                    details["original_m5_sha256_state"] = "VALID_MISMATCH"
                    errors.append(
                        f"M5_ORIGINAL_SHA256_MISMATCH: declared={orig_sha_declared}, actual={actual_orig_sha}"
                    )
                    details["valid"] = False
                else:
                    details["original_m5_sha256_state"] = "VALID_MATCH"
    else:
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

            component_smoke_scopes[comp] = _verify_component_smoke_record(comp, rec_obj, physical_errors)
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


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate STD-002 v2.0.0 shared-infra ownership snapshot, #/$defs/effective_gate, physical evidence, and listener observations."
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
        help="Optional append-only M5 supplement record JSON linking immutable original M5 SHA-256",
    )
    parser.add_argument(
        "--original-m5",
        type=Path,
        default=None,
        help="Optional path to original immutable M5 record for direct SHA-256 verification",
    )
    parser.add_argument(
        "--listeners-json",
        type=Path,
        default=None,
        help="JSON file containing formal listener observation evidence (collected_at, collector, scan_scope, collection_status, listeners)",
    )
    parser.add_argument(
        "--approval-traceability-json",
        type=Path,
        default=None,
        help="Optional JSON file with owner_approval_traceability when --supplement is not used",
    )
    parser.add_argument(
        "--schema-precheck-only",
        action="store_true",
        help="Offline schema precheck mode only; NEVER certifies formal cutover (overall_cutover_certified stays False)",
    )
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH, help="Path to transition schema")
    parser.add_argument("--json", action="store_true", help="Output structured JSON report")
    args = parser.parse_args()

    snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
    if args.schema_precheck_only:
        report = validate_cutover_evidence(
            snapshot=snapshot,
            evidence_root=None,
            schema_path=args.schema,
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

    digests = json.loads(args.sha256_manifest.read_text(encoding="utf-8")) if args.sha256_manifest else None
    supplement = json.loads(args.supplement.read_text(encoding="utf-8")) if args.supplement else None
    approval_trace = (
        json.loads(args.approval_traceability_json.read_text(encoding="utf-8"))
        if args.approval_traceability_json
        else None
    )
    listeners = json.loads(args.listeners_json.read_text(encoding="utf-8")) if args.listeners_json else None

    report = validate_cutover_evidence(
        snapshot=snapshot,
        evidence_root=args.evidence_root,
        evidence_digests=digests,
        supplement_record=supplement,
        original_m5_path=args.original_m5,
        listener_observations=listeners,
        approval_traceability=approval_trace,
        schema_path=args.schema,
    )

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
