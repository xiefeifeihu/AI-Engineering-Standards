#!/usr/bin/env python3
"""Formal Shared AI Infrastructure Ownership Cutover & Evidence Validator (STD-002 v2.0.0 / STD-033).

Separates three independent verification verdicts (never substituting Schema PASS for physical evidence PASS):
  1. root_schema_status       : Root compatibility validation against schemas/shared-infra-ownership-transition.schema.json
  2. strict_gate_status       : Strict formal gate validation against #/$defs/effective_gate
  3. physical_evidence_status : Controlled-root physical evidence verification (existence, readability,
                                path normalization, containment, symlink/escape blocking, SHA-256 digest match,
                                T01-T10 traceability, independent CPA/Ollama/Vault smoke verification,
                                rejection of ephemeral `.artifacts/` long-term refs, append-only M5 supplement
                                linkage, and 18317/18318 listener classification via check-shared-inference.py)

Zero host-specific absolute production paths are hardcoded. Callers supply `--evidence-root` explicitly.
Never fabricates Owner approvals, test executions, or runtime probes.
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

SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REQUIRED_T_CASES = [f"T{i:02d}" for i in range(1, 11)]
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


def _normalize_sha256(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if raw.lower().startswith("sha256:"):
        raw = raw[7:].strip()
    if not SHA256_RE.fullmatch(raw):
        return None
    return raw.lower()


def _is_valid_iso8601_utc(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    raw = value.strip()
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return False
    return dt.tzinfo is not None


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
      - symlinks / junctions anywhere along the path that escape `evidence_root` (or any symlink under root)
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

    # Walk every segment from evidence_root to target and reject symlinks/reparse points.
    cursor = resolved_root
    for seg in segments:
        cursor = cursor / seg
        if cursor.is_symlink():
            return False, None, None, f"EVIDENCE_REF_SYMLINK_FORBIDDEN: '{path_part}'"
        try:
            st_l = os.lstat(cursor)
            if hasattr(st_l, "st_file_attributes") and (st_l.st_file_attributes & 0x0400):
                # FILE_ATTRIBUTE_REPARSE_POINT (junction / symlink on Windows)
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

    # Support bundle files with `records` dict or list of `{record_id / id / component}` entries,
    # or `components` dict keyed by component name / locator.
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

    return False, None, f"EVIDENCE_RECORD_LOCATOR_NOT_FOUND: '{record_id}' in '{file_path.name}'"


def _verify_file_digest_if_indexed(
    rel_file_path: str,
    resolved_file: Path,
    expected_digests: dict[str, str],
) -> tuple[bool, str, str]:
    actual_sha = sha256_file(resolved_file)
    if not expected_digests:
        return False, actual_sha, f"MISSING_SHA256_MANIFEST_ENTRY: '{rel_file_path}'"
    expected_raw = expected_digests.get(rel_file_path)
    expected_sha = _normalize_sha256(expected_raw)
    if expected_sha is None:
        return False, actual_sha, f"MISSING_OR_INVALID_EXPECTED_SHA256: '{rel_file_path}'"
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


def validate_cutover_evidence(
    *,
    snapshot: dict[str, Any],
    evidence_root: Path | None = None,
    evidence_digests: dict[str, str] | None = None,
    supplement_record: dict[str, Any] | None = None,
    original_m5_path: Path | None = None,
    listener_observations: list[dict[str, Any]] | None = None,
    schema_path: Path = DEFAULT_SCHEMA_PATH,
) -> dict[str, Any]:
    """Validate a shared-infra ownership snapshot across three independent layers.

    Returns a structured verdict dictionary with separate:
      - `root_schema_status`: PASS | FAIL
      - `strict_gate_status`: PASS | FAIL
      - `physical_evidence_status`: PASS | FAIL | NOT_RUN
      - `listener_classification_status`: PASS | FAIL | NOT_RUN
      - `overall_cutover_certified`: bool (True ONLY when root + strict + physical + listeners(if provided) all PASS)
    """
    root_validator, strict_validator = _load_schema_validators(schema_path)

    root_errors = [f"ROOT_SCHEMA_ERROR: {e.message} (path={'/' .join(str(p) for p in e.absolute_path)})" for e in root_validator.iter_errors(snapshot)]
    strict_errors = [f"STRICT_GATE_ERROR: {e.message} (path={'/' .join(str(p) for p in e.absolute_path)})" for e in strict_validator.iter_errors(snapshot)]

    root_status = "PASS" if not root_errors else "FAIL"
    strict_status = "PASS" if not strict_errors else "FAIL"

    physical_errors: list[str] = []
    verified_files: dict[str, str] = {}
    supplement_details: dict[str, Any] | None = None
    listener_report: dict[str, Any] | None = None
    listener_status = "NOT_RUN"

    # 1. Optional listener classification via check-shared-inference.py (F02 integration)
    if listener_observations is not None:
        checker = _load_inference_checker()
        listener_report = checker.evaluate_legacy_port_listeners(listener_observations)
        # Also verify Cloud CPA official endpoint from snapshot
        cpa_ep = (
            snapshot.get("cloud_cpa_policy", {}).get("official_endpoint")
            if isinstance(snapshot, dict)
            else None
        )
        ok_cpa, cpa_reason = checker.validate_cloud_cpa_endpoint(str(cpa_ep or ""))
        if not ok_cpa:
            listener_report["passed"] = False
            listener_report["cloud_cpa_endpoint_error"] = cpa_reason
        listener_status = "PASS" if listener_report["passed"] else "FAIL"
        if not listener_report["passed"]:
            physical_errors.append(
                f"LISTENER_CLASSIFICATION_FAILED: tunnels={listener_report['forbidden_legacy_ssh_tunnel_ports']}, "
                f"reserved={len(listener_report['reserved_port_violations'])}, "
                f"unverified={len(listener_report['unverified_sources'])}"
            )

    if evidence_root is None:
        physical_status = "NOT_RUN"
        return {
            "root_schema_status": root_status,
            "strict_gate_status": strict_status,
            "physical_evidence_status": physical_status,
            "listener_classification_status": listener_status,
            "overall_cutover_certified": False,
            "root_schema_errors": root_errors,
            "strict_gate_errors": strict_errors,
            "physical_evidence_errors": physical_errors + ["PHYSICAL_EVIDENCE_NOT_RUN: evidence_root not provided; schema PASS does not certify cutover"],
            "verified_files": verified_files,
            "supplement_verification": supplement_details,
            "listener_classification": listener_report,
        }

    # Build expected SHA-256 index from caller argument and/or supplement_record.
    expected_digests: dict[str, str] = {}
    if evidence_digests:
        for k, v in evidence_digests.items():
            expected_digests[str(k).strip()] = str(v).strip()
    if supplement_record and isinstance(supplement_record.get("evidence_sha256"), dict):
        for k, v in supplement_record["evidence_sha256"].items():
            expected_digests.setdefault(str(k).strip(), str(v).strip())

    # 2. Verify append-only M5 supplement record linkage if provided.
    if supplement_record is not None:
        supplement_details = _verify_m5_supplement_record(
            supplement_record=supplement_record,
            snapshot=snapshot,
            evidence_root=evidence_root,
            original_m5_path=original_m5_path,
            errors=physical_errors,
        )

    # 3. Verify T01-T10 decoupling test physical evidence.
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
                _verify_decoupling_evidence_record(rec_obj, physical_errors)

    # 4. Verify independent CPA, Ollama, Vault component smoke evidence.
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

            # Reject reusing the exact same unpartitioned target (same file + same locator/None) across components.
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

            _verify_component_smoke_record(comp, rec_obj, physical_errors)
            # Also ensure record content itself is component-distinct (no identical cloned test_id/evidence record)
            rec_fp = json.dumps(rec_obj, sort_keys=True, ensure_ascii=False)
            if rec_fp in seen_record_fingerprints:
                physical_errors.append(
                    f"SMOKE_EVIDENCE_IDENTICAL_RECORD_REUSED: component '{comp}' duplicates '{seen_record_fingerprints[rec_fp]}'"
                )
            else:
                seen_record_fingerprints[rec_fp] = comp

    # 5. Verify Owner approval traceability (must not be auto-generated or missing).
    approvals = tc.get("owner_approvals", {}) if isinstance(tc, dict) else {}
    for dec_key in REQUIRED_EFFECTIVE_DECISIONS:
        if approvals.get(dec_key) != "OWNER_APPROVED":
            physical_errors.append(f"OWNER_APPROVAL_NOT_SATISFIED: {dec_key}={approvals.get(dec_key)!r}")

    physical_status = "PASS" if not physical_errors else "FAIL"
    overall_ok = (
        root_status == "PASS"
        and strict_status == "PASS"
        and physical_status == "PASS"
        and listener_status in ("PASS", "NOT_RUN")
    )

    return {
        "root_schema_status": root_status,
        "strict_gate_status": strict_status,
        "physical_evidence_status": physical_status,
        "listener_classification_status": listener_status,
        "overall_cutover_certified": overall_ok,
        "root_schema_errors": root_errors,
        "strict_gate_errors": strict_errors,
        "physical_evidence_errors": physical_errors,
        "verified_files": verified_files,
        "supplement_verification": supplement_details,
        "listener_classification": listener_report,
    }


def _verify_decoupling_evidence_record(rec: dict[str, Any], errors: list[str]) -> None:
    if rec.get("result") != "PASS" and rec.get("status") != "PASS":
        errors.append("DECOUPLING_RECORD_RESULT_NOT_PASS")
    if not _is_valid_iso8601_utc(rec.get("executed_at")):
        errors.append("DECOUPLING_RECORD_INVALID_EXECUTED_AT")
    if rec.get("suite_id") != "shared-infra-decoupling-t01-t10":
        errors.append(f"DECOUPLING_RECORD_SUITE_MISMATCH: {rec.get('suite_id')!r}")
    cases = rec.get("cases")
    if not isinstance(cases, list) or len(cases) < 10:
        errors.append("DECOUPLING_RECORD_CASES_INCOMPLETE: expected T01-T10 case entries")
        return
    found: dict[str, dict[str, Any]] = {}
    for item in cases:
        if not isinstance(item, dict):
            continue
        cid = item.get("case_id")
        if isinstance(cid, str):
            found[cid] = item
    for req_id in REQUIRED_T_CASES:
        entry = found.get(req_id)
        if entry is None:
            errors.append(f"DECOUPLING_CASE_MISSING: {req_id}")
            continue
        if entry.get("result") != "PASS" and entry.get("status") != "PASS":
            errors.append(f"DECOUPLING_CASE_NOT_PASS: {req_id}")
        if not _is_valid_iso8601_utc(entry.get("executed_at") or rec.get("executed_at")):
            errors.append(f"DECOUPLING_CASE_INVALID_TIMESTAMP: {req_id}")
        if not isinstance(entry.get("test_id"), str) or not entry["test_id"].strip():
            errors.append(f"DECOUPLING_CASE_MISSING_TEST_ID: {req_id}")


def _verify_component_smoke_record(expected_component: str, rec: dict[str, Any], errors: list[str]) -> None:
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
    if rec.get("result") != "PASS" and rec.get("status") != "PASS":
        errors.append(f"SMOKE_RECORD_RESULT_NOT_PASS [{expected_component}]")


def _verify_m5_supplement_record(
    *,
    supplement_record: dict[str, Any],
    snapshot: dict[str, Any],
    evidence_root: Path,
    original_m5_path: Path | None,
    errors: list[str],
) -> dict[str, Any]:
    """Validate append-only M5 supplement record binding original immutable M5 SHA-256 and fresh verification snapshot."""
    details: dict[str, Any] = {"valid": True}

    if supplement_record.get("record_type") != "M5_APPEND_ONLY_SUPPLEMENT":
        errors.append("M5_SUPPLEMENT_INVALID_RECORD_TYPE")
        details["valid"] = False

    if supplement_record.get("original_m5_immutable") is not True:
        errors.append("M5_SUPPLEMENT_MUTATION_FLAG_REQUIRED: original_m5_immutable must be true")
        details["valid"] = False

    if supplement_record.get("retroactive_backfill_claimed") is True:
        errors.append("M5_SUPPLEMENT_RETROACTIVE_BACKFILL_FORBIDDEN: new tests cannot retroactively certify historical missing evidence")
        details["valid"] = False

    orig_sha_declared = _normalize_sha256(supplement_record.get("original_m5_sha256"))
    if orig_sha_declared is None:
        errors.append("M5_SUPPLEMENT_INVALID_ORIGINAL_SHA256")
        details["valid"] = False

    if original_m5_path is not None:
        if not original_m5_path.exists() or not original_m5_path.is_file():
            errors.append(f"M5_ORIGINAL_FILE_NOT_FOUND: '{original_m5_path}'")
            details["valid"] = False
        else:
            actual_orig_sha = sha256_file(original_m5_path)
            details["actual_original_m5_sha256"] = actual_orig_sha
            if orig_sha_declared != actual_orig_sha:
                errors.append(
                    f"M5_ORIGINAL_SHA256_MISMATCH: declared={orig_sha_declared}, actual={actual_orig_sha}"
                )
                details["valid"] = False
    elif isinstance(supplement_record.get("original_m5_ref"), str):
        ok_p, resolved_orig, _, reason = resolve_controlled_evidence_path(
            evidence_root, supplement_record["original_m5_ref"]
        )
        if not ok_p or resolved_orig is None:
            errors.append(f"M5_ORIGINAL_REF_INVALID: {reason}")
            details["valid"] = False
        else:
            actual_orig_sha = sha256_file(resolved_orig)
            details["actual_original_m5_sha256"] = actual_orig_sha
            if orig_sha_declared != actual_orig_sha:
                errors.append(
                    f"M5_ORIGINAL_SHA256_MISMATCH: declared={orig_sha_declared}, actual={actual_orig_sha}"
                )
                details["valid"] = False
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

    owner_trace = supplement_record.get("owner_approval_traceability")
    if not isinstance(owner_trace, dict):
        errors.append("M5_SUPPLEMENT_MISSING_OWNER_APPROVAL_TRACEABILITY")
        details["valid"] = False
    else:
        if owner_trace.get("auto_generated") is not False:
            errors.append("M5_SUPPLEMENT_AUTO_GENERATED_APPROVAL_FORBIDDEN")
            details["valid"] = False
        orig_approval_ref = owner_trace.get("original_approval_ref")
        if not isinstance(orig_approval_ref, str) or not orig_approval_ref.strip():
            errors.append("M5_SUPPLEMENT_MISSING_ORIGINAL_APPROVAL_REF")
            details["valid"] = False

    # Verify verification snapshot SHA-256 matches the snapshot being evaluated if declared.
    snap_sha_declared = _normalize_sha256(supplement_record.get("verification_snapshot_sha256"))
    if snap_sha_declared is not None:
        canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        actual_snap_sha = hashlib.sha256(canonical).hexdigest().lower()
        details["actual_verification_snapshot_sha256"] = actual_snap_sha
        if snap_sha_declared != actual_snap_sha:
            errors.append(
                f"M5_VERIFICATION_SNAPSHOT_SHA256_MISMATCH: declared={snap_sha_declared}, actual={actual_snap_sha}"
            )
            details["valid"] = False

    return details


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate STD-002 v2.0.0 shared-infra ownership snapshot, #/$defs/effective_gate, and physical evidence."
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
        help="Optional JSON file with observed 18317/18318 listener records to classify via check-shared-inference.py",
    )
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA_PATH, help="Path to transition schema")
    parser.add_argument("--json", action="store_true", help="Output structured JSON report")
    args = parser.parse_args()

    snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
    digests = json.loads(args.sha256_manifest.read_text(encoding="utf-8")) if args.sha256_manifest else None
    supplement = json.loads(args.supplement.read_text(encoding="utf-8")) if args.supplement else None
    listeners = None
    if args.listeners_json:
        raw_l = json.loads(args.listeners_json.read_text(encoding="utf-8"))
        listeners = raw_l.get("listeners", []) if isinstance(raw_l, dict) else raw_l

    report = validate_cutover_evidence(
        snapshot=snapshot,
        evidence_root=args.evidence_root,
        evidence_digests=digests,
        supplement_record=supplement,
        original_m5_path=args.original_m5,
        listener_observations=listeners,
        schema_path=args.schema,
    )

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"root_schema_status={report['root_schema_status']}")
        print(f"strict_gate_status={report['strict_gate_status']}")
        print(f"physical_evidence_status={report['physical_evidence_status']}")
        print(f"listener_classification_status={report['listener_classification_status']}")
        print(f"overall_cutover_certified={report['overall_cutover_certified']}")
        for err in report["root_schema_errors"] + report["strict_gate_errors"] + report["physical_evidence_errors"]:
            print(f"  ERROR: {err}")

    return 0 if report["overall_cutover_certified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
