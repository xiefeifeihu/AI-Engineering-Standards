#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Comprehensive automated test suite for Standards v3.0.0 Baseline, Sync, and Approval Governance.

Covers Section 12 test requirements:
  A. Schema Tests (all schemas valid, 12 templates conform, positive/negative samples)
  B. Document Collection & ENGINEERING_BASELINE Tests (17 checks, determinism, source conflicts)
  C. Standards Sync Tool Tests (discover, SemVer sort, annotated Tag, VERSION, CI gate, timeout, drift, untagged, downgrade, unpublished commit, promote, rollback)
  D. Approval Authenticity Tests (anti-self-approval, ChatGPT review binding, Owner chat approval binding, hash/commit invalidation)
  E. Cross-Platform Tests (no hardcoded local paths, cross-OS path normalization)
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from typing import Optional
from unittest.mock import patch
import jsonschema
import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.generate_engineering_baseline import (
    build_engineering_baseline,
    compute_deterministic_baseline_sha256,
    extract_scope_content,
    verify_baseline_semantic_facts,
    verify_current_candidate_pr_facts,
)
from tools.generate_handoff import (
    build_handoff_payload,
    write_handoff_files,
    verify_handoff_candidate_pr_facts,
    verify_handoff_semantic_facts,
)
from tools.release_evidence import (
    _find_latest_official_fallback,
    _query_compare_via_api_or_gh,
    _verify_local_git_tag_consistency,
    is_verified_released_evidence,
    load_release_evidence,
    resolve_release_evidence_path,
    verify_commit_ancestry,
    verify_git_tag,
    verify_github_ci_runs,
    verify_live_pr_identity,
    verify_single_github_run,
)
from tools.standards_sync.core import (
    analyze_consumer_impact,
    check_remote_main_ci,
    compare_versions_and_artifacts,
    discover_latest_official_tag,
    parse_semver,
    prepare_upgrade_candidate,
    promote_upgrade,
    acquire_transaction_lock,
    release_transaction_lock,
    detect_interrupted_transaction,
    execute_transactional_two_file_update,
    recover_interrupted_transaction,
    _validate_journal_target,
    rollback_lock,
    validate_upgrade_candidate,
    verify_project_lock,
)
from tools.validate_approval_contract import (
    compute_canonical_document_sha256,
    compute_markdown_body_sha256,
    validate_approval_record,
    verify_approval_event_provenance,
)
from tools.validate_documentation_collection_bridge import (
    run_collection_validation,
    validate_templates_directory,
)

SCHEMAS_DIR = ROOT / "schemas"
TEMPLATES_DOC_DIR = ROOT / "templates" / "documentation"
BASELINE_COMMIT = "5e17c0ef560ab8abafe880b988d70f85f380a104"
PROJECT_SOURCE_COMMIT = "9687f961b22df612c4311961e06fc1c1fd508c37"
BASELINE_TAG_OBJ = "2f4b4b54348a5ac8891e5a0b33c04635a27213a0"


def _copy_minimal_valid_project(dst: Path) -> str:
    """Copy AI-Engineering-Standards' own valid docs, manifest, VERSION, and lock into dst."""
    shutil.copy2(ROOT / "VERSION", dst / "VERSION")
    shutil.copy2(ROOT / "engineering-manifest.yaml", dst / "engineering-manifest.yaml")
    shutil.copy2(ROOT / "standards.lock.json", dst / "standards.lock.json")
    shutil.copy2(ROOT / "CHANGELOG.md", dst / "CHANGELOG.md")
    shutil.copytree(ROOT / "docs", dst / "docs")
    shutil.copytree(ROOT / "schemas", dst / "schemas")
    shutil.copytree(ROOT / "governance", dst / "governance")
    shutil.copytree(ROOT / "standards", dst / "standards")
    shutil.copytree(ROOT / "tools", dst / "tools")
    if (ROOT / ".github").exists():
        shutil.copytree(ROOT / ".github", dst / ".github")
    # Initialize git repo with all files
    subprocess.run(["git", "init", str(dst)], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(dst), "config", "user.email", "test@standards.local"], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(dst), "config", "user.name", "Standards Test"], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(dst), "add", "."], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(dst), "commit", "-m", "init"], capture_output=True, check=True)
    head = subprocess.run(
        ["git", "-C", str(dst), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout.strip()
    # Rebind document provenance to a commit that exists in this isolated fixture.
    for md in (dst / "docs").rglob("*.md"):
        txt = md.read_text(encoding="utf-8")
        if not txt.startswith("---\n"):
            continue
        parts = txt.split("---\n", 2)
        if len(parts) != 3:
            continue
        updated_frontmatter = re.sub(
            r'(?m)^source_commit:\s*"[0-9a-f]{40}"\s*$',
            f'source_commit: "{head}"',
            parts[1],
        )
        if updated_frontmatter != parts[1]:
            replaced = "---\n" + updated_frontmatter + "---\n" + parts[2]
            c_sha = compute_canonical_document_sha256(replaced)
            replaced = re.sub(
                r'(?m)^content_sha256:\s*(?:null|"[^"]+")\s*$',
                f'content_sha256: "{c_sha}"',
                replaced,
                count=1,
            )
            md.write_text(replaced, encoding="utf-8")

    # Commit the updated docs so that docs in repo match working tree.
    subprocess.run(["git", "-C", str(dst), "add", "docs"], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(dst), "commit", "-m", "update docs source commit"], capture_output=True, check=True)

    # Give this isolated fixture a local origin/main and a truthful time-bound snapshot.
    branch = subprocess.run(
        ["git", "-C", str(dst), "branch", "--show-current"],
        capture_output=True, text=True, encoding="utf-8", check=True,
    ).stdout.strip()
    snapshot_head = subprocess.run(
        ["git", "-C", str(dst), "rev-parse", "HEAD"],
        capture_output=True, text=True, encoding="utf-8", check=True,
    ).stdout.strip()
    snapshot_epoch = int(subprocess.run(
        ["git", "-C", str(dst), "show", "-s", "--format=%ct", "HEAD"],
        capture_output=True, text=True, encoding="utf-8", check=True,
    ).stdout.strip())
    captured_at = datetime.fromtimestamp(snapshot_epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    future_commit_date = datetime.fromtimestamp(snapshot_epoch + 2, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    remote_path = dst.parent / (dst.name + "-origin.git")
    subprocess.run(["git", "init", "--bare", str(remote_path)], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(dst), "remote", "add", "origin", str(remote_path)], capture_output=True, check=True)
    subprocess.run(
        ["git", "-C", str(dst), "push", "origin", "HEAD:refs/heads/main"],
        capture_output=True, check=True,
    )

    def replace_section_line(
        text: str,
        section_start: str,
        section_end: Optional[str],
        line_prefix: str,
        replacement: str,
        label: str,
    ) -> str:
        lines = text.splitlines()
        starts = [i for i, line in enumerate(lines) if line.startswith(section_start)]
        if len(starts) != 1:
            raise AssertionError(f"Fixture section missing or duplicated: {label}")
        start = starts[0]
        if section_end is None:
            ends = [i for i in range(start + 1, len(lines)) if lines[i].startswith("### ")]
        else:
            ends = [i for i in range(start + 1, len(lines)) if lines[i].startswith(section_end)]
        end = ends[0] if ends else len(lines)
        matches = [i for i in range(start, end) if lines[i].startswith(line_prefix)]
        if len(matches) != 1:
            raise AssertionError(f"Fixture field missing or duplicated: {label} (count={len(matches)})")
        lines[matches[0]] = replacement
        return "\n".join(lines) + "\n"

    def refresh_frontmatter_digest(text: str) -> str:
        parts = text.split("---\n", 2)
        if len(parts) != 3:
            raise AssertionError("Fixture document frontmatter is malformed")
        metadata_lines = parts[1].splitlines()
        digest_indexes = [i for i, line in enumerate(metadata_lines) if line.startswith("content_sha256:")]
        if len(digest_indexes) != 1:
            raise AssertionError("Fixture document content_sha256 field is missing or duplicated")
        digest = compute_canonical_document_sha256(text)
        metadata_lines[digest_indexes[0]] = f'content_sha256: "{digest}"'
        return "---\n" + "\n".join(metadata_lines) + "\n---\n" + parts[2]

    tick = chr(96)
    baseline_path = dst / "docs" / "当前权威基线.md"
    baseline_text = baseline_path.read_text(encoding="utf-8")
    baseline_text = replace_section_line(
        baseline_text, "## 8. Git 分支及 Commit 身份", "## 9.",
        "- **当前分支", "- **当前分支 (" + tick + "branch" + tick + ")**：" + tick + branch + tick,
        "baseline branch",
    )
    baseline_text = replace_section_line(
        baseline_text, "## 8. Git 分支及 Commit 身份", "## 9.",
        "- **本地 HEAD", "- **本地 HEAD (" + tick + "local_head" + tick + ")**：" + tick + snapshot_head + tick,
        "baseline local_head",
    )
    baseline_text = replace_section_line(
        baseline_text, "## 8. Git 分支及 Commit 身份", "## 9.",
        "- **远端 main", "- **远端 main (" + tick + "remote_main_head" + tick + ")**：" + tick + snapshot_head + tick,
        "baseline remote_main_head",
    )
    if "### 19.3 Std-019 正式发布收口事实与治理追踪" in baseline_text:
        baseline_text = replace_section_line(
            baseline_text, "### 19.3 Std-019 正式发布收口事实与治理追踪", None,
            "  7. **当前分支与 HEAD**：",
            "  7. **当前分支与 HEAD**：分支 " + tick + branch + tick + "，本地 HEAD " + tick + snapshot_head + tick + "，worktree_clean=true。",
            "baseline current branch summary",
        )
        baseline_text = replace_section_line(
            baseline_text, "### 19.3 Std-019 正式发布收口事实与治理追踪", None,
            "  9. **Git 快照观测时间**：",
            "  9. **Git 快照观测时间**：" + tick + captured_at + tick + "（快照有效时间 24 小时；过期事实标记 STALE 或 NOT_VERIFIABLE）。",
            "baseline capture time",
        )
    else:
        baseline_text = replace_section_line(
            baseline_text, "## 9. 最近 CI 事实", "### 9.",
            "- **2. Git 快照观测时间",
            "- **2. Git 快照观测时间 (" + tick + "git_snapshot_observed_at" + tick + ")**：" + tick + captured_at + tick + "（有效时效：24 小时；快照状态：" + tick + "FRESH" + tick + "）",
            "baseline capture time",
        )
    if "(CURRENT_CANDIDATE_PR)" in baseline_text:
        released_heading = "## 19. 正式发布状态与消费端适用范围 (CURRENT_CANDIDATE_PR)"
        released = released_heading in baseline_text
        heading = released_heading if released else "## 19. 当前候选状态与消费端试点 (CURRENT_CANDIDATE_PR)"
        label = "- **发布提交" if released else "- **当前候选 Commit"
        baseline_text = replace_section_line(
            baseline_text, heading, None, label,
            label + " (" + tick + "candidate_commit" + tick + ")**：" + tick + snapshot_head + tick,
            "baseline candidate_commit",
        )
    baseline_text = refresh_frontmatter_digest(baseline_text)
    baseline_path.write_text(baseline_text, encoding="utf-8")

    handoff_path = dst / "docs" / "CROSS-SESSION-HANDOFF.md"
    handoff_text = handoff_path.read_text(encoding="utf-8")
    handoff_lines = handoff_text.splitlines()
    capture_indexes = [i for i, line in enumerate(handoff_lines) if line.startswith("CAPTURED_AT=")]
    if len(capture_indexes) != 1:
        raise AssertionError("Fixture handoff CAPTURED_AT is missing or duplicated")
    handoff_lines[capture_indexes[0]] = f"CAPTURED_AT={captured_at}"
    handoff_text = "\n".join(handoff_lines) + "\n"
    handoff_text = replace_section_line(
        handoff_text, "## 1. 当前 Git 状态与分支身份", "## 2.",
        "- **当前分支", "- **当前分支 (" + tick + "branch" + tick + ")**：" + tick + branch + tick,
        "handoff branch",
    )
    handoff_text = replace_section_line(
        handoff_text, "## 1. 当前 Git 状态与分支身份", "## 2.",
        "- **当前快照 Commit", "- **当前快照 Commit (" + tick + "snapshot_commit" + tick + ")**：" + tick + snapshot_head + tick,
        "handoff snapshot commit",
    )
    handoff_text = replace_section_line(
        handoff_text, "## 1. 当前 Git 状态与分支身份", "## 2.",
        "- **本地 HEAD", "- **本地 HEAD (" + tick + "local_head" + tick + ")**：" + tick + snapshot_head + tick,
        "handoff local head",
    )
    handoff_text = replace_section_line(
        handoff_text, "## 1. 当前 Git 状态与分支身份", "## 2.",
        "- **远端 main", "- **远端 main (" + tick + "remote_head" + tick + ")**：" + tick + snapshot_head + tick,
        "handoff remote main",
    )
    handoff_text = refresh_frontmatter_digest(handoff_text)
    handoff_path.write_text(handoff_text, encoding="utf-8")

    subprocess.run(["git", "-C", str(dst), "add", "docs"], capture_output=True, check=True)
    commit_env = os.environ.copy()
    commit_env["GIT_AUTHOR_DATE"] = future_commit_date
    commit_env["GIT_COMMITTER_DATE"] = future_commit_date
    subprocess.run(
        ["git", "-C", str(dst), "commit", "-m", "bind Git snapshot facts to isolated fixture"],
        capture_output=True, check=True, env=commit_env,
    )
    return head



class FakeResponse:
    def __init__(self, data: dict):
        self.data = json.dumps(data).encode("utf-8")
    def read(self):
        return self.data
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass

class TestBaselineSyncAndApprovalGovernance(unittest.TestCase):
    # =========================================================================
    # A. Schema Tests
    # =========================================================================
    def test_a1_all_schemas_valid_and_manifest_schemas_unified(self) -> None:
        schema_files = sorted(SCHEMAS_DIR.glob("*.schema.json"))
        self.assertGreaterEqual(len(schema_files), 31)
        for sf in schema_files:
            data = json.loads(sf.read_text(encoding="utf-8"))
            jsonschema.validators.validator_for(data).check_schema(data)
        # Byte-level identity check between schemas/ and governance/
        m1 = (SCHEMAS_DIR / "engineering-manifest.schema.json").read_bytes()
        m2 = (ROOT / "governance" / "engineering-manifest-schema.json").read_bytes()
        self.assertEqual(m1, m2, "schemas/ and governance/ manifest schemas must be byte-level identical")

    def test_a2_all_12_templates_conform_to_schema(self) -> None:
        doc_schema = json.loads((SCHEMAS_DIR / "documentation-metadata.schema.json").read_text(encoding="utf-8"))
        errs = validate_templates_directory(TEMPLATES_DOC_DIR, doc_schema)
        self.assertEqual(errs, [], f"Template validation errors: {errs}")
        templates = list(TEMPLATES_DOC_DIR.glob("*.template.md"))
        self.assertEqual(len(templates), 12)

    def test_a3_positive_samples_for_all_new_schemas(self) -> None:
        # 1. standards-lock.schema.json
        lock_schema = json.loads((SCHEMAS_DIR / "standards-lock.schema.json").read_text(encoding="utf-8"))
        root_lock = json.loads((ROOT / "standards.lock.json").read_text(encoding="utf-8"))
        jsonschema.validate(instance=root_lock, schema=lock_schema)

        # 2. engineering-baseline.schema.json
        ok, errs, payload, _ = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-05T10:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
        )
        self.assertTrue(ok, f"Baseline build failed: {errs}")
        eb_schema = json.loads((SCHEMAS_DIR / "engineering-baseline.schema.json").read_text(encoding="utf-8"))
        jsonschema.validate(instance=payload, schema=eb_schema)

        # 3. consumer-validation-evidence.schema.json
        evidence_schema = json.loads((SCHEMAS_DIR / "consumer-validation-evidence.schema.json").read_text(encoding="utf-8"))
        evidence_template = json.loads(
            (ROOT / "templates" / "consumer-project" / "consumer-validation-evidence.template.json").read_text(encoding="utf-8")
        )
        jsonschema.validate(instance=evidence_template, schema=evidence_schema)
        bad_evidence = dict(evidence_template)
        bad_evidence["consumer_commit"] = "short-sha"
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_evidence, schema=evidence_schema)

        # 3. cross-session-handoff.schema.json
        h_ok, h_errs, h_payload, _ = build_handoff_payload(
            project_root=ROOT,
            task_id="STANDARDS-BASELINE-SYNC-GOVERNANCE-IMPLEMENTATION-001",
            version="3.0.0",
            captured_at="2026-11-05T10:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            standards_root=ROOT,
        )
        self.assertTrue(h_ok, f"Handoff build failed: {h_errs}")
        h_schema = json.loads((SCHEMAS_DIR / "cross-session-handoff.schema.json").read_text(encoding="utf-8"))
        jsonschema.validate(instance=h_payload, schema=h_schema)

    def test_a4_negative_samples_blocked_including_historical_archive(self) -> None:
        doc_schema = json.loads((SCHEMAS_DIR / "documentation-metadata.schema.json").read_text(encoding="utf-8"))
        # HISTORICAL_ARCHIVE must be rejected as a formal document_type
        bad_hist = {
            "document_id": "DOC-HIST-001",
            "document_version": "1.0.0",
            "project_id": "ai-engineering-standards",
            "document_type": "HISTORICAL_ARCHIVE",
            "status": "ARCHIVED",
            "applies_to_release": "v2.11.0",
            "last_updated": "2026-11-05",
            "change_summary": "Legacy type test",
            "primary_entrypoint": False,
        }
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_hist, schema=doc_schema)

        # ARCHIVED doc with primary_entrypoint=True must be rejected by schema allOf
        bad_archived_primary = dict(bad_hist)
        bad_archived_primary["document_type"] = "DECISION_RECORD"
        bad_archived_primary["primary_entrypoint"] = True
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad_archived_primary, schema=doc_schema)

    # =========================================================================
    # B. Document Collection & ENGINEERING_BASELINE Tests
    # =========================================================================
    def test_b0_repository_docs_collection_passes(self) -> None:
        ok, errs = run_collection_validation(project_root=ROOT, standards_root=ROOT, check_templates=True)
        self.assertTrue(ok, f"Repository docs collection failed: {errs}")

    def test_b1_delete_document_index_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            (dst / "docs" / "DOCUMENT-INDEX.md").unlink()
            ok, errs = run_collection_validation(project_root=dst, standards_root=ROOT)
            self.assertFalse(ok)
            self.assertTrue(any("MISSING_DOCUMENT_INDEX" in e for e in errs), f"Got: {errs}")

    def test_b2_delete_engineering_baseline_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            (dst / "docs" / "当前权威基线.md").unlink()
            ok, errs = run_collection_validation(project_root=dst, standards_root=ROOT)
            self.assertFalse(ok)
            self.assertTrue(any("MISSING_ENGINEERING_BASELINE" in e for e in errs), f"Got: {errs}")

    def test_b3_missing_unique_primary_entrypoint_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            p = dst / "docs" / "API-CONTRACT.md"
            p.write_text(p.read_text(encoding="utf-8").replace("primary_entrypoint: true", "primary_entrypoint: false"), encoding="utf-8")
            ok, errs = run_collection_validation(project_root=dst, standards_root=ROOT)
            self.assertFalse(ok)
            self.assertTrue(any("MISSING_ACTIVE_PRIMARY_ENTRYPOINT" in e and "API_CONTRACT" in e for e in errs), f"Got: {errs}")

    def test_b4_multiple_primary_entrypoints_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            p = dst / "docs" / "API-CONTRACT.md"
            dup = dst / "docs" / "API-CONTRACT-DUP.md"
            dup.write_text(
                p.read_text(encoding="utf-8").replace("DOC-STANDARDS-API-CONTRACT", "DOC-STANDARDS-API-CONTRACT-DUP"),
                encoding="utf-8",
            )
            ok, errs = run_collection_validation(project_root=dst, standards_root=ROOT)
            self.assertFalse(ok)
            self.assertTrue(any("MULTIPLE_ACTIVE_PRIMARY_ENTRYPOINTS" in e and "API_CONTRACT" in e for e in errs), f"Got: {errs}")

    def test_b5_broken_markdown_link_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            p = dst / "docs" / "PRODUCT-BASELINE.md"
            p.write_text(p.read_text(encoding="utf-8") + "\nSee [missing](./DOES-NOT-EXIST.md)\n", encoding="utf-8")
            ok, errs = run_collection_validation(project_root=dst, standards_root=ROOT)
            self.assertFalse(ok)
            self.assertTrue(any("BROKEN_MARKDOWN_LINK" in e for e in errs), f"Got: {errs}")

    def test_b6_broken_markdown_anchor_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            p = dst / "docs" / "PRODUCT-BASELINE.md"
            p.write_text(p.read_text(encoding="utf-8") + "\nSee [bad anchor](./API-CONTRACT.md#non-existent-heading-xyz)\n", encoding="utf-8")
            ok, errs = run_collection_validation(project_root=dst, standards_root=ROOT)
            self.assertFalse(ok)
            self.assertTrue(any("BROKEN_MARKDOWN_ANCHOR" in e for e in errs), f"Got: {errs}")

    def test_b7_wrong_project_id_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            p = dst / "docs" / "PRODUCT-BASELINE.md"
            p.write_text(
                p.read_text(encoding="utf-8").replace('project_id: "ai-engineering-standards"', 'project_id: "wrong-project-id"'),
                encoding="utf-8",
            )
            ok, errs = run_collection_validation(project_root=dst, standards_root=ROOT)
            self.assertFalse(ok)
            self.assertTrue(any("PROJECT_ID_MISMATCH" in e for e in errs), f"Got: {errs}")

    def test_b8_archived_doc_marked_as_primary_entrypoint_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            arch_dir = dst / "docs" / "archive" / "v2.11.0"
            arch_dir.mkdir(parents=True, exist_ok=True)
            p = dst / "docs" / "DECISION-RECORD.md"
            arch_file = arch_dir / "OLD-DECISION.md"
            arch_file.write_text(
                p.read_text(encoding="utf-8")
                .replace("DOC-STANDARDS-DECISION-RECORD", "DOC-OLD-DECISION")
                .replace('status: "ACTIVE"', 'status: "ARCHIVED"'),
                encoding="utf-8",
            )
            ok, errs = run_collection_validation(project_root=dst, standards_root=ROOT)
            self.assertFalse(ok)
            self.assertTrue(any("ARCHIVED_DOC_CANNOT_BE_PRIMARY" in e for e in errs), f"Got: {errs}")

    def test_b9_missing_approval_evidence_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            p = dst / "docs" / "PRODUCT-BASELINE.md"
            from tools.validate_approval_contract import compute_canonical_document_sha256
            txt = (
                p.read_text(encoding="utf-8")
                .replace('approval_status: "IN_REVIEW"', 'approval_status: "OWNER_APPROVED"')
                .replace('status: "IN_REVIEW"', 'status: "ACTIVE"')
            )
            c_sha = compute_canonical_document_sha256(txt)
            txt = re.sub(r'content_sha256:\s*"[^"]+"', f'content_sha256: "{c_sha}"', txt)
            p.write_text(txt, encoding="utf-8")
            ok, errs = run_collection_validation(project_root=dst, standards_root=ROOT)
            self.assertFalse(ok)
            self.assertTrue(any("MISSING_APPROVAL_EVIDENCE" in e for e in errs), f"Got: {errs}")

    def test_b10_inconsistent_or_unverifiable_source_commit_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            # Create a second commit in dst so it is verifiable in git but mismatches other docs
            (dst / "VERSION").write_text("9.9.9\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(dst), "add", "VERSION"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(dst), "commit", "--allow-empty", "-m", "second"], capture_output=True, check=True)
            second_head = subprocess.run(
                ["git", "-C", str(dst), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            ).stdout.strip()
            p = dst / "docs" / "PRODUCT-BASELINE.md"
            txt = p.read_text(encoding="utf-8")
            import re
            txt = re.sub(r'source_commit: "[0-9a-f]{40}"', f'source_commit: "{second_head}"', txt)
            p.write_text(txt, encoding="utf-8")
            ok, errs = run_collection_validation(project_root=dst, standards_root=ROOT)
            self.assertFalse(ok)
            self.assertTrue(any("SOURCE_COMMIT_MISMATCH" in e for e in errs), f"Got: {errs}")

    def test_b11_engineering_baseline_deterministic_and_conflict_blocked(self) -> None:
        # 1. Determinism across different timestamps
        ok1, _, p1, _ = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-05T08:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
        )
        ok2, _, p2, _ = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-05T19:59:59Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
        )
        self.assertTrue(ok1 and ok2)
        assert p1 is not None and p2 is not None
        self.assertEqual(p1["content_sha256"], p2["content_sha256"])

        # 2. Source conflict blocks generation
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            # Introduce version conflict between standards.lock.json and engineering-manifest.yaml
            lk = json.loads((dst / "standards.lock.json").read_text(encoding="utf-8"))
            lk["version"] = "9.9.9"
            (dst / "standards.lock.json").write_text(json.dumps(lk), encoding="utf-8")
            ok_conflict, c_errs, _, _ = build_engineering_baseline(project_root=dst, standards_root=ROOT)
            self.assertFalse(ok_conflict)
            self.assertTrue(any("BASELINE_CONFLICT_STANDARDS_VERSION" in e for e in c_errs), f"Got: {c_errs}")

        # 3. Verify semantic negative checks on baseline
        baseline_fixture = """
## 9. 最近 CI 事实
- **核验状态 (`verification_status`)**：`PASS`
- 1. 基线生成源 Commit (`source_commit`)：`9687f961b22df612c4311961e06fc1c1fd508c37`
- 3. 最近一次已验证 CI Commit (`last_verified_ci_commit`)：`4538b8ba29cb9413782c4197e73bddab64849d82`
- 4. 代码候选 Commit (`candidate_commit`)：`60a03bc1ca03e03ad1e88f3036ec06bcbe748837`
- 5. 文档快照 Commit (`snapshot_commit`)：`4538b8ba29cb9413782c4197e73bddab64849d82`
- 事实说明：PR CI 已通过 (Run: 42783497089 Push / 42783504258 PR #9 双平台 PASS, 216 tests)，等待合并及 main CI 和 Tag 重建

## 19. 当前候选状态与消费端试点
  - 远端旧 Tag v3.0.0 已删除 (OLD_TAG_DELETED=true)，新 Tag 尚未创建。
  3. **最近一次已经验证的 CI Commit (`last_verified_ci_commit`)**：`4538b8ba29cb9413782c4197e73bddab64849d82`（Run 42783497089 Push / Run 42783504258 PR #9 双平台全绿，216 tests PASS）。
  4. **代码候选 Commit (`code_candidate_commit`)**：`60a03bc1ca03e03ad1e88f3036ec06bcbe748837`
  PR 状态：DRAFT
  发布流程状态：IN_PROGRESS
"""
        # Negative 1: Old CI Run ID fails
        self.assertTrue(bool(verify_baseline_semantic_facts(baseline_fixture, {"ci_run_id": "42772211734"})))
        # Negative 2: Wrong CI Commit fails
        self.assertTrue(bool(verify_baseline_semantic_facts(baseline_fixture, {"ci_commit": "1111111111111111111111111111111111111111"})))
        # Negative 3: PASS changed to NOT_VERIFIABLE fails
        self.assertTrue(bool(verify_baseline_semantic_facts(baseline_fixture, {"ci_status": "NOT_VERIFIABLE"})))
        # Negative 4: 216 tests changed to 215 tests fails
        self.assertTrue(bool(verify_baseline_semantic_facts(baseline_fixture, {"test_count": 215})))
        # Negative 5: Old candidate commit fails
        self.assertTrue(bool(verify_baseline_semantic_facts(baseline_fixture, {"candidate_commit": "c52f97a52c9080bc76e05684f996fd89653e1fa8"})))
        # Negative 6: Old tag status changed to not deleted fails
        self.assertTrue(bool(verify_baseline_semantic_facts(baseline_fixture, {"old_tag_deleted": False})))

    def test_b12_release_evidence_verify_only_integrity_and_12_cli_negative_checks(self) -> None:
        """STD-034 / STD-035: Comprehensive verification of release evidence single-source
        and 12 real CLI negative checks + proof test against self-proving markdown modification.
        """
        evidence_file = ROOT / "docs" / "release-evidence" / "v3.0.0-reissue.json"
        self.assertTrue(evidence_file.exists(), f"Evidence file missing: {evidence_file}")
        valid_ev_data = json.loads(evidence_file.read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp = Path(tmp_dir)

            # --- Negative 1: Missing evidence file blocks verify-only ---
            non_existent_ev = tmp / "missing-evidence.json"
            res = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "generate_engineering_baseline.py"), "--project-root", str(ROOT), "--release-evidence", str(non_existent_ev), "--verify-only"],
                capture_output=True, text=True, encoding="utf-8"
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("RELEASE_EVIDENCE_NOT_FOUND", res.stdout + res.stderr)

            res_h = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "generate_handoff.py"), "--project-root", str(ROOT), "--release-evidence", str(non_existent_ev), "--verify-only"],
                capture_output=True, text=True, encoding="utf-8"
            )
            self.assertNotEqual(res_h.returncode, 0)
            self.assertIn("RELEASE_EVIDENCE_NOT_FOUND", res_h.stdout + res_h.stderr)

            # --- Negative 2: Corrupted evidence JSON blocks verify-only ---
            corrupt_ev = tmp / "corrupt-evidence.json"
            corrupt_ev.write_text("{bad_json: True", encoding="utf-8")
            res_c = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "generate_engineering_baseline.py"), "--project-root", str(ROOT), "--release-evidence", str(corrupt_ev), "--verify-only"],
                capture_output=True, text=True, encoding="utf-8"
            )
            self.assertNotEqual(res_c.returncode, 0)
            self.assertIn("RELEASE_EVIDENCE_CORRUPT", res_c.stdout + res_c.stderr)

            # Helper to run CLI with modified evidence
            def run_baseline_with_evidence(mod_ev: Dict[str, Any]) -> subprocess.CompletedProcess:
                p = tmp / "test-ev.json"
                p.write_text(json.dumps(mod_ev, ensure_ascii=False), encoding="utf-8")
                return subprocess.run(
                    [sys.executable, str(ROOT / "tools" / "generate_engineering_baseline.py"), "--project-root", str(ROOT), "--release-evidence", str(p), "--verify-only"],
                    capture_output=True, text=True, encoding="utf-8"
                )

            # --- Negative 3: Old Push Run ID fails ---
            ev3 = dict(valid_ev_data, push_run_id="42772211734")
            res3 = run_baseline_with_evidence(ev3)
            self.assertNotEqual(res3.returncode, 0)
            self.assertTrue("ci_run_id" in res3.stdout or "push_run_id" in res3.stdout)

            # --- Negative 4: Old PR Run ID fails ---
            ev4 = dict(valid_ev_data, pr_run_id="42772217074")
            res4 = run_baseline_with_evidence(ev4)
            self.assertNotEqual(res4.returncode, 0)
            self.assertIn("pr_run_id", res4.stdout)

            # --- Negative 5: Wrong CI Commit fails ---
            ev5 = dict(valid_ev_data, last_verified_ci_commit="e187b498faf376170b5c11d46377398be988fb38")
            res5 = run_baseline_with_evidence(ev5)
            self.assertNotEqual(res5.returncode, 0)
            self.assertIn("last_verified_ci_commit", res5.stdout)

            # --- Negative 6: Wrong Candidate Commit fails ---
            ev6 = dict(valid_ev_data, candidate_commit="c52f97a52c9080bc76e05684f996fd89653e1fa8")
            res6 = run_baseline_with_evidence(ev6)
            self.assertNotEqual(res6.returncode, 0)
            self.assertIn("candidate_commit", res6.stdout)

            # --- Negative 7: PASS changed to NOT_VERIFIABLE fails ---
            ev7 = dict(valid_ev_data, ci_status="NOT_VERIFIABLE")
            res7 = run_baseline_with_evidence(ev7)
            self.assertNotEqual(res7.returncode, 0)
            self.assertTrue("ci_status" in res7.stdout or "ci verification_status" in res7.stdout)

            # --- Negative 8: 216 tests changed to 215 tests fails ---
            ev8 = dict(valid_ev_data, test_count=215 if valid_ev_data.get("test_count") != 215 else 214)
            res8 = run_baseline_with_evidence(ev8)
            self.assertNotEqual(res8.returncode, 0)
            self.assertTrue("test_count" in res8.stdout or "test count" in res8.stdout)

            # --- Negative 9: Windows Job failed in CI check ---
            sim_windows_fail = {
                "id": int(valid_ev_data["push_run_id"]),
                "name": "Standards CI",
                "headSha": valid_ev_data["last_verified_ci_commit"],
                "event": "push",
                "status": "completed",
                "conclusion": "failure",
                "path": ".github/workflows/standards-ci.yml",
                "head_branch": "feat/standards-baseline-sync-governance",
                "repository": {"full_name": valid_ev_data["repository"]},
                "jobs": [
                    {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                    {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "failure"},
                ],
            }
            st9, errs9, _ = verify_single_github_run(
                repo=valid_ev_data["repository"],
                run_id=valid_ev_data["push_run_id"],
                expected_event="push",
                expected_head_sha=valid_ev_data["last_verified_ci_commit"],
                simulate_data=sim_windows_fail,
            )
            self.assertEqual(st9, "FAIL")
            self.assertTrue(any("Windows job conclusion" in e for e in errs9))

            # --- Negative 10: Ubuntu Job failed in CI check ---
            sim_ubuntu_fail = {
                "id": int(valid_ev_data["push_run_id"]),
                "name": "Standards CI",
                "headSha": valid_ev_data["last_verified_ci_commit"],
                "event": "push",
                "status": "completed",
                "conclusion": "failure",
                "path": ".github/workflows/standards-ci.yml",
                "head_branch": "feat/standards-baseline-sync-governance",
                "repository": {"full_name": valid_ev_data["repository"]},
                "jobs": [
                    {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "failure"},
                    {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
                ],
            }
            st10, errs10, _ = verify_single_github_run(
                repo=valid_ev_data["repository"],
                run_id=valid_ev_data["push_run_id"],
                expected_event="push",
                expected_head_sha=valid_ev_data["last_verified_ci_commit"],
                simulate_data=sim_ubuntu_fail,
            )
            self.assertEqual(st10, "FAIL")
            self.assertTrue(any("Ubuntu job conclusion" in e for e in errs10))

            # --- Negative 11: Wrong PR status fails ---
            wrong_st = "DRAFT" if valid_ev_data.get("pr_status") == "MERGED" else "MERGED"
            ev11 = dict(valid_ev_data, pr_status=wrong_st)
            res11 = run_baseline_with_evidence(ev11)
            self.assertNotEqual(res11.returncode, 0)
            self.assertIn("pr_status", res11.stdout)

            # --- Negative 12: OLD_TAG_DELETED wrong fails ---
            ev12 = dict(valid_ev_data, old_tag_deleted=False)
            res12 = run_baseline_with_evidence(ev12)
            self.assertNotEqual(res12.returncode, 0)
            self.assertTrue("old_tag_deleted" in res12.stdout or "OLD_TAG_DELETED" in res12.stdout)

            # --- Proof Test: Modifying Commit or Run ID in markdown under test STILL FAILS ---
            # Even if content_sha256 is correctly recalculated!
            from tools.validate_approval_contract import compute_canonical_document_sha256

            # Modify baseline markdown: tamper push run id
            base_md = (ROOT / "docs" / "当前权威基线.md").read_text(encoding="utf-8")
            tampered_base_md = base_md.replace(str(valid_ev_data["push_run_id"]), "42772211734")
            new_sha_base = compute_canonical_document_sha256(tampered_base_md)
            tampered_base_md = re.sub(r'content_sha256:\s*"[^"]+"', f'content_sha256: "{new_sha_base}"', tampered_base_md)
            tampered_base_path = tmp / "tampered_baseline.md"
            tampered_base_path.write_text(tampered_base_md, encoding="utf-8")

            res_tamper_b = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "generate_engineering_baseline.py"), "--project-root", str(ROOT), "--output", str(tampered_base_path), "--verify-only"],
                capture_output=True, text=True, encoding="utf-8"
            )
            self.assertNotEqual(res_tamper_b.returncode, 0, "Tampered baseline MUST fail verify-only even with matching content_sha256")
            self.assertIn("mismatches", res_tamper_b.stdout)

            # Modify handoff markdown: tamper CI commit
            handoff_md = (ROOT / "docs" / "CROSS-SESSION-HANDOFF.md").read_text(encoding="utf-8")
            tampered_h_md = handoff_md.replace(valid_ev_data["last_verified_ci_commit"], "e187b498faf376170b5c11d46377398be988fb38")
            new_sha_h = compute_canonical_document_sha256(tampered_h_md)
            tampered_h_md = re.sub(r'content_sha256:\s*"[^"]+"', f'content_sha256: "{new_sha_h}"', tampered_h_md)
            tampered_h_path = tmp / "CROSS-SESSION-HANDOFF.md"
            tampered_h_path.write_text(tampered_h_md, encoding="utf-8")

            # Verify tampered handoff against project root fails verify-only
            res_tamper_h = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "generate_handoff.py"), "--project-root", str(ROOT), "--output", str(tampered_h_path), "--verify-only"],
                capture_output=True, text=True, encoding="utf-8"
            )
            self.assertNotEqual(res_tamper_h.returncode, 0, "Tampered handoff MUST fail verify-only even with matching content_sha256")
            self.assertIn("mismatches", res_tamper_h.stdout)

    def test_b13_github_ci_authenticity_gate_12_negative_tests(self) -> None:
        """STD-014 / STD-034: 12 negative authenticity tests proving all identity mismatches,
        incomplete runs, failed conclusions, missing/failed jobs, and API unreachability
        can NEVER return PASS.
        """
        canonical_repo = "xiefeifeihu/AI-Engineering-Standards"
        canonical_push_id = "42800374434"
        canonical_pr_id = "42800383714"
        canonical_head_sha = "70f7554feacfaa6c61b0fa571454f468aaa6d844"
        canonical_branch = "feat/standards-baseline-sync-governance"
        canonical_path = ".github/workflows/standards-ci.yml"

        base_push_data = {
            "id": int(canonical_push_id),
            "name": "Standards Schema Validation & Governance CI (STD-034)",
            "head_sha": canonical_head_sha,
            "headSha": canonical_head_sha,
            "event": "push",
            "status": "completed",
            "conclusion": "success",
            "path": canonical_path,
            "head_branch": canonical_branch,
            "headBranch": canonical_branch,
            "repository": {"full_name": canonical_repo, "name": "AI-Engineering-Standards"},
            "jobs": [
                {
                    "name": "Validate Schemas, Docs, Baseline, Handoff, Sync & Approval Contracts (ubuntu-latest)",
                    "status": "completed",
                    "conclusion": "success",
                },
                {
                    "name": "Validate Schemas, Docs, Baseline, Handoff, Sync & Approval Contracts (windows-latest)",
                    "status": "completed",
                    "conclusion": "success",
                },
            ],
        }

        base_pr_data = {
            "id": int(canonical_pr_id),
            "name": "Standards Schema Validation & Governance CI (STD-034)",
            "head_sha": canonical_head_sha,
            "headSha": canonical_head_sha,
            "event": "pull_request",
            "status": "completed",
            "conclusion": "success",
            "path": canonical_path,
            "head_branch": canonical_branch,
            "headBranch": canonical_branch,
            "repository": {"full_name": canonical_repo, "name": "AI-Engineering-Standards"},
            "pull_requests": [
                {
                    "number": 9,
                    "head": {"ref": canonical_branch, "sha": canonical_head_sha},
                    "base": {"ref": "main", "sha": "1d5cbbd6710bef749c8f79e9c1fd21dd14223b1b"},
                }
            ],
            "jobs": [
                {
                    "name": "Validate Schemas, Docs, Baseline, Handoff, Sync & Approval Contracts (ubuntu-latest)",
                    "status": "completed",
                    "conclusion": "success",
                },
                {
                    "name": "Validate Schemas, Docs, Baseline, Handoff, Sync & Approval Contracts (windows-latest)",
                    "status": "completed",
                    "conclusion": "success",
                },
            ],
        }

        # 1. Repository 不匹配
        sim1 = dict(base_push_data, repository={"full_name": "attacker/AI-Engineering-Standards"})
        st1, errs1, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_push_id,
            expected_event="push",
            expected_head_sha=canonical_head_sha,
            expected_head_branch=canonical_branch,
            simulate_data=sim1,
        )
        self.assertEqual(st1, "FAIL")
        self.assertNotEqual(st1, "PASS")
        self.assertTrue(any("repository mismatch" in e.lower() for e in errs1))

        # 2. Run ID 不匹配
        sim2 = dict(base_push_data, id=99999999999)
        st2, errs2, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_push_id,
            expected_event="push",
            expected_head_sha=canonical_head_sha,
            expected_head_branch=canonical_branch,
            simulate_data=sim2,
        )
        self.assertEqual(st2, "FAIL")
        self.assertNotEqual(st2, "PASS")
        self.assertTrue(any("id mismatch" in e.lower() for e in errs2))

        # 3. Workflow path 不匹配
        sim3 = dict(base_push_data, path=".github/workflows/untrusted-other.yml")
        st3, errs3, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_push_id,
            expected_event="push",
            expected_head_sha=canonical_head_sha,
            expected_head_branch=canonical_branch,
            simulate_data=sim3,
        )
        self.assertEqual(st3, "FAIL")
        self.assertNotEqual(st3, "PASS")
        self.assertTrue(any("workflow path mismatch" in e.lower() for e in errs3))

        # 4. Event 不匹配
        sim4 = dict(base_push_data, event="workflow_dispatch")
        st4, errs4, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_push_id,
            expected_event="push",
            expected_head_sha=canonical_head_sha,
            expected_head_branch=canonical_branch,
            simulate_data=sim4,
        )
        self.assertEqual(st4, "FAIL")
        self.assertNotEqual(st4, "PASS")
        self.assertTrue(any("event mismatch" in e.lower() for e in errs4))

        # 5. head_sha 不匹配
        sim5 = dict(base_push_data, head_sha="1111111111111111111111111111111111111111", headSha="1111111111111111111111111111111111111111")
        st5, errs5, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_push_id,
            expected_event="push",
            expected_head_sha=canonical_head_sha,
            expected_head_branch=canonical_branch,
            simulate_data=sim5,
        )
        self.assertEqual(st5, "FAIL")
        self.assertNotEqual(st5, "PASS")
        self.assertTrue(any("head_sha mismatch" in e.lower() for e in errs5))

        # 6. PR number 不匹配
        sim6 = dict(base_pr_data, pull_requests=[{"number": 999, "head": {"ref": canonical_branch}, "base": {"ref": "main"}}])
        st6, errs6, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_pr_id,
            expected_event="pull_request",
            expected_head_sha=canonical_head_sha,
            expected_pr_number=9,
            expected_base_ref="main",
            simulate_data=sim6,
        )
        self.assertEqual(st6, "FAIL")
        self.assertNotEqual(st6, "PASS")
        self.assertTrue(any("pr number mismatch" in e.lower() for e in errs6))

        # 7. base branch 不匹配
        sim7 = dict(base_pr_data, pull_requests=[{"number": 9, "head": {"ref": canonical_branch}, "base": {"ref": "release-v2"}}])
        st7, errs7, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_pr_id,
            expected_event="pull_request",
            expected_head_sha=canonical_head_sha,
            expected_pr_number=9,
            expected_base_ref="main",
            simulate_data=sim7,
        )
        self.assertEqual(st7, "FAIL")
        self.assertNotEqual(st7, "PASS")
        self.assertTrue(any("base ref mismatch" in e.lower() for e in errs7))

        # 8. Run 未完成
        sim8 = dict(base_push_data, status="in_progress")
        st8, errs8, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_push_id,
            expected_event="push",
            expected_head_sha=canonical_head_sha,
            expected_head_branch=canonical_branch,
            simulate_data=sim8,
        )
        self.assertEqual(st8, "FAIL")
        self.assertNotEqual(st8, "PASS")
        self.assertTrue(any("status was 'in_progress'" in e.lower() for e in errs8))

        # 9. Run conclusion 失败
        sim9 = dict(base_push_data, conclusion="failure")
        st9, errs9, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_push_id,
            expected_event="push",
            expected_head_sha=canonical_head_sha,
            expected_head_branch=canonical_branch,
            simulate_data=sim9,
        )
        self.assertEqual(st9, "FAIL")
        self.assertNotEqual(st9, "PASS")
        self.assertTrue(any("conclusion was 'failure'" in e.lower() for e in errs9))

        # 10. Ubuntu Job 缺失或失败
        # 10a: 缺失
        sim10a = dict(base_push_data, jobs=[{"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"}])
        st10a, errs10a, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_push_id,
            expected_event="push",
            expected_head_sha=canonical_head_sha,
            expected_head_branch=canonical_branch,
            simulate_data=sim10a,
        )
        self.assertEqual(st10a, "FAIL")
        self.assertNotEqual(st10a, "PASS")
        self.assertTrue(any("missing ubuntu" in e.lower() for e in errs10a))

        # 10b: 失败
        sim10b = dict(base_push_data, jobs=[
            {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "failure"},
            {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
        ])
        st10b, errs10b, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_push_id,
            expected_event="push",
            expected_head_sha=canonical_head_sha,
            expected_head_branch=canonical_branch,
            simulate_data=sim10b,
        )
        self.assertEqual(st10b, "FAIL")
        self.assertNotEqual(st10b, "PASS")
        self.assertTrue(any("ubuntu job conclusion was 'failure'" in e.lower() for e in errs10b))

        # 11. Windows Job 缺失或失败
        # 11a: 缺失
        sim11a = dict(base_push_data, jobs=[{"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"}])
        st11a, errs11a, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_push_id,
            expected_event="push",
            expected_head_sha=canonical_head_sha,
            expected_head_branch=canonical_branch,
            simulate_data=sim11a,
        )
        self.assertEqual(st11a, "FAIL")
        self.assertNotEqual(st11a, "PASS")
        self.assertTrue(any("missing windows" in e.lower() for e in errs11a))

        # 11b: 失败
        sim11b = dict(base_push_data, jobs=[
            {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
            {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "failure"},
        ])
        st11b, errs11b, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=canonical_push_id,
            expected_event="push",
            expected_head_sha=canonical_head_sha,
            expected_head_branch=canonical_branch,
            simulate_data=sim11b,
        )
        self.assertEqual(st11b, "FAIL")
        self.assertNotEqual(st11b, "PASS")
        self.assertTrue(any("windows job conclusion was 'failure'" in e.lower() for e in errs11b))

        # 12. API 不可达 (网络异常/无权限/离线)
        st12, errs12, meta12 = verify_single_github_run(
            repo="unreachable/repo",
            run_id="00000000",
            expected_event="push",
            expected_head_sha=canonical_head_sha,
            timeout=1,
            simulate_data=None,
        )
        self.assertEqual(st12, "NOT_VERIFIABLE")
        self.assertNotEqual(st12, "PASS")
        self.assertTrue(any("not accessible" in e.lower() for e in errs12))
        self.assertNotIn("ghp_", str(meta12))
        self.assertNotIn("ghs_", str(meta12))

    def test_b14_github_ci_runs_main_workflow_branch_binding_and_regression_tests(self) -> None:
        """STD-015 / STD-034: Verify push_head_branch binding under main workflow context,
        proving main CI no longer mistakenly requires historical feature branch Push Run to be on main,
        and regression tests for all 11 failure/offline paths on verify_github_ci_runs().
        """
        canonical_repo = "xiefeifeihu/AI-Engineering-Standards"
        push_id = "42835602231"
        pr_id = "42835611644"
        head_sha = "18a71b920c0dc162ae4f4c1ce35aad901bdba9d2"
        feat_branch = "feat/standards-baseline-sync-governance"
        workflow_path = ".github/workflows/standards-ci.yml"

        valid_evidence = {
            "repository": canonical_repo,
            "version": "3.0.0",
            "pr_number": 9,
            "pr_status": "DRAFT",
            "main_head": "1d5cbbd6710bef749c8f79e9c1fd21dd14223b1b",
            "candidate_commit": head_sha,
            "snapshot_commit": head_sha,
            "last_verified_ci_commit": head_sha,
            "push_run_id": push_id,
            "push_head_branch": feat_branch,
            "pr_run_id": pr_id,
            "ci_status": "PASS",
            "test_count": 218,
            "test_failed": 0,
            "test_skipped": 0,
            "windows_status": "PASS",
            "ubuntu_status": "PASS",
            "old_tag_deleted": True,
            "old_tag_object": "325008af90a1e6dcc88ff714c9ec4e7ecee86ec6",
            "old_tag_peeled_commit": "1d5cbbd6710bef749c8f79e9c1fd21dd14223b1b",
            "old_tag_bundle_sha256": "45bc3e455fc06b96a669ba9d7c44195f5dfb4e42e55397d795200942e434ebfc",
            "release_flow_status": "IN_PROGRESS",
            "task_id": "Std-015-V3-0-0-REISSUE-MAIN-CI-BRANCH-BINDING",
        }

        base_push_sim = {
            "id": int(push_id),
            "name": "Standards Schema Validation & Governance CI (STD-034)",
            "head_sha": head_sha,
            "headSha": head_sha,
            "event": "push",
            "status": "completed",
            "conclusion": "success",
            "path": workflow_path,
            "head_branch": feat_branch,
            "headBranch": feat_branch,
            "repository": {"full_name": canonical_repo, "name": "AI-Engineering-Standards"},
            "jobs": [
                {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
            ],
        }

        base_pr_sim = {
            "id": int(pr_id),
            "name": "Standards Schema Validation & Governance CI (STD-034)",
            "head_sha": head_sha,
            "headSha": head_sha,
            "event": "pull_request",
            "status": "completed",
            "conclusion": "success",
            "path": workflow_path,
            "head_branch": feat_branch,
            "headBranch": feat_branch,
            "repository": {"full_name": canonical_repo, "name": "AI-Engineering-Standards"},
            "pull_requests": [
                {
                    "number": 9,
                    "head": {"ref": feat_branch, "sha": head_sha},
                    "base": {"ref": "main", "sha": "1d5cbbd6710bef749c8f79e9c1fd21dd14223b1b"},
                }
            ],
            "jobs": [
                {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
            ],
        }

        sim_map = {push_id: base_push_sim, pr_id: base_pr_sim}

        # --- Primary Test: GITHUB_REF_NAME=main context ---
        # When workflow runs on main, historical Push Run has head_branch=feat/standards-baseline-sync-governance
        # Expected: PASS (proving main workflow no longer mistakenly requires historical Push Run to be on main)
        orig_ref_name = os.environ.get("GITHUB_REF_NAME")
        orig_head_ref = os.environ.get("GITHUB_HEAD_REF")
        try:
            os.environ["GITHUB_REF_NAME"] = "main"
            os.environ["GITHUB_HEAD_REF"] = ""
            st_main, errs_main, meta_main = verify_github_ci_runs(valid_evidence, simulate_data_map=sim_map)
            self.assertEqual(st_main, "PASS", f"main workflow context verification must PASS, got: {errs_main}")
            self.assertEqual(errs_main, [])
            self.assertEqual(meta_main["push_head_branch"], feat_branch)
        finally:
            if orig_ref_name is not None:
                os.environ["GITHUB_REF_NAME"] = orig_ref_name
            else:
                os.environ.pop("GITHUB_REF_NAME", None)
            if orig_head_ref is not None:
                os.environ["GITHUB_HEAD_REF"] = orig_head_ref
            else:
                os.environ.pop("GITHUB_HEAD_REF", None)

        # --- 1. push_head_branch 缺失 -> FAIL ---
        ev_no_branch = dict(valid_evidence)
        del ev_no_branch["push_head_branch"]
        st1, errs1, _ = verify_github_ci_runs(ev_no_branch, simulate_data_map=sim_map)
        self.assertEqual(st1, "FAIL")
        self.assertTrue(any("push_head_branch" in e.lower() for e in errs1))

        # --- 2. push_head_branch 错误 (空串/None) -> FAIL ---
        ev_empty_branch = dict(valid_evidence, push_head_branch="")
        st2, errs2, _ = verify_github_ci_runs(ev_empty_branch, simulate_data_map=sim_map)
        self.assertEqual(st2, "FAIL")
        self.assertTrue(any("push_head_branch" in e.lower() for e in errs2))

        # --- 3. 实际 Push Run 分支与证据不一致 -> FAIL ---
        sim_push_wrong_branch = dict(base_push_sim, head_branch="feat/other-unrelated-branch", headBranch="feat/other-unrelated-branch")
        sim_map_wrong_branch = {push_id: sim_push_wrong_branch, pr_id: base_pr_sim}
        st3, errs3, _ = verify_github_ci_runs(valid_evidence, simulate_data_map=sim_map_wrong_branch)
        self.assertEqual(st3, "FAIL")
        self.assertTrue(any("head_branch mismatch" in e.lower() for e in errs3))

        # --- 4. PR #9 错误 -> FAIL ---
        sim_pr_wrong_num = dict(base_pr_sim, pull_requests=[{"number": 999, "head": {"ref": feat_branch}, "base": {"ref": "main"}}])
        sim_map_wrong_pr = {push_id: base_push_sim, pr_id: sim_pr_wrong_num}
        st4, errs4, _ = verify_github_ci_runs(valid_evidence, simulate_data_map=sim_map_wrong_pr)
        self.assertEqual(st4, "FAIL")
        self.assertTrue(any("pr number mismatch" in e.lower() for e in errs4))

        # --- 5. PR base 非 main -> FAIL ---
        sim_pr_wrong_base = dict(base_pr_sim, pull_requests=[{"number": 9, "head": {"ref": feat_branch}, "base": {"ref": "develop"}}])
        sim_map_wrong_base = {push_id: base_push_sim, pr_id: sim_pr_wrong_base}
        st5, errs5, _ = verify_github_ci_runs(valid_evidence, simulate_data_map=sim_map_wrong_base)
        self.assertEqual(st5, "FAIL")
        self.assertTrue(any("base ref mismatch" in e.lower() for e in errs5))

        # --- 6. Workflow path 错误 -> FAIL ---
        sim_push_wrong_path = dict(base_push_sim, path=".github/workflows/other.yml")
        sim_map_wrong_path = {push_id: sim_push_wrong_path, pr_id: base_pr_sim}
        st6, errs6, _ = verify_github_ci_runs(valid_evidence, simulate_data_map=sim_map_wrong_path)
        self.assertEqual(st6, "FAIL")
        self.assertTrue(any("workflow path mismatch" in e.lower() for e in errs6))

        # --- 7. Repository 错误 -> FAIL ---
        sim_push_wrong_repo = dict(base_push_sim, repository={"full_name": "malicious/AI-Engineering-Standards"})
        sim_map_wrong_repo = {push_id: sim_push_wrong_repo, pr_id: base_pr_sim}
        st7, errs7, _ = verify_github_ci_runs(valid_evidence, simulate_data_map=sim_map_wrong_repo)
        self.assertEqual(st7, "FAIL")
        self.assertTrue(any("repository mismatch" in e.lower() for e in errs7))

        # --- 8. Run 未完成 -> FAIL ---
        sim_push_in_progress = dict(base_push_sim, status="in_progress")
        sim_map_in_progress = {push_id: sim_push_in_progress, pr_id: base_pr_sim}
        st8, errs8, _ = verify_github_ci_runs(valid_evidence, simulate_data_map=sim_map_in_progress)
        self.assertEqual(st8, "FAIL")
        self.assertTrue(any("status was 'in_progress'" in e.lower() for e in errs8))

        # --- 9. Ubuntu Job 失败 -> FAIL ---
        sim_push_ubuntu_fail = dict(base_push_sim, jobs=[
            {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "failure"},
            {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
        ])
        sim_map_u_fail = {push_id: sim_push_ubuntu_fail, pr_id: base_pr_sim}
        st9, errs9, _ = verify_github_ci_runs(valid_evidence, simulate_data_map=sim_map_u_fail)
        self.assertEqual(st9, "FAIL")
        self.assertTrue(any("ubuntu job conclusion was 'failure'" in e.lower() for e in errs9))

        # --- 10. Windows Job 失败 -> FAIL ---
        sim_push_windows_fail = dict(base_push_sim, jobs=[
            {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
            {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "failure"},
        ])
        sim_map_w_fail = {push_id: sim_push_windows_fail, pr_id: base_pr_sim}
        st10, errs10, _ = verify_github_ci_runs(valid_evidence, simulate_data_map=sim_map_w_fail)
        self.assertEqual(st10, "FAIL")
        self.assertTrue(any("windows job conclusion was 'failure'" in e.lower() for e in errs10))

        # --- 11. API 不可达 -> NOT_VERIFIABLE ---
        ev_unreachable = dict(valid_evidence, push_run_id="99999999999", pr_run_id="99999999998")
        st11, errs11, _ = verify_github_ci_runs(ev_unreachable, timeout=1, simulate_data_map=None)
        self.assertEqual(st11, "NOT_VERIFIABLE")
        self.assertTrue(any("not accessible" in e.lower() for e in errs11))

    def test_b15_merged_pr_run_fallback_and_pr_identity_binding(self) -> None:
        """STD-016 / STD-034: Verification of historical PR Run fallback when pull_requests is empty,
        6-point identity verification contract against GitHub PR API, and real main workflow CLI integration.
        """
        canonical_repo = "xiefeifeihu/AI-Engineering-Standards"
        push_id = "42843755347"
        pr_id = "42843964061"
        head_sha = "336114861b2c720106a6076956eef08c9cd6ded7"
        feat_branch = "feat/standards-baseline-sync-governance"
        workflow_path = ".github/workflows/standards-ci.yml"

        valid_evidence = {
            "repository": canonical_repo,
            "version": "3.0.0",
            "pr_number": 9,
            "pr_status": "MERGED",
            "main_head": "3cd42b69049b148bceea1324d4f8212393cb96df",
            "candidate_commit": head_sha,
            "snapshot_commit": head_sha,
            "last_verified_ci_commit": head_sha,
            "push_run_id": push_id,
            "push_head_branch": feat_branch,
            "pr_run_id": pr_id,
            "ci_status": "PASS",
            "test_count": 219,
            "test_failed": 0,
            "test_skipped": 0,
            "windows_status": "PASS",
            "ubuntu_status": "PASS",
            "old_tag_deleted": True,
            "old_tag_object": "325008af90a1e6dcc88ff714c9ec4e7ecee86ec6",
            "old_tag_peeled_commit": "1d5cbbd6710bef749c8f79e9c1fd21dd14223b1b",
            "old_tag_bundle_sha256": "45bc3e455fc06b96a669ba9d7c44195f5dfb4e42e55397d795200942e434ebfc",
            "release_flow_status": "IN_PROGRESS",
            "task_id": "Std-016-V3-0-0-REISSUE-MERGED-PR-RUN-FALLBACK",
        }

        base_push_sim = {
            "id": int(push_id),
            "name": "Standards Schema Validation & Governance CI (STD-034)",
            "head_sha": head_sha,
            "headSha": head_sha,
            "event": "push",
            "status": "completed",
            "conclusion": "success",
            "path": workflow_path,
            "head_branch": feat_branch,
            "headBranch": feat_branch,
            "repository": {"full_name": canonical_repo, "name": "AI-Engineering-Standards"},
            "jobs": [
                {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
            ],
        }

        # PR Run with empty pull_requests (merged PR simulation)
        base_pr_sim_empty = {
            "id": int(pr_id),
            "name": "Standards Schema Validation & Governance CI (STD-034)",
            "head_sha": head_sha,
            "headSha": head_sha,
            "event": "pull_request",
            "status": "completed",
            "conclusion": "success",
            "path": workflow_path,
            "head_branch": feat_branch,
            "headBranch": feat_branch,
            "pull_requests": [],
            "repository": {"full_name": canonical_repo, "name": "AI-Engineering-Standards"},
            "jobs": [
                {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
            ],
        }

        # Valid PR API response
        valid_pr_api_data = {
            "number": 9,
            "state": "closed",
            "merged": True,
            "merged_at": "2026-11-11T00:44:16Z",
            "base": {"ref": "main"},
            "head": {"ref": feat_branch, "sha": head_sha},
        }

        # 1. PR OPEN 且 Run.pull_requests 正常存在：PASS
        pr_sim_open = dict(
            base_pr_sim_empty,
            pull_requests=[{"number": 9, "head": {"ref": feat_branch}, "base": {"ref": "main"}}],
        )
        st1, errs1, meta1 = verify_single_github_run(
            repo=canonical_repo,
            run_id=pr_id,
            expected_event="pull_request",
            expected_head_sha=head_sha,
            expected_pr_number=9,
            expected_base_ref="main",
            expected_pr_status="OPEN",
            simulate_data=pr_sim_open,
        )
        self.assertEqual(st1, "PASS")
        self.assertEqual(errs1, [])
        self.assertFalse(meta1.get("pr_fallback_verified", False))

        # 2. PR MERGED 且 Run.pull_requests 为空：使用 PR API fallback，PASS
        st2, errs2, meta2 = verify_single_github_run(
            repo=canonical_repo,
            run_id=pr_id,
            expected_event="pull_request",
            expected_head_sha=head_sha,
            expected_pr_number=9,
            expected_base_ref="main",
            expected_pr_status="MERGED",
            simulate_data=base_pr_sim_empty,
            simulate_pr_data=valid_pr_api_data,
        )
        self.assertEqual(st2, "PASS")
        self.assertEqual(errs2, [])
        self.assertTrue(meta2.get("pr_fallback_verified"))
        self.assertEqual(meta2.get("actual_pr_number"), 9)

        # 3. PR 当前 head.sha 与历史 Run head_sha 不一致：FAIL
        pr_wrong_head_sha = dict(valid_pr_api_data, head={"ref": feat_branch, "sha": "1111111111111111111111111111111111111111"})
        st3, errs3, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=pr_id,
            expected_event="pull_request",
            expected_head_sha=head_sha,
            expected_pr_number=9,
            expected_base_ref="main",
            expected_pr_status="MERGED",
            simulate_data=base_pr_sim_empty,
            simulate_pr_data=pr_wrong_head_sha,
        )
        self.assertEqual(st3, "FAIL")
        self.assertTrue(any("head.sha mismatch" in e.lower() for e in errs3))

        # 4. PR base.ref 非 main：FAIL
        pr_wrong_base = dict(valid_pr_api_data, base={"ref": "develop"})
        st4, errs4, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=pr_id,
            expected_event="pull_request",
            expected_head_sha=head_sha,
            expected_pr_number=9,
            expected_base_ref="main",
            expected_pr_status="MERGED",
            simulate_data=base_pr_sim_empty,
            simulate_pr_data=pr_wrong_base,
        )
        self.assertEqual(st4, "FAIL")
        self.assertTrue(any("base ref mismatch" in e.lower() for e in errs4))

        # 5. PR number 不匹配：FAIL
        pr_wrong_num = dict(valid_pr_api_data, number=99)
        st5, errs5, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=pr_id,
            expected_event="pull_request",
            expected_head_sha=head_sha,
            expected_pr_number=9,
            expected_base_ref="main",
            expected_pr_status="MERGED",
            simulate_data=base_pr_sim_empty,
            simulate_pr_data=pr_wrong_num,
        )
        self.assertEqual(st5, "FAIL")
        self.assertTrue(any("number mismatch" in e.lower() for e in errs5))

        # 6. PR head.ref 与历史 Run head_branch 不匹配：FAIL
        pr_wrong_head_ref = dict(valid_pr_api_data, head={"ref": "feature/unrelated", "sha": head_sha})
        st6, errs6, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=pr_id,
            expected_event="pull_request",
            expected_head_sha=head_sha,
            expected_pr_number=9,
            expected_base_ref="main",
            expected_pr_status="MERGED",
            simulate_data=base_pr_sim_empty,
            simulate_pr_data=pr_wrong_head_ref,
        )
        self.assertEqual(st6, "FAIL")
        self.assertTrue(any("head.ref mismatch" in e.lower() for e in errs6))

        # 7. PR merged=true 但 merged_at 为空：FAIL
        pr_empty_merged_at = dict(valid_pr_api_data, merged_at=None)
        st7, errs7, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=pr_id,
            expected_event="pull_request",
            expected_head_sha=head_sha,
            expected_pr_number=9,
            expected_base_ref="main",
            expected_pr_status="MERGED",
            simulate_data=base_pr_sim_empty,
            simulate_pr_data=pr_empty_merged_at,
        )
        self.assertEqual(st7, "FAIL")
        self.assertTrue(any("merged_at is empty" in e.lower() for e in errs7))

        # 8. PR API 不可达：NOT_VERIFIABLE
        st8, errs8, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=pr_id,
            expected_event="pull_request",
            expected_head_sha=head_sha,
            expected_pr_number=9,
            expected_base_ref="main",
            expected_pr_status="MERGED",
            simulate_data=base_pr_sim_empty,
            simulate_pr_error="Connection timed out",
        )
        self.assertEqual(st8, "NOT_VERIFIABLE")
        self.assertTrue(any("not accessible" in e.lower() for e in errs8))

        # 9. PR API 返回 404：NOT_VERIFIABLE，不得 PASS
        st9, errs9, _ = verify_single_github_run(
            repo=canonical_repo,
            run_id=pr_id,
            expected_event="pull_request",
            expected_head_sha=head_sha,
            expected_pr_number=9,
            expected_base_ref="main",
            expected_pr_status="MERGED",
            simulate_data=base_pr_sim_empty,
            simulate_pr_error="HTTP 404: Not Found",
        )
        self.assertEqual(st9, "NOT_VERIFIABLE")
        self.assertNotEqual(st9, "PASS")
        self.assertTrue(any("not accessible" in e.lower() for e in errs9))

        # --- verify_github_ci_runs 组合测试与模拟调用路径 ---
        sim_data_map = {push_id: base_push_sim, pr_id: base_pr_sim_empty}
        sim_pr_map = {"9": valid_pr_api_data}
        st_comb, errs_comb, meta_comb = verify_github_ci_runs(
            valid_evidence,
            simulate_data_map=sim_data_map,
            simulate_pr_data_map=sim_pr_map,
        )
        self.assertEqual(st_comb, "PASS")
        self.assertEqual(errs_comb, [])
        self.assertTrue(meta_comb.get("pr_fallback_verified"))

    def test_b15_live_github_historical_pr_identity(self) -> None:
        """Live integration remains mandatory for CI and non-personal profiles."""
        import yaml
        project = yaml.safe_load((ROOT / "engineering-manifest.yaml").read_text(encoding="utf-8"))["project"]
        if (project.get("release_profile") == "PERSONAL_LOCAL"
                and not os.environ.get("CI") and os.environ.get("STANDARDS_LIVE_GITHUB") != "1"):
            self.skipTest("PERSONAL_LOCAL: set STANDARDS_LIVE_GITHUB=1 for live GitHub integration")
        pr_id = "42843964061"
        head_sha = "336114861b2c720106a6076956eef08c9cd6ded7"
        feat_branch = "feat/standards-baseline-sync-governance"
        # --- 真实 CLI 集成测试：模拟当前运行于 main Workflow (GITHUB_REF_NAME=main) ---
        # 正式调用 verify_github_ci_runs()，直连 GitHub Actions 真实 Run 42843964061 与真实 PR #9 API
        orig_ref_name = os.environ.get("GITHUB_REF_NAME")
        orig_head_ref = os.environ.get("GITHUB_HEAD_REF")
        try:
            os.environ["GITHUB_REF_NAME"] = "main"
            os.environ["GITHUB_HEAD_REF"] = ""

            ok_ev, ev_errors, real_evidence = load_release_evidence(ROOT, ROOT / "docs" / "release-evidence" / "v3.0.0-reissue.json")
            self.assertTrue(ok_ev, f"Failed to load real release evidence: {ev_errors}")
            self.assertEqual(real_evidence["pr_status"], "MERGED")
            self.assertEqual(str(real_evidence["pr_run_id"]), pr_id)

            real_st, real_errs, real_details = verify_github_ci_runs(real_evidence)
            self.assertEqual(real_st, "PASS", f"Real CI authenticity verification failed: {real_errs}")
            self.assertEqual(real_errs, [])
            self.assertTrue(real_details.get("pr_fallback_verified"))
            self.assertEqual(real_details["pr_run"]["actual_pr_number"], 9)
            self.assertEqual(real_details["pr_run"]["actual_base_ref"], "main")
            self.assertEqual(real_details["pr_run"]["actual_head_ref"], feat_branch)
            self.assertEqual(real_details["pr_run"]["actual_pr_head_sha"], head_sha)
        finally:
            if orig_ref_name is not None:
                os.environ["GITHUB_REF_NAME"] = orig_ref_name
            else:
                os.environ.pop("GITHUB_REF_NAME", None)
            if orig_head_ref is not None:
                os.environ["GITHUB_HEAD_REF"] = orig_head_ref
            else:
                os.environ.pop("GITHUB_HEAD_REF", None)

    def test_b16_dual_evidence_dual_scope_12_negative_tests(self) -> None:
        """STD-034 / STD-035 (Std-018): 12 negative test cases for independent dual-evidence and
        dual-scope verification (PR9 historical release evidence vs Std-018 current engineering snapshot).
        Ensures:
          1. PR9 historical evidence correctness cannot mask Std-018 current errors.
          2. Std-018 current snapshot correctness cannot mask PR9 historical errors.
          3. Missing current snapshot evidence blocks execution.
          4. Tampering Markdown and recomputing content_sha256 still fails semantic verification.
        """
        pr9_file = ROOT / "docs" / "release-evidence" / "v3.0.0-reissue.json"
        std018_file = ROOT / "docs" / "release-evidence" / "std018-current-snapshot.json"
        self.assertTrue(pr9_file.exists(), f"PR9 evidence file missing: {pr9_file}")
        self.assertTrue(std018_file.exists(), f"Std-018 evidence file missing: {std018_file}")

        pr9_data = json.loads(pr9_file.read_text(encoding="utf-8"))
        std018_data = json.loads(std018_file.read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp = Path(tmp_dir)

            def run_baseline_verify(pr9_p: Path, std_p: Path, extra: list[str] | None = None) -> subprocess.CompletedProcess:
                cmd = [
                    sys.executable, str(ROOT / "tools" / "generate_engineering_baseline.py"),
                    "--project-root", str(ROOT),
                    "--release-evidence", str(pr9_p),
                    "--snapshot-evidence", str(std_p),
                    "--verify-only",
                ]
                if extra:
                    cmd.extend(extra)
                return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")

            def run_handoff_verify(pr9_p: Path, std_p: Path, extra: list[str] | None = None) -> subprocess.CompletedProcess:
                cmd = [
                    sys.executable, str(ROOT / "tools" / "generate_handoff.py"),
                    "--project-root", str(ROOT),
                    "--release-evidence", str(pr9_p),
                    "--snapshot-evidence", str(std_p),
                    "--verify-only",
                ]
                if extra:
                    cmd.extend(extra)
                return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")

            # --- Negative 1: 修改 PR9 candidate_commit -> FAIL ---
            # Std-018 current snapshot is valid, but PR9 historical error MUST NOT be masked
            p1 = tmp / "pr9_neg1.json"
            p1.write_text(json.dumps(dict(pr9_data, candidate_commit="0000000000000000000000000000000000000000")), encoding="utf-8")
            res1 = run_baseline_verify(p1, std018_file)
            self.assertNotEqual(res1.returncode, 0)
            self.assertIn("candidate_commit", res1.stdout)

            # --- Negative 2: 修改 PR9 historical Run ID -> FAIL ---
            p2 = tmp / "pr9_neg2.json"
            p2.write_text(json.dumps(dict(pr9_data, push_run_id="99999999991")), encoding="utf-8")
            res2 = run_baseline_verify(p2, std018_file)
            self.assertNotEqual(res2.returncode, 0)
            self.assertTrue("push_run_id" in res2.stdout or "ci_run_id" in res2.stdout)

            # --- Negative 3: 修改 PR9 test_count -> FAIL ---
            p3 = tmp / "pr9_neg3.json"
            p3.write_text(json.dumps(dict(pr9_data, test_count=999)), encoding="utf-8")
            res3 = run_baseline_verify(p3, std018_file)
            self.assertNotEqual(res3.returncode, 0)
            self.assertTrue("test count" in res3.stdout or "test_count" in res3.stdout)

            # --- Negative 4: 修改 Std018 snapshot_commit -> FAIL ---
            # PR9 historical evidence is valid, but Std-018 error MUST NOT be masked
            s4 = tmp / "std_neg4.json"
            s4.write_text(json.dumps(dict(std018_data, snapshot_commit="1111111111111111111111111111111111111111")), encoding="utf-8")
            res4_b = run_baseline_verify(pr9_file, s4)
            self.assertNotEqual(res4_b.returncode, 0)
            self.assertIn("snapshot_commit", res4_b.stdout)
            res4_h = run_handoff_verify(pr9_file, s4)
            self.assertNotEqual(res4_h.returncode, 0)
            self.assertIn("snapshot_commit", res4_h.stdout)

            # --- Negative 5: 修改 Std018 latest CI Commit -> FAIL ---
            s5 = tmp / "std_neg5.json"
            s5.write_text(json.dumps(dict(std018_data, last_verified_ci_commit="2222222222222222222222222222222222222222")), encoding="utf-8")
            res5 = run_baseline_verify(pr9_file, s5)
            self.assertNotEqual(res5.returncode, 0)
            self.assertTrue("last_verified_ci_commit" in res5.stdout or "ci_commit" in res5.stdout)

            # --- Negative 6: 修改 Std018 Push Run -> FAIL ---
            s6 = tmp / "std_neg6.json"
            s6.write_text(json.dumps(dict(std018_data, push_run_id="99999999993")), encoding="utf-8")
            res6 = run_baseline_verify(pr9_file, s6)
            self.assertNotEqual(res6.returncode, 0)
            self.assertTrue("push_run_id" in res6.stdout or "ci_run_id" in res6.stdout)

            # --- Negative 7: 修改 Std018 PR Run -> FAIL ---
            s7 = tmp / "std_neg7.json"
            s7.write_text(json.dumps(dict(std018_data, pr_run_id="99999999994")), encoding="utf-8")
            res7 = run_baseline_verify(pr9_file, s7)
            self.assertNotEqual(res7.returncode, 0)
            self.assertIn("pr_run_id", res7.stdout)

            # --- Negative 8: 修改 Std018 TEST_COUNT -> FAIL ---
            s8 = tmp / "std_neg8.json"
            s8.write_text(json.dumps(dict(std018_data, test_count=999)), encoding="utf-8")
            res8 = run_baseline_verify(pr9_file, s8)
            self.assertNotEqual(res8.returncode, 0)
            self.assertTrue("test count" in res8.stdout or "test_count" in res8.stdout)

            # --- Negative 9: 修改 Std018 PR 状态 -> FAIL ---
            s9 = tmp / "std_neg9.json"
            s9.write_text(json.dumps(dict(std018_data, pr_status="MERGED")), encoding="utf-8")
            res9 = run_baseline_verify(pr9_file, s9)
            self.assertNotEqual(res9.returncode, 0)
            self.assertTrue("pr_status" in res9.stdout or "PR status" in res9.stdout)

            # --- Negative 10: 修改 Std018 main_head -> FAIL ---
            s10 = tmp / "std_neg10.json"
            s10.write_text(json.dumps(dict(std018_data, main_head="4444444444444444444444444444444444444444")), encoding="utf-8")
            res10 = run_baseline_verify(pr9_file, s10)
            self.assertNotEqual(res10.returncode, 0)
            self.assertIn("main_head", res10.stdout)

            # --- Negative 11: 删除 Std018 current evidence -> BLOCK ---
            missing_snapshot_ev = tmp / "missing-std018-snapshot.json"
            res11_b = run_baseline_verify(pr9_file, missing_snapshot_ev)
            self.assertNotEqual(res11_b.returncode, 0)
            self.assertTrue("RELEASE_EVIDENCE_NOT_FOUND" in (res11_b.stdout + res11_b.stderr) or "snapshot evidence error" in res11_b.stdout)
            res11_h = run_handoff_verify(pr9_file, missing_snapshot_ev)
            self.assertNotEqual(res11_h.returncode, 0)
            self.assertTrue("RELEASE_EVIDENCE_NOT_FOUND" in (res11_h.stdout + res11_h.stderr) or "snapshot evidence error" in res11_h.stdout)

            # --- Negative 12: 篡改 Markdown 并重新计算 SHA256 -> FAIL ---
            from tools.validate_approval_contract import compute_canonical_document_sha256
            base_md = (ROOT / "docs" / "当前权威基线.md").read_text(encoding="utf-8")
            tampered_base_md = base_md.replace(str(std018_data["push_run_id"]), "99999999995")
            new_sha_base = compute_canonical_document_sha256(tampered_base_md)
            tampered_base_md = re.sub(r'content_sha256:\s*"[^"]+"', f'content_sha256: "{new_sha_base}"', tampered_base_md)
            tampered_base_path = tmp / "tampered_baseline.md"
            tampered_base_path.write_text(tampered_base_md, encoding="utf-8")

            res12 = run_baseline_verify(pr9_file, std018_file, extra=["--output", str(tampered_base_path)])
            self.assertNotEqual(res12.returncode, 0, "Tampered baseline MUST fail verify-only even with matching content_sha256")
            self.assertIn("mismatches", res12.stdout)

    def test_b17_duplicate_scope_and_field_uniqueness_negative_tests(self) -> None:
        """STD-034 / STD-035 (Std-018): 12 negative test cases for scope and field uniqueness enforcement
        in generate_engineering_baseline.py and generate_handoff.py.
        Ensures dual-generator rejection of duplicate scope headings, duplicate fields
        (including same-line duplicates), missing fields, appended conflicting values,
        cross-scope evidence substitution, tampering after hash recomputation, missing
        evidence files, and release-flow status tampering.
        """
        pr9_file = ROOT / "docs" / "release-evidence" / "v3.0.0-reissue.json"
        std018_file = ROOT / "docs" / "release-evidence" / "std018-current-snapshot.json"
        self.assertTrue(pr9_file.exists(), f"PR9 evidence file missing: {pr9_file}")
        self.assertTrue(std018_file.exists(), f"Std-018 evidence file missing: {std018_file}")

        baseline_raw = (ROOT / "docs" / "当前权威基线.md").read_text(encoding="utf-8")
        handoff_raw = (ROOT / "docs" / "CROSS-SESSION-HANDOFF.md").read_text(encoding="utf-8")

        from tools.validate_approval_contract import compute_canonical_document_sha256

        def write_with_sha(content: str, out_p: Path) -> Path:
            csha = compute_canonical_document_sha256(content)
            updated = re.sub(r'content_sha256:\s*"[^"]*"', f'content_sha256: "{csha}"', content)
            out_p.write_text(updated, encoding="utf-8")
            return out_p

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp = Path(tmp_dir)

            def run_baseline_verify(extra: list) -> subprocess.CompletedProcess:
                cmd = [
                    sys.executable, str(ROOT / "tools" / "generate_engineering_baseline.py"),
                    "--project-root", str(ROOT),
                    "--release-evidence", str(pr9_file),
                    "--snapshot-evidence", str(std018_file),
                    "--verify-only",
                ] + extra
                return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")

            def run_handoff_verify(extra: list) -> subprocess.CompletedProcess:
                cmd = [
                    sys.executable, str(ROOT / "tools" / "generate_handoff.py"),
                    "--project-root", str(ROOT),
                    "--release-evidence", str(pr9_file),
                    "--snapshot-evidence", str(std018_file),
                    "--verify-only",
                ] + extra
                return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")

            # 1. PR9 scope heading duplicated in baseline -> FAIL (DUPLICATE_SCOPE_SECTION)
            m1 = baseline_raw + "\n\n### 9.9 重复作用域副本 (PR9_HISTORICAL_RELEASE_EVIDENCE)\n- 冗余内容\n"
            p1 = write_with_sha(m1, tmp / "b_neg1.md")
            res1 = run_baseline_verify(["--output", str(p1)])
            self.assertNotEqual(res1.returncode, 0)
            self.assertIn("DUPLICATE_SCOPE_SECTION", res1.stdout)

            # 2. Std018 scope heading duplicated in baseline -> FAIL (DUPLICATE_SCOPE_SECTION)
            m2 = baseline_raw + "\n\n### 9.10 重复作用域副本 (STD018_CURRENT_SNAPSHOT)\n- 冗余内容\n"
            p2 = write_with_sha(m2, tmp / "b_neg2.md")
            res2 = run_baseline_verify(["--output", str(p2)])
            self.assertNotEqual(res2.returncode, 0)
            self.assertIn("DUPLICATE_SCOPE_SECTION", res2.stdout)

            # 3. PR9 field duplicated with conflicting value in baseline -> FAIL (DUPLICATE_FIELD)
            m3 = baseline_raw.replace(
                "- **代码候选 Commit (`candidate_commit`)**：`336114861b2c720106a6076956eef08c9cd6ded7`",
                "- **代码候选 Commit (`candidate_commit`)**：`336114861b2c720106a6076956eef08c9cd6ded7`\n- **代码候选 Commit (`candidate_commit`)**：`0000000000000000000000000000000000000000`"
            )
            p3 = write_with_sha(m3, tmp / "b_neg3.md")
            res3 = run_baseline_verify(["--output", str(p3)])
            self.assertNotEqual(res3.returncode, 0)
            self.assertIn("DUPLICATE_FIELD", res3.stdout)

            # 4. Std018 field duplicated with conflicting value in baseline -> FAIL (DUPLICATE_FIELD)
            m4 = baseline_raw.replace(
                "- **Push Run ID**：`42983601133`",
                "- **Push Run ID**：`42983601133`\n- **Push Run ID**：`99999999999`"
            )
            p4 = write_with_sha(m4, tmp / "b_neg4.md")
            res4 = run_baseline_verify(["--output", str(p4)])
            self.assertNotEqual(res4.returncode, 0)
            self.assertIn("DUPLICATE_FIELD", res4.stdout)

            # 5. Valid field followed by appended erroneous field -> FAIL (DUPLICATE_FIELD)
            m5 = baseline_raw.replace(
                "- **PR Run ID**：`42983609802`",
                "- **PR Run ID**：`42983609802`\n- **PR Run ID**：`42983609802`"
            )
            p5 = write_with_sha(m5, tmp / "b_neg5.md")
            res5 = run_baseline_verify(["--output", str(p5)])
            self.assertNotEqual(res5.returncode, 0)
            self.assertIn("DUPLICATE_FIELD", res5.stdout)

            # 6. Delete PR9 required field in baseline -> FAIL (MISSING_FIELD)
            m6 = baseline_raw.replace("- **代码候选 Commit (`candidate_commit`)**：`336114861b2c720106a6076956eef08c9cd6ded7`\n", "")
            p6 = write_with_sha(m6, tmp / "b_neg6.md")
            res6 = run_baseline_verify(["--output", str(p6)])
            self.assertNotEqual(res6.returncode, 0)
            self.assertIn("MISSING_FIELD", res6.stdout)

            # 7. Delete Std018 required field in baseline -> FAIL (MISSING_FIELD)
            m7 = baseline_raw.replace("- **当前工程候选 Commit (`candidate_commit`)**：`21939da5e13eb39dedd0557561e88e1342be694c`\n", "")
            p7 = write_with_sha(m7, tmp / "b_neg7.md")
            res7 = run_baseline_verify(["--output", str(p7)])
            self.assertNotEqual(res7.returncode, 0)
            self.assertIn("MISSING_FIELD", res7.stdout)

            # 8. Cross-scope isolation: PR9 valid, Std018 invalid in Handoff -> FAIL
            m8 = handoff_raw.replace("- **PR Run ID**：`42983609802`", "- **PR Run ID**：`88888888888`")
            p8 = write_with_sha(m8, tmp / "h_neg8.md")
            res8 = run_handoff_verify(["--output", str(p8)])
            self.assertNotEqual(res8.returncode, 0)
            self.assertIn("pr_run_id", res8.stdout)

            # 9. Cross-scope isolation: Std018 valid, PR9 invalid in Handoff -> FAIL
            m9 = handoff_raw.replace("- **Push Run ID**：`42843755347`", "- **Push Run ID**：`77777777777`")
            p9 = write_with_sha(m9, tmp / "h_neg9.md")
            res9 = run_handoff_verify(["--output", str(p9)])
            self.assertNotEqual(res9.returncode, 0)
            self.assertIn("push_run_id", res9.stdout)

            # 10. Baseline tampered then recomputed SHA256 -> FAIL
            m10 = baseline_raw.replace("21939da5e13eb39dedd0557561e88e1342be694c", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
            p10 = write_with_sha(m10, tmp / "b_neg10.md")
            res10 = run_baseline_verify(["--output", str(p10)])
            self.assertNotEqual(res10.returncode, 0)
            self.assertIn("mismatches", res10.stdout)

            # 11. Handoff tampered then recomputed SHA256 -> FAIL
            m11 = handoff_raw.replace("21939da5e13eb39dedd0557561e88e1342be694c", "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb")
            p11 = write_with_sha(m11, tmp / "h_neg11.md")
            res11 = run_handoff_verify(["--output", str(p11)])
            self.assertNotEqual(res11.returncode, 0)
            self.assertIn("mismatches", res11.stdout)

            # Handoff parity: duplicate PR9 and Std-018 scope headings must both block.
            h12 = handoff_raw + "\n\n### 4.9 Duplicate PR9 scope (PR9_HISTORICAL_RELEASE_EVIDENCE)\n- duplicate\n"
            p12 = write_with_sha(h12, tmp / "h_neg12.md")
            res12 = run_handoff_verify(["--output", str(p12)])
            self.assertNotEqual(res12.returncode, 0)
            self.assertIn("DUPLICATE_SCOPE_SECTION", res12.stdout)

            h13 = handoff_raw + "\n\n### 4.10 Duplicate Std018 scope (STD018_CURRENT_SNAPSHOT)\n- duplicate\n"
            p13 = write_with_sha(h13, tmp / "h_neg13.md")
            res13 = run_handoff_verify(["--output", str(p13)])
            self.assertNotEqual(res13.returncode, 0)
            self.assertIn("DUPLICATE_SCOPE_SECTION", res13.stdout)

            h14 = handoff_raw.replace(
                "- **Push Run ID**：`42843755347`",
                "- **Push Run ID**：`42843755347`\n- **Push Run ID**：`99999999998`",
                1,
            )
            p14 = write_with_sha(h14, tmp / "h_neg14.md")
            res14 = run_handoff_verify(["--output", str(p14)])
            self.assertNotEqual(res14.returncode, 0)
            self.assertIn("DUPLICATE_FIELD", res14.stdout)

            h15 = handoff_raw.replace(
                "- **Push Run ID**：`42983601133`",
                "- **Push Run ID**：`42983601133`\n- **Push Run ID**：`99999999999`",
                1,
            )
            p15 = write_with_sha(h15, tmp / "h_neg15.md")
            res15 = run_handoff_verify(["--output", str(p15)])
            self.assertNotEqual(res15.returncode, 0)
            self.assertIn("DUPLICATE_FIELD", res15.stdout)

            b16 = baseline_raw.replace(
                "- **Push Run ID**：`42983601133`",
                "- **Push Run ID**：`42983601133`；**Push Run ID**：`99999999999`",
                1,
            )
            p16 = write_with_sha(b16, tmp / "b_neg16.md")
            res16 = run_baseline_verify(["--output", str(p16)])
            self.assertNotEqual(res16.returncode, 0)
            self.assertIn("DUPLICATE_FIELD", res16.stdout)

            h17 = handoff_raw.replace(
                "- **Push Run ID**：`42983601133`",
                "- **Push Run ID**：`42983601133`；**Push Run ID**：`99999999999`",
                1,
            )
            p17 = write_with_sha(h17, tmp / "h_neg17.md")
            res17 = run_handoff_verify(["--output", str(p17)])
            self.assertNotEqual(res17.returncode, 0)
            self.assertIn("DUPLICATE_FIELD", res17.stdout)

            h18 = handoff_raw.replace(
                "- **发布流程状态 (`release_flow_status`)**：`IN_PROGRESS`",
                "- **发布流程状态 (`release_flow_status`)**：`RELEASED`",
                1,
            )
            p18 = write_with_sha(h18, tmp / "h_neg18.md")
            res18 = run_handoff_verify(["--output", str(p18)])
            self.assertNotEqual(res18.returncode, 0)
            self.assertIn("release_flow_status", res18.stdout)

            b19 = baseline_raw.replace(
                "- **发布流程状态 (`release_flow_status`)**：`IN_PROGRESS`",
                "- **发布流程状态 (`release_flow_status`)**：`RELEASED`",
                1,
            )
            p19 = write_with_sha(b19, tmp / "b_neg19.md")
            res19 = run_baseline_verify(["--output", str(p19)])
            self.assertNotEqual(res19.returncode, 0)
            self.assertIn("release_flow_status", res19.stdout)

            h20 = handoff_raw.replace(
                "- **PR Run ID**：`42983609802`\n",
                "",
                1,
            )
            p20 = write_with_sha(h20, tmp / "h_neg20.md")
            res20 = run_handoff_verify(["--output", str(p20)])
            self.assertNotEqual(res20.returncode, 0)
            self.assertIn("MISSING_FIELD", res20.stdout)
            # 12. Missing Std018 evidence file -> BLOCK
            missing_ev = tmp / "missing-std018.json"
            res12_b = subprocess.run([
                sys.executable, str(ROOT / "tools" / "generate_engineering_baseline.py"),
                "--project-root", str(ROOT),
                "--release-evidence", str(pr9_file),
                "--snapshot-evidence", str(missing_ev),
                "--verify-only",
            ], capture_output=True, text=True, encoding="utf-8")
            self.assertNotEqual(res12_b.returncode, 0)
            self.assertTrue("RELEASE_EVIDENCE_NOT_FOUND" in (res12_b.stdout + res12_b.stderr) or "snapshot evidence error" in res12_b.stdout)

            res12_h = subprocess.run([
                sys.executable, str(ROOT / "tools" / "generate_handoff.py"),
                "--project-root", str(ROOT),
                "--release-evidence", str(pr9_file),
                "--snapshot-evidence", str(missing_ev),
                "--verify-only",
            ], capture_output=True, text=True, encoding="utf-8")
            self.assertNotEqual(res12_h.returncode, 0)
            self.assertTrue("RELEASE_EVIDENCE_NOT_FOUND" in (res12_h.stdout + res12_h.stderr) or "snapshot evidence error" in res12_h.stdout)

    def test_b18_v300_released_evidence_and_three_chains_authenticity_governance(self) -> None:
        """STD-034 / STD-035 (Std-019): 22 test cases for v3.0.0 RELEASED evidence, three independent verification
        chains (Main CI, PR CI, PR Merge Authenticity), remote Tag verification, and dynamic Git state governance.
        """
        canonical_repo = "xiefeifeihu/AI-Engineering-Standards"
        repo_owner = "xiefeifeihu"
        peeled_commit = "8b223019c254e0edeb94576b94af46c1e48b0316"
        tag_obj_sha = "8256bb384e62894219db0992a2cb57e16d4fa8cd"
        pr_head_sha = "a6d3284e14c609d8284f2812c206e913a00a0c07"
        pr_head_ref = "fix/std-016-merged-pr-run-evidence"
        main_run_id = "42996232217"
        pr_run_id = "42995008952"
        pr_number = 10
        release_tag = "v3.0.0"
        workflow_path = ".github/workflows/standards-ci.yml"

        base_released_evidence = {
            "repository": canonical_repo,
            "version": "3.0.0",
            "pr_number": pr_number,
            "pr_status": "MERGED",
            "main_head": peeled_commit,
            "candidate_commit": peeled_commit,
            "snapshot_commit": peeled_commit,
            "last_verified_ci_commit": peeled_commit,
            "main_ci_run_id": main_run_id,
            "push_run_id": main_run_id,
            "push_head_branch": "main",
            "pr_run_id": pr_run_id,
            "ci_status": "PASS",
            "test_count": 222,
            "test_failed": 0,
            "test_skipped": 0,
            "windows_status": "PASS",
            "ubuntu_status": "PASS",
            "old_tag_deleted": True,
            "old_tag_object": "325008af90a1e6dcc88ff714c9ec4e7ecee86ec6",
            "old_tag_peeled_commit": "1d5cbbd6710bef749c8f79e9c1fd21dd14223b1b",
            "old_tag_bundle_sha256": "45bc3e455fc06b96a669ba9d7c44195f5dfb4e42e55397d795200942e434ebfc",
            "release_flow_status": "RELEASED",
            "release_tag": release_tag,
            "tag_object_sha": tag_obj_sha,
            "peeled_commit": peeled_commit,
            "tag_publish_status": "PASS",
            "pr_merged": True,
            "pr_merged_by": repo_owner,
            "task_id": "Std-019-V3-0-0-POST-RELEASE-CLOSEOUT",
        }

        base_main_run_data = {
            "id": int(main_run_id),
            "name": "Standards Schema Validation & Governance CI (STD-034)",
            "head_sha": peeled_commit,
            "headSha": peeled_commit,
            "event": "push",
            "status": "completed",
            "conclusion": "success",
            "path": workflow_path,
            "head_branch": "main",
            "headBranch": "main",
            "repository": {"full_name": canonical_repo, "name": "AI-Engineering-Standards"},
            "jobs": [
                {"name": "Validate Schemas, Docs, Baseline, Handoff, Sync & Approval Contracts (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                {"name": "Validate Schemas, Docs, Baseline, Handoff, Sync & Approval Contracts (windows-latest)", "status": "completed", "conclusion": "success"},
                {"name": "Publish Standards Tag after main CI", "status": "completed", "conclusion": "success"},
            ],
        }

        base_pr_run_data = {
            "id": int(pr_run_id),
            "name": "Standards Schema Validation & Governance CI (STD-034)",
            "head_sha": pr_head_sha,
            "headSha": pr_head_sha,
            "event": "pull_request",
            "status": "completed",
            "conclusion": "success",
            "path": workflow_path,
            "head_branch": pr_head_ref,
            "headBranch": pr_head_ref,
            "repository": {"full_name": canonical_repo, "name": "AI-Engineering-Standards"},
            "pull_requests": [
                {"number": pr_number, "base": {"ref": "main"}, "head": {"ref": pr_head_ref, "sha": pr_head_sha}}
            ],
            "jobs": [
                {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
            ],
        }

        base_pr_api_data = {
            "number": pr_number,
            "state": "closed",
            "merged": True,
            "merged_at": "2026-11-11T09:33:50Z",
            "merge_commit_sha": peeled_commit,
            "merged_by": {"login": repo_owner},
            "base": {"ref": "main", "sha": "3cd42b69049b148bceea1324d4f8212393cb96df"},
            "head": {"ref": pr_head_ref, "sha": pr_head_sha},
        }

        valid_ls_remote = f"{tag_obj_sha}\trefs/tags/{release_tag}\n{peeled_commit}\trefs/tags/{release_tag}^{{}}\n"

        # 1. 正向用例：RELEASED 完整三链 + Annotated Tag 全部通过 -> PASS
        st1, errs1, det1 = verify_github_ci_runs(
            base_released_evidence,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: base_main_run_data,
                pr_run_id: base_pr_run_data,
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_data_map={str(pr_number): base_pr_api_data},
        )
        self.assertEqual(st1, "PASS")
        self.assertEqual(errs1, [])
        self.assertTrue(det1["tag_publish_verified"])
        self.assertEqual(det1["chains"]["chain_a_main_ci"], "PASS")
        self.assertEqual(det1["chains"]["chain_b_pr_ci"], "PASS")
        self.assertEqual(det1["chains"]["chain_c_pr_merge"], "PASS")

        # 2. 负向用例：PR Run ID 错误
        ev2 = dict(base_released_evidence, pr_run_id="99999999999")
        st2, errs2, _ = verify_github_ci_runs(
            ev2,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: base_main_run_data,
                "99999999999": dict(base_pr_run_data, id=11111111111),
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_data_map={str(pr_number): base_pr_api_data},
        )
        self.assertEqual(st2, "FAIL")
        self.assertTrue(any("id mismatch" in e.lower() for e in errs2))

        # 3. 负向用例：PR Run HEAD 与 PR HEAD 不一致
        sim3_pr = dict(base_pr_run_data, head_sha="0000000000000000000000000000000000000000", headSha="0000000000000000000000000000000000000000")
        st3, errs3, det3 = verify_github_ci_runs(
            base_released_evidence,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: base_main_run_data,
                pr_run_id: sim3_pr,
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_data_map={str(pr_number): base_pr_api_data},
        )
        self.assertEqual(st3, "FAIL")
        self.assertTrue(any("head_sha mismatch" in e.lower() for e in errs3))
        self.assertEqual(det3["chains"]["chain_b_pr_ci"], "FAIL")
        self.assertEqual(det3["chains"]["chain_c_pr_merge"], "PASS")

        # 4. 负向用例：PR base.ref 不为 main
        sim4_pr_api = dict(base_pr_api_data, base={"ref": "feat/untrusted-branch"})
        st4, errs4, _ = verify_github_ci_runs(
            base_released_evidence,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: base_main_run_data,
                pr_run_id: base_pr_run_data,
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_data_map={str(pr_number): sim4_pr_api},
        )
        self.assertEqual(st4, "FAIL")
        self.assertTrue(any("base.ref" in e.lower() or "base ref" in e.lower() for e in errs4))

        # 5. 负向用例：PR merged_by 不是仓库 Owner
        sim5_pr_api = dict(base_pr_api_data, merged_by={"login": "unauthorized-contributor"})
        st5, errs5, det5 = verify_github_ci_runs(
            base_released_evidence,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: base_main_run_data,
                pr_run_id: base_pr_run_data,
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_data_map={str(pr_number): sim5_pr_api},
        )
        self.assertEqual(st5, "FAIL")
        self.assertTrue(any("not repository owner" in e.lower() or "merged by" in e.lower() for e in errs5))
        self.assertEqual(det5["chains"]["chain_c_pr_merge"], "FAIL")
        self.assertEqual(det5["chains"]["chain_b_pr_ci"], "PASS")

        # 6. 负向用例：PR merge_commit_sha 缺失
        sim6_pr_api = dict(base_pr_api_data, merge_commit_sha=None)
        st6, errs6, _ = verify_github_ci_runs(
            base_released_evidence,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: base_main_run_data,
                pr_run_id: base_pr_run_data,
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_data_map={str(pr_number): sim6_pr_api},
        )
        self.assertEqual(st6, "FAIL")
        self.assertTrue(any("merge_commit_sha is missing" in e.lower() for e in errs6))

        # 7. 负向用例：PR merge_commit_sha 与 peeled_commit 不一致
        sim7_pr_api = dict(base_pr_api_data, merge_commit_sha="1111111111111111111111111111111111111111")
        st7, errs7, _ = verify_github_ci_runs(
            base_released_evidence,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: base_main_run_data,
                pr_run_id: base_pr_run_data,
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_data_map={str(pr_number): sim7_pr_api},
        )
        self.assertEqual(st7, "FAIL")
        self.assertTrue(any("merge commit" in e.lower() for e in errs7))

        # 8. 负向用例：Main CI head_sha 与 peeled_commit 不一致
        sim8_main = dict(base_main_run_data, head_sha="2222222222222222222222222222222222222222", headSha="2222222222222222222222222222222222222222")
        st8, errs8, _ = verify_github_ci_runs(
            base_released_evidence,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: sim8_main,
                pr_run_id: base_pr_run_data,
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_data_map={str(pr_number): base_pr_api_data},
        )
        self.assertEqual(st8, "FAIL")
        self.assertTrue(any("head_sha mismatch" in e.lower() for e in errs8))

        # 9. 负向用例：Main CI Windows Job 失败
        sim9_main = dict(base_main_run_data, jobs=[
            {"name": "Validate Schemas (ubuntu-latest)", "status": "completed", "conclusion": "success"},
            {"name": "Validate Schemas (windows-latest)", "status": "completed", "conclusion": "failure"},
            {"name": "Publish Standards Tag after main CI", "status": "completed", "conclusion": "success"},
        ])
        st9, errs9, _ = verify_github_ci_runs(
            base_released_evidence,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: sim9_main,
                pr_run_id: base_pr_run_data,
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_data_map={str(pr_number): base_pr_api_data},
        )
        self.assertEqual(st9, "FAIL")
        self.assertTrue(any("windows job conclusion" in e.lower() for e in errs9))

        # 10. 负向用例：Main CI Ubuntu Job 失败
        sim10_main = dict(base_main_run_data, jobs=[
            {"name": "Validate Schemas (ubuntu-latest)", "status": "completed", "conclusion": "failure"},
            {"name": "Validate Schemas (windows-latest)", "status": "completed", "conclusion": "success"},
            {"name": "Publish Standards Tag after main CI", "status": "completed", "conclusion": "success"},
        ])
        st10, errs10, _ = verify_github_ci_runs(
            base_released_evidence,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: sim10_main,
                pr_run_id: base_pr_run_data,
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_data_map={str(pr_number): base_pr_api_data},
        )
        self.assertEqual(st10, "FAIL")
        self.assertTrue(any("ubuntu job conclusion" in e.lower() for e in errs10))

        # 11. 负向用例：Main CI Tag Publish Job 失败
        sim11_main = dict(base_main_run_data, jobs=[
            {"name": "Validate Schemas (ubuntu-latest)", "status": "completed", "conclusion": "success"},
            {"name": "Validate Schemas (windows-latest)", "status": "completed", "conclusion": "success"},
            {"name": "Publish Standards Tag after main CI", "status": "completed", "conclusion": "failure"},
        ])
        st11, errs11, _ = verify_github_ci_runs(
            base_released_evidence,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: sim11_main,
                pr_run_id: base_pr_run_data,
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_data_map={str(pr_number): base_pr_api_data},
        )
        self.assertEqual(st11, "FAIL")
        self.assertTrue(any("tag publish job" in e.lower() for e in errs11))

        # 12. 负向用例：远端 Tag 缺失
        st12, errs12 = verify_git_tag(ROOT, release_tag, tag_obj_sha, peeled_commit, simulate_ls_remote="")
        self.assertEqual(st12, "FAIL")
        self.assertTrue(any("not found" in e.lower() for e in errs12))

        # 13. 负向用例：远端 Tag Object SHA 不匹配
        bad_obj_ls = f"3333333333333333333333333333333333333333\trefs/tags/{release_tag}\n{peeled_commit}\trefs/tags/{release_tag}^{{}}\n"
        st13, errs13 = verify_git_tag(ROOT, release_tag, tag_obj_sha, peeled_commit, simulate_ls_remote=bad_obj_ls)
        self.assertEqual(st13, "FAIL")
        self.assertTrue(any("object sha mismatch" in e.lower() for e in errs13))

        # 14. 负向用例：远端 Peeled Commit 不匹配
        bad_peeled_ls = f"{tag_obj_sha}\trefs/tags/{release_tag}\n4444444444444444444444444444444444444444\trefs/tags/{release_tag}^{{}}\n"
        st14, errs14 = verify_git_tag(ROOT, release_tag, tag_obj_sha, peeled_commit, simulate_ls_remote=bad_peeled_ls)
        self.assertEqual(st14, "FAIL")
        self.assertTrue(any("peeled commit mismatch" in e.lower() for e in errs14))

        # 15. 负向用例：Lightweight Tag 被拒绝
        lightweight_ls = f"{peeled_commit}\trefs/tags/{release_tag}\n"
        st15, errs15 = verify_git_tag(ROOT, release_tag, tag_obj_sha, peeled_commit, simulate_ls_remote=lightweight_ls)
        self.assertEqual(st15, "FAIL")
        self.assertTrue(any("lightweight" in e.lower() or "not an annotated tag" in e.lower() for e in errs15))

        # 16. 负向用例：API 不可达返回 NOT_VERIFIABLE
        st16, errs16, _ = verify_github_ci_runs(
            base_released_evidence,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: base_main_run_data,
                pr_run_id: base_pr_run_data,
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_error_map={str(pr_number): "HTTP 503: GitHub API Service Unavailable"},
        )
        self.assertEqual(st16, "NOT_VERIFIABLE")
        self.assertTrue(any("service unavailable" in e.lower() or "not accessible" in e.lower() for e in errs16))

        # 17. 负向用例：PR API 缺失 number 必须 FAIL
        sim17_pr_api = dict(base_pr_api_data)
        sim17_pr_api.pop("number", None)
        st17, errs17, _ = verify_github_ci_runs(
            base_released_evidence,
            project_root=ROOT,
            simulate_data_map={
                main_run_id: base_main_run_data,
                pr_run_id: base_pr_run_data,
                "ls_remote": valid_ls_remote,
            },
            simulate_pr_data_map={str(pr_number): sim17_pr_api},
        )
        self.assertEqual(st17, "FAIL")
        self.assertTrue(any("PR_NUMBER_MISSING" in e for e in errs17))

        # 18. 正常生成流程必须使用显式 snapshot/final evidence 路径
        with patch("tools.generate_engineering_baseline.load_release_evidence", wraps=load_release_evidence) as baseline_loader:
            build_engineering_baseline(
                project_root=ROOT,
                release_evidence_path="docs/release-evidence/v3.0.0-reissue.json",
                snapshot_evidence_path="docs/release-evidence/std018-current-snapshot.json",
                final_evidence_path="docs/release-evidence/std019-final-release.json",
            )
            baseline_paths = [str(call.args[1]) for call in baseline_loader.call_args_list if len(call.args) > 1]
            self.assertIn("docs/release-evidence/std018-current-snapshot.json", baseline_paths)
            self.assertIn("docs/release-evidence/std019-final-release.json", baseline_paths)
        with patch("tools.generate_handoff.load_release_evidence", wraps=load_release_evidence) as handoff_loader:
            build_handoff_payload(
                project_root=ROOT,
                task_id="Std-019-V3-0-0-POST-RELEASE-CLOSEOUT",
                release_evidence_path="docs/release-evidence/v3.0.0-reissue.json",
                snapshot_evidence_path="docs/release-evidence/std018-current-snapshot.json",
                final_evidence_path="docs/release-evidence/std019-final-release.json",
            )
            handoff_paths = [str(call.args[1]) for call in handoff_loader.call_args_list if len(call.args) > 1]
            self.assertIn("docs/release-evidence/std018-current-snapshot.json", handoff_paths)
            self.assertIn("docs/release-evidence/std019-final-release.json", handoff_paths)

        # 19. 显式 version 查询不被 final evidence 覆盖
        resolved_211 = resolve_release_evidence_path(ROOT, version="2.11.0")
        self.assertIn("v2.11.0", resolved_211.name)
        self.assertNotIn("std019", resolved_211.name)

        # 20. 发布证据三作用域重复/缺失字段负向测试
        baseline_text = (ROOT / "docs" / "当前权威基线.md").read_text(encoding="utf-8")
        from tools.generate_engineering_baseline import extract_scope_content
        _, miss_errs = extract_scope_content(baseline_text, "NON_EXISTENT_SCOPE_TEST")
        self.assertTrue(any("SCOPE_SECTION_MISSING" in e for e in miss_errs))

        # 21. Handoff 动态 Git HEAD 篡改在 verify-only 被捕获
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp = Path(tmp_dir)
            from tools.validate_approval_contract import compute_canonical_document_sha256
            h_text = (ROOT / "docs" / "CROSS-SESSION-HANDOFF.md").read_text(encoding="utf-8")
            h_local = re.search(r'本地 HEAD \(\x60local_head\x60\)\*\*：\x60([0-9a-f]{40})\x60', h_text)
            self.assertIsNotNone(h_local, "Canonical handoff local_head field missing")
            h_local_line = "- **本地 HEAD (" + chr(96) + "local_head" + chr(96) + ")**：" + chr(96) + h_local.group(1) + chr(96)
            h_tampered_line = "- **本地 HEAD (" + chr(96) + "local_head" + chr(96) + ")**：" + chr(96) + "5555555555555555555555555555555555555555" + chr(96)
            tampered_h = h_text.replace(h_local_line, h_tampered_line, 1)
            t_sha = compute_canonical_document_sha256(tampered_h)
            tampered_h = re.sub(r'content_sha256:\s*"[^"]*"', f'content_sha256: "{t_sha}"', tampered_h)
            p_h = tmp / "CROSS-SESSION-HANDOFF.md"
            p_h.write_text(tampered_h, encoding="utf-8")
            res19 = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "generate_handoff.py"), "--project-root", str(ROOT), "--output", str(p_h), "--verify-only"],
                capture_output=True, text=True, encoding="utf-8"
            )
            self.assertNotEqual(res19.returncode, 0)
            self.assertTrue("mismatches" in res19.stdout or "FAIL" in res19.stdout)

        # 22. Baseline 动态 Git 状态不一致在 verify-only 被捕获
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp = Path(tmp_dir)
            b_text = (ROOT / "docs" / "当前权威基线.md").read_text(encoding="utf-8")
            b_local = re.search(r'本地 HEAD \(\x60local_head\x60\)\*\*：\x60([0-9a-f]{40})\x60', b_text)
            self.assertIsNotNone(b_local, "Canonical baseline local_head field missing")
            b_local_line = "- **本地 HEAD (" + chr(96) + "local_head" + chr(96) + ")**：" + chr(96) + b_local.group(1) + chr(96)
            b_tampered_line = "- **本地 HEAD (" + chr(96) + "local_head" + chr(96) + ")**：" + chr(96) + "6666666666666666666666666666666666666666" + chr(96)
            tampered_b = b_text.replace(b_local_line, b_tampered_line, 1)
            b_sha = compute_canonical_document_sha256(tampered_b)
            tampered_b = re.sub(r'content_sha256:\s*"[^"]*"', f'content_sha256: "{b_sha}"', tampered_b)
            p_b = tmp / "当前权威基线.md"
            p_b.write_text(tampered_b, encoding="utf-8")
            res20 = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "generate_engineering_baseline.py"), "--project-root", str(ROOT), "--output", str(p_b), "--verify-only"],
                capture_output=True, text=True, encoding="utf-8"
            )
            self.assertNotEqual(res20.returncode, 0)
            self.assertTrue("mismatches" in res20.stdout or "FAIL" in res20.stdout)

    # =========================================================================
    # C. Standards Sync Tool Tests
    # =========================================================================
    def test_c1_discover_latest_tag_and_semver_sorting(self) -> None:
        # Test SemVer sorting (v2.10.0 > v2.9.1 > v2.5.1, not lexical)
        tags = ["v2.5.1", "v2.10.0", "v2.9.1", "v2.11.0"]
        sorted_tags = sorted(tags, key=lambda t: parse_semver(t) or (0, 0, 0), reverse=True)
        self.assertEqual(sorted_tags, ["v2.11.0", "v2.10.0", "v2.9.1", "v2.5.1"])

        # Discover from local repository acting as remote
        res = discover_latest_official_tag(
            standards_root=ROOT,
            remote_url=str(ROOT),
            ci_status_override="PASS",
        )
        self.assertIn(res["status"], ("PASS", "NOT_VERIFIABLE"))
        self.assertIn(res["remote_latest_status"], ("PASS", "NOT_VERIFIABLE"))
        self.assertIn(res["tag"], ("v2.11.0", "v3.0.0", "v3.0.1", "v3.0.2", "v3.1.0", "v3.2.0", "v3.2.1", "v3.2.2"))
        if res["tag"] == "v3.2.2":
            self.assertEqual(res["version"], "3.2.2")
            self.assertRegex(res["peeled_commit"], r"^[0-9a-f]{40}$")
            self.assertRegex(res["tag_object_sha"], r"^[0-9a-f]{40}$")
            self.assertNotEqual(res["peeled_commit"], res["tag_object_sha"])
        elif res["tag"] == "v3.2.1":
            self.assertEqual(res["version"], "3.2.1")
            self.assertRegex(res["peeled_commit"], r"^[0-9a-f]{40}$")
            self.assertRegex(res["tag_object_sha"], r"^[0-9a-f]{40}$")
            self.assertNotEqual(res["peeled_commit"], res["tag_object_sha"])
        elif res["tag"] == "v3.2.0":
            self.assertEqual(res["version"], "3.2.0")
            self.assertEqual(res["peeled_commit"], "837a2f00756905aceb902afb47dc36e248578bc3")
            self.assertEqual(res["tag_object_sha"], "dc4d2e088a539a057113d6f11de50cbb867c265c")
        elif res["tag"] == "v3.1.0":
            self.assertEqual(res["version"], "3.1.0")
            self.assertEqual(res["peeled_commit"], "a7fbbb90507519ac089ca9a805113e583d149249")
            self.assertEqual(res["tag_object_sha"], "fae1ecb5a2d992acaedae2eccd3b175966d5966c")
        elif res["tag"] == "v3.0.2":
            self.assertEqual(res["version"], "3.0.2")
            self.assertEqual(res["peeled_commit"], "0c1b48a1a6ac2f205ca77b2c34665704f44044f6")
            self.assertEqual(res["tag_object_sha"], "56578f1b790ea4356cb671cdf1e3348cbd85f9ca")
        elif res["tag"] == "v3.0.1":
            self.assertEqual(res["version"], "3.0.1")
            self.assertEqual(res["peeled_commit"], "4facfdcd17a3003f04e7deaa3dbdcb320ff82afa")
            self.assertEqual(res["tag_object_sha"], "a712e1689dbd62dc87ecb166e60cc17b6c7fa1c4")
        elif res["tag"] == "v3.0.0":
            self.assertEqual(res["version"], "3.0.0")
            self.assertEqual(res["peeled_commit"], "8b223019c254e0edeb94576b94af46c1e48b0316")
            self.assertEqual(res["tag_object_sha"], "8256bb384e62894219db0992a2cb57e16d4fa8cd")
        else:
            self.assertEqual(res["version"], "2.11.0")
            self.assertEqual(res["tag_object_sha"], BASELINE_TAG_OBJ)
            self.assertEqual(res["peeled_commit"], BASELINE_COMMIT)

    def test_c2_annotated_tag_object_and_peeled_commit_verification(self) -> None:
        res = verify_project_lock(
            project_root=ROOT,
            standards_root=ROOT,
            remote_url=str(ROOT),
        )
        self.assertIn(res["status"], ("PASS", "NOT_VERIFIABLE"), f"Unexpected lock result: {res}")
        if res["status"] == "NOT_VERIFIABLE":
            self.assertTrue(res.get("offline_verified_lock"), f"Offline lock was not verified locally: {res}")
            self.assertEqual(res.get("remote_latest_status"), "NOT_VERIFIABLE")

    def test_c2b_offline_latest_release_must_not_report_pass(self) -> None:
        result = verify_project_lock(
            project_root=ROOT,
            standards_root=ROOT,
            remote_url=str(ROOT),
            simulate_offline=True,
        )
        self.assertEqual(result.get("status"), "NOT_VERIFIABLE")
        self.assertEqual(result.get("remote_latest_status"), "NOT_VERIFIABLE")
        self.assertTrue(result.get("offline_verified_lock"))

    def test_c2c_self_repo_prior_tag_ci_failure_does_not_deadlock_while_consumer_still_blocks(self) -> None:
        """Self-repo verify_project_lock recovers to NOT_VERIFIABLE (offline_verified_lock=True,
        self_ci_deadlock_bypass=True) when a prior official tag failed main CI—including when checked
        out on a feature branch without local refs/heads/main (only origin/main) or on detached HEAD—
        while downstream consumers MUST still BLOCK with MAIN_CI_FAILED, remote tag drift MUST still
        BLOCK, missing remote main MUST stay NOT_VERIFIABLE without fake bypass, and network
        unavailability MUST NOT fabricate self_ci_deadlock_bypass."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            canonical_url = "https://github.com/xiefeifeihu/AI-Engineering-Standards.git"

            # 1. Synthetic official bare remote explicitly providing refs/heads/main and annotated tag v3.2.2
            bare_remote = tmp_root / "official-origin.git"
            subprocess.run(["git", "init", "--bare", str(bare_remote)], capture_output=True, check=True)
            subprocess.run(
                ["git", "-C", str(bare_remote), "remote", "add", "origin", canonical_url],
                capture_output=True,
                check=True,
            )

            # 2. Isolated self-Standards repo fixture (never touches real ROOT main or released tags)
            self_repo = tmp_root / "standards_self"
            (self_repo / "standards").mkdir(parents=True)
            (self_repo / "standards" / "README.md").write_text("# Synthetic Standards\n", encoding="utf-8")
            (self_repo / "tools" / "standards_sync").mkdir(parents=True)
            shutil.copy2(
                ROOT / "tools" / "standards_sync" / "core.py",
                self_repo / "tools" / "standards_sync" / "core.py",
            )
            (self_repo / "schemas").mkdir(parents=True)
            shutil.copy2(
                ROOT / "schemas" / "standards-lock.schema.json",
                self_repo / "schemas" / "standards-lock.schema.json",
            )
            shutil.copy2(
                ROOT / "schemas" / "engineering-manifest.schema.json",
                self_repo / "schemas" / "engineering-manifest.schema.json",
            )
            (self_repo / "VERSION").write_text("3.2.2\n", encoding="utf-8")

            subprocess.run(["git", "init", str(self_repo)], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(self_repo), "checkout", "-B", "main"], capture_output=True, check=True)
            subprocess.run(
                ["git", "-C", str(self_repo), "config", "user.email", "test@standards.local"],
                capture_output=True,
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(self_repo), "config", "user.name", "Standards Test"],
                capture_output=True,
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(self_repo), "remote", "add", "origin", str(bare_remote)],
                capture_output=True,
                check=True,
            )
            subprocess.run(["git", "-C", str(self_repo), "add", "."], capture_output=True, check=True)
            subprocess.run(
                ["git", "-C", str(self_repo), "commit", "-m", "Release v3.2.2"],
                capture_output=True,
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(self_repo), "tag", "-a", "v3.2.2", "-m", "Standards v3.2.2"],
                capture_output=True,
                check=True,
            )

            tag_obj_sha = subprocess.run(
                ["git", "-C", str(self_repo), "rev-parse", "refs/tags/v3.2.2"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            ).stdout.strip()
            peeled_commit = subprocess.run(
                ["git", "-C", str(self_repo), "rev-parse", "refs/tags/v3.2.2^{commit}"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            ).stdout.strip()
            self.assertNotEqual(tag_obj_sha, peeled_commit)

            lock_obj = {
                "schema_version": "1.0.0",
                "repository": "xiefeifeihu/AI-Engineering-Standards",
                "version": "3.2.2",
                "tag": "v3.2.2",
                "tag_object_sha": tag_obj_sha,
                "peeled_commit": peeled_commit,
                "locked_at": "2026-12-17T13:41:08Z",
                "lock_reason": "Synthetic v3.2.2 official lock fixture",
                "approval_evidence_ref": "docs/release-evidence/v3.2.2.json",
                "ci_run_id": "50064246139",
                "ci_verification_status": "PASS",
                "previous_locks": [],
            }
            (self_repo / "standards.lock.json").write_text(json.dumps(lock_obj, indent=2), encoding="utf-8")

            self_manifest = yaml.safe_load((ROOT / "engineering-manifest.yaml").read_text(encoding="utf-8"))
            self_manifest["standards"]["version"] = "3.2.2"
            self_manifest["standards"]["tag"] = "v3.2.2"
            self_manifest["standards"]["tag_object_sha"] = tag_obj_sha
            self_manifest["standards"]["peeled_commit"] = peeled_commit
            (self_repo / "engineering-manifest.yaml").write_text(
                yaml.safe_dump(self_manifest, sort_keys=False, allow_unicode=True),
                encoding="utf-8",
            )

            subprocess.run(["git", "-C", str(self_repo), "add", "."], capture_output=True, check=True)
            subprocess.run(
                ["git", "-C", str(self_repo), "commit", "-m", "Lock v3.2.2"],
                capture_output=True,
                check=True,
            )
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(self_repo),
                    "push",
                    "origin",
                    "refs/heads/main:refs/heads/main",
                    "refs/tags/v3.2.2:refs/tags/v3.2.2",
                ],
                capture_output=True,
                check=True,
            )

            # Simulate GitHub Actions feature-branch checkout where local refs/heads/main is absent (only origin/main exists)
            subprocess.run(
                ["git", "-C", str(self_repo), "checkout", "-b", "feat/std-033-v330-consolidated-candidate"],
                capture_output=True,
                check=True,
            )
            subprocess.run(["git", "-C", str(self_repo), "branch", "-D", "main"], capture_output=True, check=True)

            # 3. Isolated downstream consumer repo locked to the exact same v3.2.2 quad
            cons_repo = tmp_root / "consumer_aikb"
            cons_repo.mkdir(parents=True)
            (cons_repo / "standards.lock.json").write_text(json.dumps(lock_obj, indent=2), encoding="utf-8")
            cons_manifest = json.loads(json.dumps(self_manifest))
            cons_manifest["project"]["id"] = "ai-kb"
            cons_manifest["project"]["name"] = "AI-KB"
            cons_manifest["project"]["repository"] = "xiefeifeihu/AI-KB"
            (cons_repo / "engineering-manifest.yaml").write_text(
                yaml.safe_dump(cons_manifest, sort_keys=False, allow_unicode=True),
                encoding="utf-8",
            )

            with patch(
                "tools.standards_sync.core.check_remote_main_ci",
                return_value=(
                    "FAIL",
                    50013482281,
                    "Required workflow '.github/workflows/standards-ci.yml' concluded 'failure'",
                ),
            ):
                # (a1) Self-repo on feature branch without local refs/heads/main (only origin/main) avoids circular CI deadlock
                self_res = verify_project_lock(
                    project_root=self_repo,
                    standards_root=self_repo,
                    remote_url=str(bare_remote),
                )
                self.assertEqual(self_res["status"], "NOT_VERIFIABLE", self_res)
                self.assertEqual(self_res["remote_latest_status"], "NOT_VERIFIABLE")
                self.assertTrue(self_res.get("offline_verified_lock"))
                self.assertTrue(self_res.get("self_ci_deadlock_bypass"))
                self.assertEqual(self_res.get("prior_tag_ci_status"), "FAIL")
                self.assertEqual(self_res.get("prior_tag_ci_run_id"), 50013482281)
                self.assertEqual(self_res.get("errors"), [])

                # (a2) Self-repo on detached HEAD with zero local branch refs (only origin/main) also avoids circular CI deadlock
                subprocess.run(
                    ["git", "-C", str(self_repo), "checkout", "--detach", "HEAD"],
                    capture_output=True,
                    check=True,
                )
                subprocess.run(
                    ["git", "-C", str(self_repo), "branch", "-D", "feat/std-033-v330-consolidated-candidate"],
                    capture_output=True,
                    check=True,
                )
                detached_res = verify_project_lock(
                    project_root=self_repo,
                    standards_root=self_repo,
                    remote_url=str(bare_remote),
                )
                self.assertEqual(detached_res["status"], "NOT_VERIFIABLE", detached_res)
                self.assertEqual(detached_res["remote_latest_status"], "NOT_VERIFIABLE")
                self.assertTrue(detached_res.get("offline_verified_lock"))
                self.assertTrue(detached_res.get("self_ci_deadlock_bypass"))
                self.assertEqual(detached_res.get("prior_tag_ci_status"), "FAIL")
                self.assertEqual(detached_res.get("errors"), [])

                # (b) Downstream consumer repo MUST STILL BLOCK strictly on MAIN_CI_FAILED
                cons_res = verify_project_lock(
                    project_root=cons_repo,
                    standards_root=self_repo,
                    remote_url=str(bare_remote),
                )
                self.assertEqual(cons_res["status"], "BLOCK", cons_res)
                self.assertFalse(cons_res.get("self_ci_deadlock_bypass"))
                self.assertTrue(
                    any("MAIN_CI_FAILED" in e for e in cons_res.get("errors", [])),
                    f"Consumer must still block with MAIN_CI_FAILED, got: {cons_res}",
                )

                # (c) Remote missing refs/heads/main MUST stay NOT_VERIFIABLE (REMOTE_MAIN_NOT_FOUND) without fake bypass
                no_main_remote = tmp_root / "no-main-origin.git"
                subprocess.run(["git", "init", "--bare", str(no_main_remote)], capture_output=True, check=True)
                subprocess.run(
                    ["git", "-C", str(no_main_remote), "remote", "add", "origin", canonical_url],
                    capture_output=True,
                    check=True,
                )
                subprocess.run(
                    [
                        "git",
                        "-C",
                        str(self_repo),
                        "push",
                        str(no_main_remote),
                        "HEAD:refs/heads/feat/no-main",
                        "refs/tags/v3.2.2:refs/tags/v3.2.2",
                    ],
                    capture_output=True,
                    check=True,
                )
                disc_no_main = discover_latest_official_tag(
                    standards_root=self_repo,
                    remote_url=str(no_main_remote),
                )
                self.assertEqual(disc_no_main["status"], "NOT_VERIFIABLE", disc_no_main)
                self.assertIn("REMOTE_MAIN_NOT_FOUND", str(disc_no_main.get("reason", "")))
                no_main_lock_res = verify_project_lock(
                    project_root=self_repo,
                    standards_root=self_repo,
                    remote_url=str(no_main_remote),
                )
                self.assertEqual(no_main_lock_res["status"], "NOT_VERIFIABLE", no_main_lock_res)
                self.assertTrue(no_main_lock_res.get("offline_verified_lock"))
                self.assertIsNone(no_main_lock_res.get("self_ci_deadlock_bypass"))

                # (d) Network unavailable MUST NOT fabricate self_ci_deadlock_bypass
                offline_res = verify_project_lock(
                    project_root=self_repo,
                    standards_root=self_repo,
                    remote_url=str(bare_remote),
                    simulate_offline=True,
                )
                self.assertEqual(offline_res["status"], "NOT_VERIFIABLE", offline_res)
                self.assertTrue(offline_res.get("offline_verified_lock"))
                self.assertIsNone(offline_res.get("self_ci_deadlock_bypass"))

            # (e) Self-repo MUST STILL BLOCK if remote tag refs drift from locked quad
            with patch(
                "tools.standards_sync.core.discover_latest_official_tag",
                return_value={
                    "status": "BLOCK",
                    "ci_run_id": 50013482281,
                    "reason": "MAIN_CI_FAILED: Required workflow '.github/workflows/standards-ci.yml' concluded 'failure'",
                    "tag_refs": {
                        "refs/tags/v3.2.2": "0" * 40,
                        "refs/tags/v3.2.2^{}": "1" * 40,
                    },
                },
            ):
                drift_res = verify_project_lock(
                    project_root=self_repo,
                    standards_root=self_repo,
                    remote_url=str(bare_remote),
                )
                self.assertEqual(drift_res["status"], "BLOCK", drift_res)
                self.assertTrue(
                    any("REMOTE_LOCK_TAG_MISMATCH" in e for e in drift_res.get("errors", [])),
                    f"Expected REMOTE_LOCK_TAG_MISMATCH, got: {drift_res}",
                )

    def test_a01_self_lock_and_consumer_remote_tag_verification_matrix(self) -> None:
        """A01 full matrix: missing remote tag, tag object replaced, peeled mismatch, network offline, prior CI failure, consumer strict block."""
        lock_data = json.loads((ROOT / "standards.lock.json").read_text(encoding="utf-8"))
        locked_tag = lock_data["tag"]
        locked_obj = lock_data["tag_object_sha"]
        locked_peeled = lock_data["peeled_commit"]

        with tempfile.TemporaryDirectory() as tmp:
            cons = Path(tmp) / "consumer_repo"
            cons.mkdir(parents=True, exist_ok=True)
            _copy_minimal_valid_project(cons)
            shutil.copy2(ROOT / "standards.lock.json", cons / "standards.lock.json")
            shutil.copy2(ROOT / "engineering-manifest.yaml", cons / "engineering-manifest.yaml")
            m_txt = (cons / "engineering-manifest.yaml").read_text(encoding="utf-8")
            m_txt = m_txt.replace(
                'repository: "xiefeifeihu/AI-Engineering-Standards"',
                'repository: "xiefeifeihu/AI-KB"',
            ).replace(
                'standards:\n  repository: "xiefeifeihu/AI-KB"',
                'standards:\n  repository: "xiefeifeihu/AI-Engineering-Standards"',
            )
            (cons / "engineering-manifest.yaml").write_text(m_txt, encoding="utf-8")

            # 1. Remote tag missing (absent from live tag_refs) under MAIN_CI_FAILED, NOT_VERIFIABLE CI, and PASS discovery -> MUST BLOCK for BOTH self and consumer
            missing_tag_mocks = [
                {
                    "status": "BLOCK",
                    "ci_run_id": 50013482281,
                    "reason": "MAIN_CI_FAILED: Required workflow '.github/workflows/standards-ci.yml' concluded 'failure'",
                    "tag_refs": {"refs/tags/v3.0.0": "a" * 40, "refs/tags/v3.0.0^{}": "b" * 40},
                },
                {
                    "status": "NOT_VERIFIABLE",
                    "remote_latest_status": "NOT_VERIFIABLE",
                    "tag": "v3.9.9",
                    "tag_refs": {"refs/tags/v3.9.9": "a" * 40, "refs/tags/v3.9.9^{}": "b" * 40},
                },
                {
                    "status": "PASS",
                    "remote_latest_status": "PASS",
                    "tag": "v3.9.9",
                    "tag_object_sha": "a" * 40,
                    "peeled_commit": "b" * 40,
                    "tag_refs": {"refs/tags/v3.9.9": "a" * 40, "refs/tags/v3.9.9^{}": "b" * 40},
                },
            ]
            for idx, mock_ret in enumerate(missing_tag_mocks):
                with self.subTest(missing_remote_tag_case=idx):
                    with patch("tools.standards_sync.core.discover_latest_official_tag", return_value=mock_ret):
                        for label, target in (("self", ROOT), ("consumer", cons)):
                            res = verify_project_lock(project_root=target, standards_root=ROOT, remote_url=str(ROOT))
                            self.assertEqual(res["status"], "BLOCK", f"{label} case {idx}: {res}")
                            self.assertFalse(res.get("offline_verified_lock"), f"{label} case {idx} must not claim offline_verified_lock")

            # 2. Tag object replaced (peeled unchanged) & peeled mismatched (tag object unchanged) -> MUST BLOCK for BOTH self and consumer
            tamper_cases = [
                ("tag_object_replaced", {"refs/tags/" + locked_tag: "f" * 40, "refs/tags/" + locked_tag + "^{}": locked_peeled}),
                ("peeled_mismatched", {"refs/tags/" + locked_tag: locked_obj, "refs/tags/" + locked_tag + "^{}": "e" * 40}),
            ]
            for label_t, bad_refs in tamper_cases:
                for disc_status in ("PASS", "NOT_VERIFIABLE", "BLOCK"):
                    with self.subTest(tamper=label_t, disc_status=disc_status):
                        mock_ret = {
                            "status": disc_status,
                            "remote_latest_status": disc_status,
                            "tag": "v3.9.9",
                            "tag_object_sha": "a" * 40,
                            "peeled_commit": "b" * 40,
                            "reason": "MAIN_CI_FAILED: synthetic" if disc_status == "BLOCK" else None,
                            "tag_refs": bad_refs,
                        }
                        with patch("tools.standards_sync.core.discover_latest_official_tag", return_value=mock_ret):
                            for repo_kind, target in (("self", ROOT), ("consumer", cons)):
                                res = verify_project_lock(project_root=target, standards_root=ROOT, remote_url=str(ROOT))
                                self.assertEqual(res["status"], "BLOCK", f"{repo_kind} {label_t} {disc_status}: {res}")

            # 3. Genuine remote network failure (simulate_offline=True) -> NOT_VERIFIABLE with offline_verified_lock=True, errors=[]
            net_self = verify_project_lock(project_root=ROOT, standards_root=ROOT, simulate_offline=True)
            self.assertEqual(net_self["status"], "NOT_VERIFIABLE")
            self.assertTrue(net_self.get("offline_verified_lock"))
            self.assertEqual(net_self.get("errors"), [])

            # 4. Workflow acceptance rule check: exit_code=2 accepted ONLY when status=='NOT_VERIFIABLE', offline_verified_lock=True, errors=[]
            wf_text = (ROOT / ".github" / "workflows" / "standards-ci.yml").read_text(encoding="utf-8")
            self.assertIn("data.get('status') == 'NOT_VERIFIABLE'", wf_text)
            self.assertIn("data.get('offline_verified_lock') is True", wf_text)

    def test_c3_version_file_consistency_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            shutil.copy2(ROOT / "standards.lock.json", dst / "standards.lock.json")
            lk = json.loads((dst / "standards.lock.json").read_text(encoding="utf-8"))
            lk["version"] = "2.99.0"  # Mismatches tag v2.11.0
            (dst / "standards.lock.json").write_text(json.dumps(lk), encoding="utf-8")
            res = verify_project_lock(project_root=dst, standards_root=ROOT, remote_url=str(ROOT))
            self.assertEqual(res["status"], "BLOCK")
            self.assertTrue(any("LOCK_TAG_VERSION_MISMATCH" in e or "VERSION_FILE_MISMATCH" in e for e in res["errors"]))

    def test_c4_ci_failure_blocks_promotion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            res = promote_upgrade(
                project_root=dst,
                target_tag="v3.0.0",
                target_version="3.0.0",
                target_tag_object_sha="a" * 40,
                target_peeled_commit=BASELINE_COMMIT,
                ci_status="FAIL",
                standards_root=ROOT,
            )
            self.assertEqual(res["status"], "UPGRADE_BLOCKED")
            self.assertIn("CI_NOT_PASSED", res["reason"])

    def test_c5_network_timeout_returns_not_verifiable(self) -> None:
        res = discover_latest_official_tag(
            standards_root=ROOT,
            simulate_offline=True,
        )
        self.assertEqual(res["status"], "NOT_VERIFIABLE")
        self.assertEqual(res["remote_latest_status"], "NOT_VERIFIABLE")

    def test_c6_tag_object_drift_blocks_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            shutil.copy2(ROOT / "standards.lock.json", dst / "standards.lock.json")
            lk = json.loads((dst / "standards.lock.json").read_text(encoding="utf-8"))
            lk["tag_object_sha"] = "f" * 40  # Drifted tag object SHA
            (dst / "standards.lock.json").write_text(json.dumps(lk), encoding="utf-8")
            res = verify_project_lock(project_root=dst, standards_root=ROOT, remote_url=str(ROOT))
            self.assertEqual(res["status"], "BLOCK")
            self.assertTrue(any("TAG_OBJECT_DRIFT" in e for e in res["errors"]), f"Got: {res}")

    def test_c7_untagged_commit_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            shutil.copy2(ROOT / "standards.lock.json", dst / "standards.lock.json")
            lk = json.loads((dst / "standards.lock.json").read_text(encoding="utf-8"))
            lk["tag"] = "v9.9.9"
            lk["version"] = "9.9.9"
            (dst / "standards.lock.json").write_text(json.dumps(lk), encoding="utf-8")
            res = verify_project_lock(project_root=dst, standards_root=ROOT, remote_url=str(ROOT))
            self.assertEqual(res["status"], "BLOCK")
            self.assertTrue(any("UNTAGGED_OR_MISSING_TAG" in e for e in res["errors"]), f"Got: {res}")

    def test_c8_downgrade_blocked(self) -> None:
        cmp_res = compare_versions_and_artifacts(
            from_ref="v2.11.0",
            to_ref="v2.10.0",
            standards_root=ROOT,
        )
        self.assertEqual(cmp_res["status"], "BLOCK")
        self.assertIn("DOWNGRADE_FORBIDDEN", cmp_res["reason"])

    def test_c9_unpublished_commit_not_on_main_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "std_repo"
            repo.mkdir(parents=True)
            subprocess.run(["git", "init", "-b", "main", str(repo)], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@standards.local"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Standards Test"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", "https://github.com/xiefeifeihu/AI-Engineering-Standards.git"], capture_output=True, check=True)
            (repo / "VERSION").write_text("1.0.0\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "VERSION"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "main commit"], capture_output=True, check=True)

            # Create an unmerged side branch and tag it
            subprocess.run(["git", "-C", str(repo), "checkout", "-b", "unmerged-branch"], capture_output=True, check=True)
            (repo / "VERSION").write_text("2.0.0\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "VERSION"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "side commit"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(repo), "tag", "-a", "v2.0.0", "-m", "side tag"], capture_output=True, check=True)

            disc = discover_latest_official_tag(
                standards_root=repo,
                remote_url=str(repo),
                ci_status_override="PASS",
            )
            self.assertEqual(disc["status"], "BLOCK")
            self.assertIn("NOT_ON_MAIN_BRANCH", disc["reason"])

    def test_c10_promotion_fails_closed_without_official_tag_and_verified_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            # Consumer repositories do not hold Standards' internal release-evidence files;
            # keep dst in consumer baseline scope so validate_upgrade_candidate checks
            # consumer upgrade prerequisites and fails specifically on missing validation evidence.
            rel_ev_dir = dst / "docs" / "release-evidence"
            if rel_ev_dir.exists():
                head_epoch = int(subprocess.run(
                    ["git", "-C", str(dst), "show", "-s", "--format=%ct", "HEAD"],
                    capture_output=True, text=True, encoding="utf-8", check=True,
                ).stdout.strip())
                commit_ts = datetime.fromtimestamp(head_epoch + 2, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                commit_env = os.environ.copy()
                commit_env["GIT_AUTHOR_DATE"] = commit_ts
                commit_env["GIT_COMMITTER_DATE"] = commit_ts
                shutil.rmtree(rel_ev_dir)
                subprocess.run(["git", "-C", str(dst), "add", "-A"], capture_output=True, check=True)
                subprocess.run(
                    ["git", "-C", str(dst), "commit", "-m", "consumer fixture without standards release-evidence"],
                    capture_output=True,
                    check=True,
                    env=commit_env,
                )
            prep = prepare_upgrade_candidate(
                project_root=dst,
                target_tag="v3.0.0",
                target_version="3.0.0",
                target_tag_object_sha="b" * 40,
                target_peeled_commit=head,
                standards_root=ROOT,
            )
            self.assertIn(prep["status"], ("CANDIDATE_GENERATED", "BLOCK", "NOT_VERIFIABLE"))
            if prep["status"] == "CANDIDATE_GENERATED":
                validation = validate_upgrade_candidate(
                    project_root=dst,
                    standards_root=ROOT,
                    target_tag="v3.0.0",
                )
                self.assertEqual(validation["status"], "NOT_VERIFIABLE")
                self.assertTrue(any("CONSUMER_VALIDATION_EVIDENCE_MISSING" in item for item in validation["errors"]))

            prom = promote_upgrade(
                project_root=dst,
                target_tag="v3.0.0",
                target_version="3.0.0",
                target_tag_object_sha="b" * 40,
                target_peeled_commit=head,
                approval_record={"approval_status": "OWNER_APPROVED"},
                ci_status="PASS",
                standards_root=ROOT,
            )
            self.assertEqual(prom["status"], "UPGRADE_BLOCKED")
            self.assertIn("UNTRUSTED_CI_OVERRIDE", prom.get("reason", ""))

    # =========================================================================
    # D. Approval Authenticity Tests
    # =========================================================================
    def test_d1_coding_agent_self_ai_approved_rejected(self) -> None:
        forged = {
            "schema_version": "1.0.0",
            "task_id": "TASK-FORGE-001",
            "repository": "xiefeifeihu/AI-Engineering-Standards",
            "candidate_commit": BASELINE_COMMIT,
            "content_sha256": "sha256:" + "1" * 64,
            "approval_scope": "AI_APPROVABLE",
            "reviewer_type": "CODING_AGENT",
            "review_result": "AI_APPROVED",
            "approval_status": "AI_APPROVED",
            "approved_at": "2026-11-05T10:00:00Z",
            "approval_reference": "self-approved",
        }
        ok, errs = validate_approval_record(record=forged)
        self.assertFalse(ok)
        self.assertTrue(any("SELF_APPROVAL_FORBIDDEN" in e or "APPROVAL_SCHEMA_VIOLATION" in e for e in errs))

    def test_d2_coding_agent_self_owner_approved_rejected(self) -> None:
        forged_owner = {
            "schema_version": "1.0.0",
            "task_id": "TASK-FORGE-002",
            "repository": "xiefeifeihu/AI-Engineering-Standards",
            "candidate_commit": BASELINE_COMMIT,
            "content_sha256": "sha256:" + "2" * 64,
            "decision_scope": "OWNER_MANDATORY",
            "approval_scope": "OWNER_MANDATORY",
            "reviewer_type": "OWNER",
            "review_result": "OWNER_APPROVED",
            "approval_status": "OWNER_APPROVED",
            "approved_at": "2026-11-05T10:00:00Z",
            "approval_reference": "forged-owner-approval",
            "chatgpt_review": {
                "reviewer": "ChatGPT",
                "reviewed_at": "2026-11-05T09:50:00Z",
                "review_result": "OWNER_APPROVAL_REQUIRED",
                "review_reference": "chatgpt://review/1",
                "candidate_commit": BASELINE_COMMIT,
                "content_sha256": "sha256:" + "2" * 64,
                "summary": "Review completed",
            },
            "owner_approval": {
                "approver": "claude-code",
                "approved_at": "2026-11-05T10:00:00Z",
                "approval_channel": "CHATGPT_CHAT_APPROVAL",
                "approval_reference": "forged-owner-approval",
                "approved_decision_ids": ["D1"],
                "candidate_commit": BASELINE_COMMIT,
                "content_sha256": "sha256:" + "2" * 64,
                "decision": "OWNER_APPROVED",
            },
        }
        ok, errs = validate_approval_record(record=forged_owner)
        self.assertFalse(ok)
        self.assertTrue(any("SELF_OWNER_APPROVAL_FORBIDDEN" in e for e in errs), f"Got: {errs}")

    def test_d3_chatgpt_review_bound_to_commit_and_sha256(self) -> None:
        doc_text = "---\ndocument_id: DOC-1\n---\n# Body content\n"
        body_hash = compute_markdown_body_sha256(doc_text)
        rec = {
            "schema_version": "1.0.0",
            "task_id": "TASK-AI-001",
            "repository": "xiefeifeihu/AI-Engineering-Standards",
            "candidate_commit": BASELINE_COMMIT,
            "content_sha256": body_hash,
            "decision_scope": "AI_APPROVABLE",
            "approval_scope": "AI_APPROVABLE",
            "reviewer_type": "CHATGPT_INDEPENDENT_REVIEW",
            "review_result": "AI_APPROVED",
            "approval_status": "AI_APPROVED",
            "approved_at": "2026-11-05T10:00:00Z",
            "approval_reference": "chatgpt://review/session-123",
            "chatgpt_review": {
                "reviewer": "ChatGPT",
                "reviewed_at": "2026-11-05T10:00:00Z",
                "review_result": "AI_APPROVED",
                "review_reference": "chatgpt://review/session-123",
                "candidate_commit": BASELINE_COMMIT,
                "content_sha256": body_hash,
                "summary": "Independent review passed",
            },
            "owner_approval": None,
        }
        ok, errs = validate_approval_record(
            record=rec,
            target_content=doc_text,
            expected_commit=BASELINE_COMMIT,
            repo_root=ROOT,
        )
        self.assertFalse(ok)
        self.assertTrue(any("UNVERIFIABLE_APPROVAL_PROVENANCE" in e for e in errs), f"Got: {errs}")

    def test_d4_owner_chat_approval_bound_to_decisions_and_sha256(self) -> None:
        doc_text = "---\ndocument_id: DOC-2\n---\n# Architecture Change\n"
        body_hash = compute_markdown_body_sha256(doc_text)
        rec = {
            "schema_version": "1.0.0",
            "task_id": "TASK-OWNER-001",
            "repository": "xiefeifeihu/AI-Engineering-Standards",
            "candidate_commit": BASELINE_COMMIT,
            "content_sha256": body_hash,
            "decision_scope": "OWNER_MANDATORY",
            "approval_scope": "OWNER_MANDATORY",
            "reviewer_type": "OWNER",
            "review_result": "OWNER_APPROVED",
            "approval_status": "OWNER_APPROVED",
            "approved_at": "2026-11-05T10:30:00Z",
            "approval_reference": "chatgpt://owner/decision-D1-D5",
            "chatgpt_review": {
                "reviewer": "ChatGPT",
                "reviewed_at": "2026-11-05T10:20:00Z",
                "review_result": "OWNER_APPROVAL_REQUIRED",
                "review_reference": "chatgpt://review/99",
                "candidate_commit": BASELINE_COMMIT,
                "content_sha256": body_hash,
                "summary": "Independent review requires Owner decision",
            },
            "owner_approval": {
                "approver": "xiefeifeihu",
                "approved_at": "2026-11-05T10:30:00Z",
                "approval_channel": "CHATGPT_CHAT_APPROVAL",
                "approval_reference": "chatgpt://owner/decision-D1-D5",
                "approved_decision_ids": ["D1", "D2", "D3", "D4", "D5"],
                "candidate_commit": BASELINE_COMMIT,
                "content_sha256": body_hash,
                "decision": "OWNER_APPROVED",
            },
        }
        ok, errs = validate_approval_record(
            record=rec,
            target_content=doc_text,
            expected_commit=BASELINE_COMMIT,
            repo_root=ROOT,
        )
        self.assertFalse(ok)
        self.assertTrue(any("UNVERIFIABLE_APPROVAL_PROVENANCE" in e for e in errs), f"Got: {errs}")

    def test_d6_frontmatter_metadata_change_invalidates_canonical_digest(self) -> None:
        original = "---\ndocument_id: DOC-HASH-001\nstatus: IN_REVIEW\n---\n# Body\n"
        changed = "---\ndocument_id: DOC-HASH-001\nstatus: ACTIVE\n---\n# Body\n"
        self.assertNotEqual(
            compute_markdown_body_sha256(original),
            compute_markdown_body_sha256(changed),
            "Decision-relevant Frontmatter changes must invalidate the canonical digest",
        )

    def test_d5_content_or_commit_change_invalidates_prior_approval(self) -> None:
        doc_text = "---\ndocument_id: DOC-3\n---\n# Original Content\n"
        body_hash = compute_markdown_body_sha256(doc_text)
        rec = {
            "schema_version": "1.0.0",
            "task_id": "TASK-STALE-001",
            "repository": "xiefeifeihu/AI-Engineering-Standards",
            "candidate_commit": BASELINE_COMMIT,
            "content_sha256": body_hash,
            "decision_scope": "AI_APPROVABLE",
            "approval_scope": "AI_APPROVABLE",
            "reviewer_type": "CHATGPT_INDEPENDENT_REVIEW",
            "review_result": "AI_APPROVED",
            "approval_status": "AI_APPROVED",
            "approved_at": "2026-11-05T10:00:00Z",
            "approval_reference": "chatgpt://review/stale-test",
            "chatgpt_review": {
                "reviewer": "ChatGPT",
                "reviewed_at": "2026-11-05T10:00:00Z",
                "review_result": "AI_APPROVED",
                "review_reference": "chatgpt://review/stale-test",
                "candidate_commit": BASELINE_COMMIT,
                "content_sha256": body_hash,
                "summary": "Independent review passed",
            },
            "owner_approval": None,
        }
        # Modify document content after approval
        modified_doc = "---\ndocument_id: DOC-3\n---\n# Tampered Content After Approval\n"
        ok_mod, errs_mod = validate_approval_record(record=rec, target_content=modified_doc)
        self.assertFalse(ok_mod)
        self.assertTrue(any("APPROVAL_INVALIDATED_BY_CONTENT_CHANGE" in e for e in errs_mod))

        # Modify commit SHA after approval
        ok_commit, errs_commit = validate_approval_record(
            record=rec,
            target_content=doc_text,
            expected_commit="ba25353ec0f2ba28f187a356ebaeda0cb13e2edd",
        )
        self.assertFalse(ok_commit)
        self.assertTrue(any("APPROVAL_INVALIDATED_BY_COMMIT_CHANGE" in e for e in errs_commit))

    # =========================================================================
    # E. Cross-Platform Tests
    # =========================================================================
    def test_e1_no_hardcoded_local_paths_in_tools(self) -> None:
        tools_dir = ROOT / "tools"
        forbidden_patterns = ["D:/Projects", "D:\\Projects", "C:/Users", "C:\\Users"]
        for py_file in sorted(tools_dir.rglob("*.py")):
            content = py_file.read_text(encoding="utf-8")
            for pat in forbidden_patterns:
                self.assertNotIn(
                    pat.lower(),
                    content.lower(),
                    f"Hardcoded machine-specific path '{pat}' found in {py_file.relative_to(ROOT)}",
                )



    # =========================================================================
    # F. Explicit Tests A through R (Prompt Section 11 Requirements)
    # =========================================================================
    def test_f_a_cannot_promote_without_ci_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            app = {"schema_version": "1.0.0", "task_id": "T", "repository": "xiefeifeihu/AI-Engineering-Standards", "candidate_commit": head, "content_sha256": "sha256:" + "0"*64, "approval_scope": "AI_APPROVABLE", "reviewer_type": "CHATGPT", "review_result": "AI_APPROVED", "approval_status": "AI_APPROVED", "approved_at": "2026-11-05T00:00:00Z", "approval_reference": "ref"}
            res = promote_upgrade(project_root=dst, target_tag="v3.0.0", target_version="3.0.0", target_tag_object_sha="a"*40, target_peeled_commit=head, approval_record=app, ci_status="NOT_VERIFIABLE", standards_root=ROOT)
            self.assertEqual(res["status"], "UPGRADE_BLOCKED")
            self.assertIn("CI_NOT_PASSED", res.get("reason", ""))

    def test_f_b_faking_ci_status_pass_cannot_promote(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            # Mismatched candidate_commit in approval
            bad_app = {"schema_version": "1.0.0", "task_id": "T", "repository": "xiefeifeihu/AI-Engineering-Standards", "candidate_commit": "1"*40, "content_sha256": "sha256:" + "0"*64, "approval_scope": "AI_APPROVABLE", "reviewer_type": "CHATGPT", "review_result": "AI_APPROVED", "approval_status": "AI_APPROVED", "approved_at": "2026-11-05T00:00:00Z", "approval_reference": "ref"}
            res = promote_upgrade(project_root=dst, target_tag="v3.0.0", target_version="3.0.0", target_tag_object_sha="a"*40, target_peeled_commit=head, approval_record=bad_app, ci_status="PASS", standards_root=ROOT)
            self.assertEqual(res["status"], "UPGRADE_BLOCKED")
            self.assertIn("UNTRUSTED_CI_OVERRIDE", res.get("reason", ""))

    def test_f_c_arbitrary_github_fork_cannot_be_official_standards_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_f = dst / "standards.lock.json"
            lk = json.loads(lock_f.read_text(encoding="utf-8"))
            lk["repository"] = "arbitrary-fork/AI-Engineering-Standards"
            lock_f.write_text(json.dumps(lk), encoding="utf-8")
            res = verify_project_lock(project_root=dst, standards_root=ROOT)
            self.assertEqual(res["status"], "BLOCK")
            self.assertTrue(any("UNOFFICIAL_STANDARDS_REPO_FORBIDDEN" in e for e in res["errors"]))

    def test_f_d_chatgpt_fake_string_cannot_pass_approval_authenticity_check(self) -> None:
        rec = {
            "schema_version": "1.0.0",
            "task_id": "T",
            "repository": "xiefeifeihu/AI-Engineering-Standards",
            "candidate_commit": BASELINE_COMMIT,
            "content_sha256": "sha256:" + "0"*64,
            "approval_scope": "AI_APPROVABLE",
            "reviewer_type": "CHATGPT",
            "review_result": "AI_APPROVED",
            "approval_status": "AI_APPROVED",
            "approved_at": "2026-11-05T00:00:00Z",
            "approval_reference": "chatgpt://fake-unverified-uri",
        }
        ok, errs = validate_approval_record(rec, verify_provenance=True)
        self.assertFalse(ok)
        self.assertTrue(any("UNVERIFIABLE_APPROVAL_PROVENANCE" in e for e in errs))

    def test_f_e_owner_fake_name_cannot_pass_approval_authenticity_check(self) -> None:
        rec = {
            "schema_version": "1.0.0",
            "task_id": "T",
            "repository": "xiefeifeihu/AI-Engineering-Standards",
            "candidate_commit": BASELINE_COMMIT,
            "content_sha256": "sha256:" + "0"*64,
            "approval_scope": "OWNER_MANDATORY",
            "reviewer_type": "OWNER",
            "review_result": "OWNER_APPROVED",
            "approval_status": "OWNER_APPROVED",
            "approved_at": "2026-11-05T00:00:00Z",
            "approval_reference": "chatgpt://owner/fake-name",
            "owner_approval": {
                "approver": "xiefeifeihu",
                "approved_at": "2026-11-05T00:00:00Z",
                "approval_channel": "CHATGPT_CHAT_APPROVAL",
                "approval_reference": "chatgpt://fake",
                "candidate_commit": BASELINE_COMMIT,
                "content_sha256": "sha256:" + "0"*64,
                "decision": "OWNER_APPROVED",
            }
        }
        ok, errs = validate_approval_record(rec, verify_provenance=True)
        self.assertFalse(ok)
        self.assertTrue(any("UNVERIFIABLE_APPROVAL_PROVENANCE" in e for e in errs))

    def test_f_f_modifying_frontmatter_invalidates_prior_approval(self) -> None:
        doc_v1 = "---\ndocument_id: DOC-T\nproject_id: p\n---\n# Content\n"
        from tools.validate_approval_contract import compute_canonical_document_sha256
        sha_v1 = compute_canonical_document_sha256(doc_v1)
        doc_v2 = "---\ndocument_id: DOC-T\nproject_id: p-modified\n---\n# Content\n"
        sha_v2 = compute_canonical_document_sha256(doc_v2)
        self.assertNotEqual(sha_v1, sha_v2)
        rec = {
            "schema_version": "1.0.0",
            "task_id": "T",
            "repository": "xiefeifeihu/AI-Engineering-Standards",
            "candidate_commit": BASELINE_COMMIT,
            "content_sha256": sha_v1,
            "approval_scope": "AI_APPROVABLE",
            "reviewer_type": "CHATGPT",
            "review_result": "AI_APPROVED",
            "approval_status": "AI_APPROVED",
            "approved_at": "2026-11-05T00:00:00Z",
            "approval_reference": "ref",
        }
        ok, errs = validate_approval_record(rec, target_content=doc_v2)
        self.assertFalse(ok)
        self.assertTrue(any("APPROVAL_INVALIDATED_BY_CONTENT_CHANGE" in e for e in errs))

    def test_f_g_target_tag_and_commit_mismatch_must_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            app = {"schema_version": "1.0.0", "task_id": "T", "repository": "xiefeifeihu/AI-Engineering-Standards", "candidate_commit": "0"*40, "content_sha256": "sha256:" + "0"*64, "approval_scope": "AI_APPROVABLE", "reviewer_type": "CHATGPT", "review_result": "AI_APPROVED", "approval_status": "AI_APPROVED", "approved_at": "2026-11-05T00:00:00Z", "approval_reference": "ref"}
            res = promote_upgrade(project_root=dst, target_tag="v3.0.0", target_version="3.0.0", target_tag_object_sha="a"*40, target_peeled_commit=head, approval_record=app, ci_status="PASS", standards_root=ROOT)
            self.assertEqual(res["status"], "UPGRADE_BLOCKED")
            self.assertIn("UNTRUSTED_CI_OVERRIDE", res.get("reason", ""))

    def test_f_h_target_tag_not_in_official_main_ancestry_must_block(self) -> None:
        res = discover_latest_official_tag(repository="fake-user/repo")
        self.assertEqual(res["status"], "BLOCK")
        self.assertIn("UNOFFICIAL_REPOSITORY_FORBIDDEN", res.get("reason", ""))

    def test_f_i_ci_missing_or_failure_cannot_pass(self) -> None:
        st, _, _ = check_remote_main_ci("xiefeifeihu/AI-Engineering-Standards", BASELINE_COMMIT, ci_status_override="FAIL")
        self.assertEqual(st, "FAIL")
        st2, _, _ = check_remote_main_ci("xiefeifeihu/AI-Engineering-Standards", BASELINE_COMMIT, ci_status_override="NOT_VERIFIABLE")
        self.assertEqual(st2, "NOT_VERIFIABLE")

    def test_f_j_prepare_upgrade_failure_must_return_nonzero_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            from tools.standards_sync.cli import main as cli_main
            # Non-existent project root causes failure
            rc = cli_main(["--standards-root", str(ROOT), "prepare-upgrade", "--project-root", str(dst / "non_existent"), "--target-tag", "v3.0.0", "--target-version", "3.0.0", "--target-tag-object-sha", "a"*40, "--target-peeled-commit", "b"*40])
            self.assertNotEqual(rc, 0)

    def test_f_k_discover_network_unavailable_must_return_not_verifiable(self) -> None:
        res = discover_latest_official_tag(simulate_offline=True)
        self.assertEqual(res["status"], "NOT_VERIFIABLE")

    def test_f_l_missing_manifest_or_lock_must_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            res = verify_project_lock(project_root=dst, standards_root=ROOT)
            self.assertEqual(res["status"], "BLOCK")

    def test_f_m_missing_handoff_test_log_cannot_pass(self) -> None:
        from tools.generate_handoff import build_handoff_payload
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            fake_pass = {"verification_status": "PASS", "command": "cmd", "exit_code": 0, "passed_count": 1, "failed_count": 0, "evidence_ref": "non_existent.log"}
            ok, errs, _, _ = build_handoff_payload(project_root=dst, task_id="T", test_results_override=fake_pass, standards_root=ROOT)
            self.assertFalse(ok)
            self.assertTrue(any("HANDOFF_TEST_PASS_MISSING_EVIDENCE_FILE" in e for e in errs))

    def test_f_n_missing_baseline_source_evidence_cannot_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            fake_fact = {"repository": "r", "source_path": "p", "source_commit": BASELINE_COMMIT, "evidence_ref": "non_existent_file.txt", "observed_at": "2026-11-05T00:00:00Z", "verification_status": "PASS"}
            ok, errs, _, _ = build_engineering_baseline(project_root=dst, standards_root=ROOT, test_fact_override=fake_fact)
            self.assertFalse(ok)
            self.assertTrue(any("BASELINE_MISSING_EVIDENCE_FILE" in e for e in errs))

    def test_f_o_current_doc_active_but_approval_in_review_must_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            p = dst / "docs" / "PRODUCT-BASELINE.md"
            from tools.validate_approval_contract import compute_canonical_document_sha256
            txt = p.read_text(encoding="utf-8").replace('status: "IN_REVIEW"', 'status: "ACTIVE"')
            c_sha = compute_canonical_document_sha256(txt)
            txt = re.sub(r'content_sha256:\s*"[^"]+"', f'content_sha256: "{c_sha}"', txt)
            p.write_text(txt, encoding="utf-8")
            ok, errs = run_collection_validation(project_root=dst, standards_root=ROOT)
            self.assertFalse(ok)
            self.assertTrue(any("ACTIVE_DOC_WITH_IN_REVIEW_APPROVAL" in e or "FRONTMATTER_SCHEMA_VIOLATION" in e for e in errs))

    def test_f_p_temporary_handoff_must_correctly_mark_temporary(self) -> None:
        from tools.generate_handoff import build_handoff_payload
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            ok, errs, payload, md = build_handoff_payload(project_root=dst, task_id="TASK-TEMP-001", handoff_type="TEMPORARY", standards_root=ROOT)
            self.assertTrue(ok)
            self.assertEqual(payload["handoff_type"], "TEMPORARY")
            self.assertIn("HANDOFF_TYPE=TEMPORARY", md)

    def test_f_q_historical_task_snapshot_must_not_be_overwritten(self) -> None:
        from tools.generate_handoff import write_handoff_files
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            ok1, _, written1 = write_handoff_files(project_root=dst, task_id="TASK-SNAP-001", standards_root=ROOT)
            self.assertTrue(ok1)
            # Second call without overwrite must fail
            ok2, errs2, _ = write_handoff_files(project_root=dst, task_id="TASK-SNAP-001", standards_root=ROOT)
            self.assertFalse(ok2)
            self.assertTrue(any("HISTORICAL_HANDOFF_OVERWRITE_FORBIDDEN" in e for e in errs2))

            # Verify semantic negative checks on handoff
            handoff_fixture = """
TASK_ID=Std-013-V3-0-0-REISSUE-VERIFY-ONLY-INTEGRITY
COMMIT_HASH=4538b8ba29cb9413782c4197e73bddab64849d82

## 1. 当前 Git 状态与分支身份 (`git_state`)
- **本地 HEAD (`local_head`)**：`4538b8ba29cb9413782c4197e73bddab64849d82`

## 3. 实际测试结果汇总 (`test_results`)
- **通过 / 失败用例数**：`216 / 0`

## 4. 远端 CI 关联 (`ci_run`)
- **Run ID (`run_id`)**：`42783497089`
- **Push Run ID**：`42783497089`
- **PR Run ID**：`42783504258`
- **关联 Commit (`commit`)**：`4538b8ba29cb9413782c4197e73bddab64849d82`
- **核验状态 (`verification_status`)**：`PASS`

### 4.1 六项 CI / 快照核心概念区分 (`STD-034` / `STD-035`)
- **3. 最近一次已验证 CI Commit**：`4538b8ba29cb9413782c4197e73bddab64849d82`（Run 42783497089 Push / Run 42783504258 PR #9 双平台全绿，216 tests PASS）
- **4. 当前候选 Commit**：`60a03bc1ca03e03ad1e88f3036ec06bcbe748837`

### 4.2 v3.0.0 一次性重发发布与 Tag 状态追踪
- **PR 状态 (`pr_status`)**：`DRAFT`
- **旧 Tag 删除状态 (`old_tag_deleted`)**：`true`
- **发布流程状态 (`release_flow_status`)**：`IN_PROGRESS`
"""
            # Negative 1: Old CI Run ID fails
            self.assertTrue(bool(verify_handoff_semantic_facts(handoff_fixture, {"ci_run_id": "42772211734"})))
            # Negative 2: Wrong CI Commit fails
            self.assertTrue(bool(verify_handoff_semantic_facts(handoff_fixture, {"ci_commit": "1111111111111111111111111111111111111111"})))
            # Negative 3: PASS changed to NOT_VERIFIABLE fails
            self.assertTrue(bool(verify_handoff_semantic_facts(handoff_fixture, {"ci_status": "NOT_VERIFIABLE"})))
            # Negative 4: 216 tests changed to 215 tests fails
            self.assertTrue(bool(verify_handoff_semantic_facts(handoff_fixture, {"test_count": 215})))
            # Negative 5: Old candidate commit fails
            self.assertTrue(bool(verify_handoff_semantic_facts(handoff_fixture, {"candidate_commit": "c52f97a52c9080bc76e05684f996fd89653e1fa8"})))
            # Negative 6: Old tag status changed to not deleted fails
            self.assertTrue(bool(verify_handoff_semantic_facts(handoff_fixture, {"old_tag_deleted": False})))

    def test_f_r_doc_source_path_not_existing_in_source_commit_must_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            head = _copy_minimal_valid_project(dst)
            from tools.validate_approval_contract import compute_canonical_document_sha256
            # Create a doc whose path and history_reference do not exist at source_commit
            bad_doc = dst / "docs" / "NON-EXISTENT-NEW-DOC.md"
            sample_txt = (dst / "docs" / "PRODUCT-BASELINE.md").read_text(encoding="utf-8")
            bad_txt = sample_txt.replace("DOC-STANDARDS-PRODUCT-BASELINE", "DOC-STANDARDS-NON-EXISTENT")
            bad_txt = bad_txt.replace('history_reference: "CHANGELOG.md"', 'history_reference: "docs/does_not_exist.md"')
            c_sha = compute_canonical_document_sha256(bad_txt)
            bad_txt = re.sub(r'content_sha256:\s*"[^"]+"', f'content_sha256: "{c_sha}"', bad_txt)
            bad_doc.write_text(bad_txt, encoding="utf-8")
            ok, errs = run_collection_validation(project_root=dst, standards_root=ROOT, verify_source_paths=True)
            self.assertFalse(ok)
            self.assertTrue(any("SOURCE_PATH_MISSING_AT_COMMIT" in e for e in errs), f"Got: {errs}")

    # =========================================================================
    # G. Transactional Safety & Fault Injection Tests (P0 Remediation)
    # =========================================================================
    def test_g1_transactional_two_file_update_recovers_when_second_replace_fails(self) -> None:
        """P0 Fault Injection: When the second os.replace fails, the first file is restored,
        temporary/backup files are cleaned up, and both files remain completely consistent.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            manifest_path = dst / "engineering-manifest.yaml"
            self.assertTrue(lock_path.exists())
            self.assertTrue(manifest_path.exists())

            orig_lock = lock_path.read_text(encoding="utf-8")
            orig_manifest = manifest_path.read_text(encoding="utf-8")

            # Target new lock and manifest updates
            new_lock_obj = json.loads(orig_lock)
            new_lock_obj["version"] = "3.0.0"
            new_lock_obj["tag"] = "v3.0.0"
            new_manifest_std = {"version": "3.0.0", "tag": "v3.0.0"}

            # Fault injection: Succeed on call 1 (lock), fail on call 2 (manifest)
            call_count = 0
            def fault_replace(src: Path, target: Path) -> None:
                nonlocal call_count
                call_count += 1
                if call_count == 2:
                    raise OSError("Injected disk I/O failure on second os.replace")
                os.replace(src, target)

            ok, err = execute_transactional_two_file_update(
                project_root=dst,
                new_lock=new_lock_obj,
                new_manifest_standards=new_manifest_std,
                replace_fn=fault_replace,
            )

            self.assertFalse(ok)
            self.assertIn("TRANSACTION_FAILED", str(err))
            self.assertIn("State successfully rolled back", str(err))

            # Verify files are identical to their pre-transaction states
            self.assertEqual(lock_path.read_text(encoding="utf-8"), orig_lock)
            self.assertEqual(manifest_path.read_text(encoding="utf-8"), orig_manifest)

            # Verify no temporary or backup files left behind
            self.assertFalse((dst / "standards.lock.json.tmp").exists())
            self.assertFalse((dst / "standards.lock.json.bak").exists())
            self.assertFalse((dst / "engineering-manifest.yaml.tmp").exists())
            self.assertFalse((dst / "engineering-manifest.yaml.bak").exists())

    def test_g2_transactional_rollback_recovers_when_second_replace_fails(self) -> None:
        """P0 Fault Injection: When rollback_lock encounters failure on the second replace,
        it aborts cleanly, rolls back changes, and preserves original lock and manifest.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            manifest_path = dst / "engineering-manifest.yaml"

            # Populate a valid previous lock entry so rollback is possible
            lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
            lock_data["previous_locks"] = [
                {
                    "repository": "xiefeifeihu/AI-Engineering-Standards",
                    "version": "2.10.0",
                    "tag": "v2.10.0",
                    "tag_object_sha": "370ba069d22f544fec66bd1d4c21c1c69261b547",
                    "peeled_commit": "ba25353ec0f2ba28f187a356ebaeda0cb13e2edd",
                    "locked_at": "2026-04-12T00:00:00Z",
                    "lock_reason": "Prior official release v2.10.0",
                    "approval_evidence_ref": "CHANGELOG.md",
                    "ci_verification_status": "PASS",
                }
            ]
            lock_path.write_text(json.dumps(lock_data, indent=2), encoding="utf-8")
            subprocess.run(["git", "-C", str(dst), "add", "standards.lock.json"], capture_output=True, check=True)
            subprocess.run(["git", "-C", str(dst), "commit", "-m", "setup rollback lock"], capture_output=True, check=True)
            cons_sha = subprocess.run(["git", "-C", str(dst), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()

            from tools.validate_approval_contract import compute_content_bindings
            cb_st, computed_cb, cb_errs = compute_content_bindings(dst, git_commit=cons_sha, prefer_git=True)
            self.assertEqual(cb_st, "PASS", cb_errs)
            cb_block = {
                "consumer": {"repository": "xiefeifeihu/AI-Engineering-Standards", "candidate_commit": cons_sha},
                "standards": {
                    "repository": "xiefeifeihu/AI-Engineering-Standards",
                    "target_tag": "v2.10.0",
                    "tag_object_sha": "370ba069d22f544fec66bd1d4c21c1c69261b547",
                    "peeled_commit": "ba25353ec0f2ba28f187a356ebaeda0cb13e2edd",
                },
            }
            auth_file = dst / "docs" / "rollback-auth.json"
            auth_file.parent.mkdir(parents=True, exist_ok=True)
            auth_file.write_text(json.dumps({
                "schema_version": "1.0.0",
                "task_id": "ROLLBACK-G2",
                "repository": "xiefeifeihu/AI-Engineering-Standards",
                "candidate_commit": cons_sha,
                "content_sha256": "sha256:" + "a" * 64,
                "decision_scope": "LOCK_ROLLBACK",
                "approval_scope": "LOCK_ROLLBACK",
                "reviewer_type": "OWNER",
                "actor_role": "REPOSITORY_OWNER",
                "review_result": "OWNER_APPROVED",
                "approval_status": "OWNER_APPROVED",
                "approved_at": "2026-11-17T00:00:00Z",
                "approval_reference": "https://github.com/xiefeifeihu/AI-Engineering-Standards/pull/99",
                "commit_bindings": cb_block,
                "content_bindings": computed_cb,
                "chatgpt_review": {
                    "reviewer": "ChatGPT",
                    "reviewed_at": "2026-11-17T00:00:00Z",
                    "candidate_commit": cons_sha,
                    "content_sha256": "sha256:" + "a" * 64,
                    "review_result": "READY_FOR_OWNER_MERGE",
                    "review_reference": "REF-001",
                    "summary": "Reviewed rollback",
                },
                "owner_approval": {
                    "approver": "xiefeifeihu",
                    "approval_channel": "GITHUB_PR_MERGE",
                    "approved_at": "2026-11-17T00:00:00Z",
                    "candidate_commit": cons_sha,
                    "content_sha256": "sha256:" + "a" * 64,
                    "approved_decision_ids": ["D-RB-001"],
                    "approval_reference": "REF-002",
                    "decision": "OWNER_APPROVED",
                },
                "approval_event": {
                    "event_id": "99",
                    "event_type": "GITHUB_PR_MERGE_EVENT",
                    "provenance_type": "GITHUB_PR_MERGE",
                    "actor_identity": {
                        "identity_id": "xiefeifeihu",
                        "identity_type": "GITHUB_USER",
                        "service_provenance_ref": "https://api.github.com/repos/xiefeifeihu/AI-Engineering-Standards/pulls/99",
                    },
                    "candidate_commit": cons_sha,
                    "content_sha256": "sha256:" + "a" * 64,
                    "approval_scope": "LOCK_ROLLBACK",
                    "event_timestamp": "2026-11-17T00:00:00Z",
                    "commit_bindings": cb_block,
                    "content_bindings": computed_cb,
                },
            }, indent=2), encoding="utf-8")

            sim_pr = {
                "merged": True,
                "merged_by": {"login": "xiefeifeihu"},
                "base": {"ref": "main"},
                "head": {"sha": cons_sha},
                "merged_at": "2026-11-17T00:00:00Z",
            }

            pre_lock = lock_path.read_text(encoding="utf-8")
            pre_manifest = manifest_path.read_text(encoding="utf-8")

            call_count = 0
            def fault_replace(src: Path, target: Path) -> None:
                nonlocal call_count
                call_count += 1
                if call_count == 2:
                    raise PermissionError("Injected permission denied on manifest replacement")
                os.replace(src, target)

            res = rollback_lock(
                project_root=dst,
                rollback_authorization_ref="docs/rollback-auth.json",
                replace_fn=fault_replace,
                standards_root=ROOT,
                simulate_provenance_data=sim_pr,
            )
            self.assertEqual(res["status"], "FAIL")
            self.assertIn("TRANSACTION_FAILED", res.get("reason", ""))

            # Both files must remain in exact pre-rollback state
            self.assertEqual(lock_path.read_text(encoding="utf-8"), pre_lock)
            self.assertEqual(manifest_path.read_text(encoding="utf-8"), pre_manifest)
            self.assertFalse((dst / "standards.lock.json.tmp").exists())
            self.assertFalse((dst / "standards.lock.json.bak").exists())

    def test_g3_transactional_two_file_update_post_replace_inconsistency_fails(self) -> None:
        """P0 Transactional Safety: If post-replace verification detects inconsistency
        between lock and manifest, the transaction aborts and rolls back to pre-transaction state.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            manifest_path = dst / "engineering-manifest.yaml"
            orig_lock = lock_path.read_text(encoding="utf-8")
            orig_manifest = manifest_path.read_text(encoding="utf-8")

            new_lock_obj = json.loads(orig_lock)
            new_lock_obj["version"] = "3.0.0"
            new_lock_obj["tag"] = "v3.0.0"
            # Intentionally mismatched manifest standards version
            new_manifest_std = {"version": "2.99.0", "tag": "v2.99.0"}

            ok, err = execute_transactional_two_file_update(
                project_root=dst,
                new_lock=new_lock_obj,
                new_manifest_standards=new_manifest_std,
            )
            self.assertFalse(ok)
            self.assertIn("POST_REPLACE_INCONSISTENCY", str(err))

            # Restored to pre-transaction state
            self.assertEqual(lock_path.read_text(encoding="utf-8"), orig_lock)
            self.assertEqual(manifest_path.read_text(encoding="utf-8"), orig_manifest)

    def test_g4_transactional_two_file_update_fails_when_manifest_missing(self) -> None:
        """P0-A Transaction Safety: When engineering-manifest.yaml is missing,
        execute_transactional_two_file_update fails fast with MISSING_MANIFEST and
        never modifies standards.lock.json or leaves temporary files.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            manifest_path = dst / "engineering-manifest.yaml"
            manifest_path.unlink()  # Remove manifest completely

            orig_lock = lock_path.read_text(encoding="utf-8")
            new_lock_obj = json.loads(orig_lock)
            new_lock_obj["version"] = "3.0.0"

            ok, err = execute_transactional_two_file_update(
                project_root=dst,
                new_lock=new_lock_obj,
                new_manifest_standards={"version": "3.0.0"},
            )
            self.assertFalse(ok)
            self.assertIn("MISSING_MANIFEST", str(err))

            # Lock file must remain untouched
            self.assertEqual(lock_path.read_text(encoding="utf-8"), orig_lock)
            self.assertFalse((dst / "standards.lock.json.tmp").exists())
            self.assertFalse((dst / "standards.lock.json.bak").exists())
            self.assertFalse((dst / ".standards_sync_tx.json").exists())

    def test_g5_transactional_two_file_update_fails_when_manifest_standards_invalid(self) -> None:
        """P0-A Transaction Safety: When engineering-manifest.yaml lacks a valid standards
        mapping, execute_transactional_two_file_update blocks with INVALID_MANIFEST_STANDARDS
        without modifying lock or creating orphaned files.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            manifest_path = dst / "engineering-manifest.yaml"

            # Corrupt standards block in manifest
            manifest_data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
            del manifest_data["standards"]
            manifest_path.write_text(yaml.safe_dump(manifest_data), encoding="utf-8")

            orig_lock = lock_path.read_text(encoding="utf-8")
            orig_manifest = manifest_path.read_text(encoding="utf-8")
            new_lock_obj = json.loads(orig_lock)
            new_lock_obj["version"] = "3.0.0"

            ok, err = execute_transactional_two_file_update(
                project_root=dst,
                new_lock=new_lock_obj,
                new_manifest_standards={"version": "3.0.0"},
            )
            self.assertFalse(ok)
            self.assertIn("INVALID_MANIFEST_STANDARDS", str(err))

            # Files must remain unchanged
            self.assertEqual(lock_path.read_text(encoding="utf-8"), orig_lock)
            self.assertEqual(manifest_path.read_text(encoding="utf-8"), orig_manifest)
            self.assertFalse((dst / "standards.lock.json.tmp").exists())
            self.assertFalse((dst / "standards.lock.json.bak").exists())

    def test_g6_transactional_recovery_failure_preserves_backup_files(self) -> None:
        """P0-B Fault Injection: When recovery fails during rollback (e.g. disk failure during restore),
        the .bak files are strictly preserved and NOT deleted, guaranteeing human recovery data is retained.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            manifest_path = dst / "engineering-manifest.yaml"
            lock_bak = dst / "standards.lock.json.bak"

            orig_lock = lock_path.read_text(encoding="utf-8")
            new_lock_obj = json.loads(orig_lock)
            new_lock_obj["version"] = "3.0.0"

            # Injected fault: fails on replace AND shutil.copy2 fails during recovery
            import os
            def fault_replace(src: Path, target: Path) -> None:
                if "manifest" in str(target):
                    raise OSError("Injected disk failure on manifest replace")
                os.replace(src, target)

            import shutil
            orig_copy2 = shutil.copy2
            def fault_copy2(src, target, *args, **kwargs):
                if str(src).endswith(".bak"):
                    raise PermissionError("Injected permission error preventing backup restoration")
                return orig_copy2(src, target, *args, **kwargs)

            from unittest.mock import patch
            with patch("tools.standards_sync.core.shutil.copy2", side_effect=fault_copy2):
                ok, err = execute_transactional_two_file_update(
                    project_root=dst,
                    new_lock=new_lock_obj,
                    new_manifest_standards={"version": "3.0.0", "tag": "v3.0.0"},
                    replace_fn=fault_replace,
                )

            self.assertFalse(ok)
            self.assertIn("RECOVERY_FAILED", str(err))

            # Backup file MUST BE PRESERVED on disk!
            self.assertTrue(lock_bak.exists(), "Backup file must NOT be deleted when recovery failed!")
            self.assertEqual(lock_bak.read_text(encoding="utf-8"), orig_lock)

    def test_g7_interrupted_transaction_detection_and_recovery(self) -> None:
        """P0-B Fault Injection: When an external process kill or crash interrupts an update mid-flight,
        detect_interrupted_transaction flags the pending state, and recover_interrupted_transaction
        restores the original snapshot and removes residual backups and journals.
        """
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            manifest_path = dst / "engineering-manifest.yaml"
            lock_bak = dst / "standards.lock.json.bak"
            manifest_bak = dst / "engineering-manifest.yaml.bak"
            journal_path = dst / ".standards_sync_tx.json"

            orig_lock_bytes = lock_path.read_bytes()
            orig_manifest_bytes = manifest_path.read_bytes()
            orig_lock = orig_lock_bytes.decode("utf-8")
            orig_manifest = orig_manifest_bytes.decode("utf-8")

            # Simulate interrupted state: backups written, lock replaced, manifest not replaced
            lock_bak.write_bytes(orig_lock_bytes)
            manifest_bak.write_bytes(orig_manifest_bytes)
            lock_path.write_text("{\"version\": \"partially-written\"}\n", encoding="utf-8")

            lock_sha = hashlib.sha256(orig_lock_bytes).hexdigest()
            manifest_sha = hashlib.sha256(orig_manifest_bytes).hexdigest()
            journal_data = {
                "tx_id": "tx-123",
                "phase": "LOCK_REPLACED",
                "operation_type": "UPDATE",
                "status": "IN_PROGRESS",
                "has_orig_lock": True,
                "has_orig_manifest": True,
                "orig_lock_sha256": lock_sha,
                "orig_manifest_sha256": manifest_sha,
                "backup_lock_sha256": lock_sha,
                "backup_manifest_sha256": manifest_sha,
                "targets": {
                    "lock_path": "standards.lock.json",
                    "manifest_path": "engineering-manifest.yaml",
                    "lock_tmp": "standards.lock.json.tmp",
                    "manifest_tmp": "engineering-manifest.yaml.tmp",
                    "lock_bak": "standards.lock.json.bak",
                    "manifest_bak": "engineering-manifest.yaml.bak",
                },
            }
            journal_path.write_text(json.dumps(journal_data, indent=2), encoding="utf-8")

            # 1. Detect interrupted state
            status = detect_interrupted_transaction(dst)
            self.assertTrue(status.get("interrupted"))
            self.assertIn("standards.lock.json.bak", status.get("backup_files", []))
            self.assertIn("engineering-manifest.yaml.bak", status.get("backup_files", []))

            # 2. Recover from interrupted state
            ok, err = recover_interrupted_transaction(dst)
            self.assertTrue(ok, err)
            self.assertEqual(lock_path.read_bytes(), orig_lock_bytes)
            self.assertEqual(manifest_path.read_bytes(), orig_manifest_bytes)

            # 3. Verify clean state after recovery
            status_after = detect_interrupted_transaction(dst)
            self.assertFalse(status_after.get("interrupted"))
            self.assertFalse(lock_bak.exists())
            self.assertFalse(manifest_bak.exists())
            self.assertFalse(journal_path.exists())

    def test_g8_interrupted_transaction_detected_in_verify_lock_and_blocks(self) -> None:
        """P0-B Governance Gate: verify_project_lock detects interrupted transaction backups
        and blocks with INTERRUPTED_TRANSACTION_PENDING.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_bak = dst / "standards.lock.json.bak"
            lock_bak.write_text("{}", encoding="utf-8")

            res = verify_project_lock(project_root=dst, standards_root=ROOT)
            self.assertEqual(res.get("status"), "BLOCK")
            self.assertTrue(any("INTERRUPTED_TRANSACTION_PENDING" in e for e in res.get("errors", [])), res)

    def test_g9_original_lock_backup_missing_fails(self) -> None:
        """P0 Fault Injection G9: When original lock backup is missing, recovery blocks and preserves journal."""
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            manifest_path = dst / "engineering-manifest.yaml"
            manifest_bak = dst / "engineering-manifest.yaml.bak"
            journal_path = dst / ".standards_sync_tx.json"

            orig_man_bytes = manifest_path.read_bytes()
            manifest_bak.write_bytes(orig_man_bytes)

            journal_data = {
                "tx_id": "tx-g9",
                "phase": "LOCK_REPLACED",
                "operation_type": "UPDATE",
                "status": "IN_PROGRESS",
                "has_orig_lock": True,
                "has_orig_manifest": True,
                "orig_lock_sha256": hashlib.sha256(lock_path.read_bytes()).hexdigest(),
                "orig_manifest_sha256": hashlib.sha256(orig_man_bytes).hexdigest(),
                "backup_lock_sha256": hashlib.sha256(lock_path.read_bytes()).hexdigest(),
                "backup_manifest_sha256": hashlib.sha256(orig_man_bytes).hexdigest(),
                "targets": {"lock_path": "standards.lock.json"},
            }
            journal_path.write_text(json.dumps(journal_data, indent=2), encoding="utf-8")

            ok, err = recover_interrupted_transaction(dst)
            self.assertFalse(ok)
            self.assertIn("MISSING_REQUIRED_BACKUP", str(err))
            self.assertTrue(journal_path.exists())

            # verify_project_lock must also block
            res = verify_project_lock(dst, standards_root=ROOT, allow_offline=True)
            self.assertEqual(res.get("status"), "BLOCK")

    def test_g10_original_manifest_backup_missing_fails(self) -> None:
        """P0 Fault Injection G10: When original manifest backup is missing, recovery blocks and preserves journal."""
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            lock_bak = dst / "standards.lock.json.bak"
            manifest_path = dst / "engineering-manifest.yaml"
            journal_path = dst / ".standards_sync_tx.json"

            orig_lock_bytes = lock_path.read_bytes()
            lock_bak.write_bytes(orig_lock_bytes)

            journal_data = {
                "tx_id": "tx-g10",
                "phase": "LOCK_REPLACED",
                "operation_type": "UPDATE",
                "status": "IN_PROGRESS",
                "has_orig_lock": True,
                "has_orig_manifest": True,
                "orig_lock_sha256": hashlib.sha256(orig_lock_bytes).hexdigest(),
                "orig_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
                "backup_lock_sha256": hashlib.sha256(orig_lock_bytes).hexdigest(),
                "backup_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
                "targets": {"manifest_path": "engineering-manifest.yaml"},
            }
            journal_path.write_text(json.dumps(journal_data, indent=2), encoding="utf-8")

            ok, err = recover_interrupted_transaction(dst)
            self.assertFalse(ok)
            self.assertIn("MISSING_REQUIRED_BACKUP", str(err))
            self.assertTrue(journal_path.exists())
            self.assertTrue(lock_bak.exists())

            res = verify_project_lock(dst, standards_root=ROOT, allow_offline=True)
            self.assertEqual(res.get("status"), "BLOCK")

    def test_g11_backup_sha256_tampered_fails(self) -> None:
        """P0 Fault Injection G11: When backup file SHA256 has been tampered, recovery blocks and preserves evidence."""
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            manifest_path = dst / "engineering-manifest.yaml"
            lock_bak = dst / "standards.lock.json.bak"
            manifest_bak = dst / "engineering-manifest.yaml.bak"
            journal_path = dst / ".standards_sync_tx.json"

            orig_lock_bytes = lock_path.read_bytes()
            orig_man_bytes = manifest_path.read_bytes()
            lock_bak.write_bytes(orig_lock_bytes)
            # Tamper manifest backup
            manifest_bak.write_bytes(b"tampered content\n")

            journal_data = {
                "tx_id": "tx-g11",
                "phase": "LOCK_REPLACED",
                "operation_type": "UPDATE",
                "status": "IN_PROGRESS",
                "has_orig_lock": True,
                "has_orig_manifest": True,
                "orig_lock_sha256": hashlib.sha256(orig_lock_bytes).hexdigest(),
                "orig_manifest_sha256": hashlib.sha256(orig_man_bytes).hexdigest(),
                "backup_lock_sha256": hashlib.sha256(orig_lock_bytes).hexdigest(),
                "backup_manifest_sha256": hashlib.sha256(orig_man_bytes).hexdigest(),
                "targets": {},
            }
            journal_path.write_text(json.dumps(journal_data, indent=2), encoding="utf-8")

            ok, err = recover_interrupted_transaction(dst)
            self.assertFalse(ok)
            self.assertIn("BACKUP_SHA256_MISMATCH", str(err))
            # Evidence must be preserved
            self.assertTrue(journal_path.exists())
            self.assertTrue(manifest_bak.exists())
            self.assertEqual(manifest_bak.read_bytes(), b"tampered content\n")

            res = verify_project_lock(dst, standards_root=ROOT, allow_offline=True)
            self.assertEqual(res.get("status"), "BLOCK")

    def test_g12_initialization_mode_crash_recovers_cleanly(self) -> None:
        """P0 Fault Injection G12: When initialization crashes, recovery removes newly created files only,
        never deleting unrelated historical files, and restores clean state.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            # Historical unrelated file
            history_file = dst / "README.md"
            history_file.write_text("# Historical Project\n", encoding="utf-8")

            # In initialization, lock and manifest did NOT exist beforehand
            lock_path = dst / "standards.lock.json"
            lock_tmp = dst / "standards.lock.json.tmp"
            manifest_path = dst / "engineering-manifest.yaml"
            journal_path = dst / ".standards_sync_tx.json"

            lock_path.write_text("{\"created\": \"in-initialization\"}\n", encoding="utf-8")
            lock_tmp.write_text("{\"tmp\": true}\n", encoding="utf-8")

            journal_data = {
                "tx_id": "tx-g12",
                "phase": "LOCK_REPLACED",
                "operation_type": "INITIALIZATION",
                "status": "IN_PROGRESS",
                "has_orig_lock": False,
                "has_orig_manifest": False,
                "created_new_lock": True,
                "created_new_manifest": True,
                "orig_lock_sha256": None,
                "orig_manifest_sha256": None,
                "backup_lock_sha256": None,
                "backup_manifest_sha256": None,
                "targets": {
                    "lock_path": "standards.lock.json",
                    "manifest_path": "engineering-manifest.yaml",
                },
            }
            journal_path.write_text(json.dumps(journal_data, indent=2), encoding="utf-8")

            ok, err = recover_interrupted_transaction(dst)
            self.assertTrue(ok, err)

            # Verified: newly created lock was deleted
            self.assertFalse(lock_path.exists())
            self.assertFalse(lock_tmp.exists())
            self.assertFalse(manifest_path.exists())
            self.assertFalse(journal_path.exists())

            # Verified: historical unrelated file strictly preserved
            self.assertTrue(history_file.exists())
            self.assertEqual(history_file.read_text(encoding="utf-8"), "# Historical Project\n")

    def test_g13_recovery_process_secondary_failure_preserves_evidence(self) -> None:
        """P0 Fault Injection G13: When a secondary failure occurs during restoration,
        backups and journal are preserved, and status is recorded as RECOVERY_FAILED.
        """
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            manifest_path = dst / "engineering-manifest.yaml"
            lock_bak = dst / "standards.lock.json.bak"
            manifest_bak = dst / "engineering-manifest.yaml.bak"
            journal_path = dst / ".standards_sync_tx.json"

            orig_lock_bytes = lock_path.read_bytes()
            orig_man_bytes = manifest_path.read_bytes()
            lock_bak.write_bytes(orig_lock_bytes)
            manifest_bak.write_bytes(orig_man_bytes)

            journal_data = {
                "tx_id": "tx-g13",
                "phase": "LOCK_REPLACED",
                "operation_type": "UPDATE",
                "status": "IN_PROGRESS",
                "has_orig_lock": True,
                "has_orig_manifest": True,
                "orig_lock_sha256": hashlib.sha256(orig_lock_bytes).hexdigest(),
                "orig_manifest_sha256": hashlib.sha256(orig_man_bytes).hexdigest(),
                "backup_lock_sha256": hashlib.sha256(orig_lock_bytes).hexdigest(),
                "backup_manifest_sha256": hashlib.sha256(orig_man_bytes).hexdigest(),
                "targets": {},
            }
            journal_path.write_text(json.dumps(journal_data, indent=2), encoding="utf-8")

            def broken_restore(src: Path, target: Path) -> None:
                raise PermissionError("Injected secondary disk restore failure")

            ok, err = recover_interrupted_transaction(dst, restore_fn=broken_restore)
            self.assertFalse(ok)
            self.assertIn("RECOVERY_FAILED", str(err))

            # Both backups and journal must remain preserved
            self.assertTrue(lock_bak.exists())
            self.assertTrue(manifest_bak.exists())
            self.assertTrue(journal_path.exists())
            j_after = json.loads(journal_path.read_text(encoding="utf-8"))
            self.assertEqual(j_after.get("status"), "RECOVERY_FAILED")

    def test_g14_recovery_idempotency_subsequent_call_succeeds(self) -> None:
        """P0 Fault Injection G14: Executing recovery again after successful completion is idempotent and succeeds cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            manifest_path = dst / "engineering-manifest.yaml"
            orig_lock = lock_path.read_text(encoding="utf-8")
            orig_manifest = manifest_path.read_text(encoding="utf-8")

            # Clean state without pending transaction
            ok1, err1 = recover_interrupted_transaction(dst)
            self.assertTrue(ok1, err1)
            self.assertIsNone(err1)

            # Second call
            ok2, err2 = recover_interrupted_transaction(dst)
            self.assertTrue(ok2, err2)
            self.assertIsNone(err2)

            # File contents intact
            self.assertEqual(lock_path.read_text(encoding="utf-8"), orig_lock)
            self.assertEqual(manifest_path.read_text(encoding="utf-8"), orig_manifest)

    def test_g15_corrupt_journal_blocks_recovery_and_preserves_backups(self) -> None:
        """P0 Fault Injection G15: Corrupt or malformed journal blocks recovery with CORRUPT_TRANSACTION_JOURNAL
        and preserves backup files.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_bak = dst / "standards.lock.json.bak"
            manifest_bak = dst / "engineering-manifest.yaml.bak"
            journal_path = dst / ".standards_sync_tx.json"

            lock_bak.write_text("{\"backup\": true}\n", encoding="utf-8")
            manifest_bak.write_text("backup: true\n", encoding="utf-8")
            journal_path.write_text("{invalid-json-content", encoding="utf-8")

            ok, err = recover_interrupted_transaction(dst)
            self.assertFalse(ok)
            self.assertIn("CORRUPT_TRANSACTION_JOURNAL", str(err))

            # Backup files must be preserved
            self.assertTrue(lock_bak.exists())
            self.assertTrue(manifest_bak.exists())
            self.assertTrue(journal_path.exists())

            # verify_project_lock must also block
            res = verify_project_lock(dst, standards_root=ROOT, allow_offline=True)
            self.assertEqual(res.get("status"), "BLOCK")


    # =========================================================================
    # H. Release Discovery & Semantic Tests (P2 Remediation)
    # =========================================================================
    def test_h1_official_release_defined_by_annotated_git_tags_not_github_releases(self) -> None:
        """P2 Regression: Official releases are discovered from Git Annotated Tags,
        never from GitHub /releases/latest REST API objects.
        """
        res = discover_latest_official_tag(
            standards_root=ROOT,
            remote_url=str(ROOT),
            ci_status_override="PASS",
        )
        self.assertIn(res["status"], ("PASS", "NOT_VERIFIABLE"))
        self.assertIn(res["tag"], ("v2.11.0", "v3.0.0", "v3.0.1", "v3.0.2", "v3.1.0", "v3.2.0", "v3.2.1", "v3.2.2"))
        if res["tag"] == "v3.2.2":
            self.assertEqual(res["version"], "3.2.2")
            self.assertRegex(res["peeled_commit"], r"^[0-9a-f]{40}$")
            self.assertRegex(res["tag_object_sha"], r"^[0-9a-f]{40}$")
            self.assertNotEqual(res["peeled_commit"], res["tag_object_sha"])
        elif res["tag"] == "v3.2.1":
            self.assertEqual(res["version"], "3.2.1")
            self.assertRegex(res["peeled_commit"], r"^[0-9a-f]{40}$")
            self.assertRegex(res["tag_object_sha"], r"^[0-9a-f]{40}$")
            self.assertNotEqual(res["peeled_commit"], res["tag_object_sha"])
        elif res["tag"] == "v3.2.0":
            self.assertEqual(res["version"], "3.2.0")
            self.assertEqual(res["peeled_commit"], "837a2f00756905aceb902afb47dc36e248578bc3")
            self.assertEqual(res["tag_object_sha"], "dc4d2e088a539a057113d6f11de50cbb867c265c")
        elif res["tag"] == "v3.1.0":
            self.assertEqual(res["version"], "3.1.0")
            self.assertEqual(res["peeled_commit"], "a7fbbb90507519ac089ca9a805113e583d149249")
            self.assertEqual(res["tag_object_sha"], "fae1ecb5a2d992acaedae2eccd3b175966d5966c")
        elif res["tag"] == "v3.0.2":
            self.assertEqual(res["version"], "3.0.2")
            self.assertEqual(res["peeled_commit"], "0c1b48a1a6ac2f205ca77b2c34665704f44044f6")
            self.assertEqual(res["tag_object_sha"], "56578f1b790ea4356cb671cdf1e3348cbd85f9ca")
        elif res["tag"] == "v3.0.1":
            self.assertEqual(res["version"], "3.0.1")
            self.assertEqual(res["peeled_commit"], "4facfdcd17a3003f04e7deaa3dbdcb320ff82afa")
            self.assertEqual(res["tag_object_sha"], "a712e1689dbd62dc87ecb166e60cc17b6c7fa1c4")
        elif res["tag"] == "v3.0.0":
            self.assertEqual(res["version"], "3.0.0")
            self.assertEqual(res["peeled_commit"], "8b223019c254e0edeb94576b94af46c1e48b0316")
            self.assertEqual(res["tag_object_sha"], "8256bb384e62894219db0992a2cb57e16d4fa8cd")
        else:
            self.assertEqual(res["version"], "2.11.0")
            self.assertEqual(res["tag_object_sha"], BASELINE_TAG_OBJ)
            self.assertEqual(res["peeled_commit"], BASELINE_COMMIT)
        # Tag object SHA must differ from peeled commit SHA (proving annotated tag, not lightweight)
        self.assertNotEqual(res["tag_object_sha"], res["peeled_commit"])

    def test_h2_discover_never_mutates_local_project_files(self) -> None:
        """P2 Regression: Discover operation is strictly read-only and does not modify
        standards.lock.json or engineering-manifest.yaml in consumer projects.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            _copy_minimal_valid_project(dst)
            lock_path = dst / "standards.lock.json"
            manifest_path = dst / "engineering-manifest.yaml"
            pre_lock = lock_path.read_text(encoding="utf-8")
            pre_manifest = manifest_path.read_text(encoding="utf-8")

            _ = discover_latest_official_tag(
                standards_root=ROOT,
                remote_url=str(ROOT),
                ci_status_override="PASS",
            )

            self.assertEqual(lock_path.read_text(encoding="utf-8"), pre_lock)
            self.assertEqual(manifest_path.read_text(encoding="utf-8"), pre_manifest)


    # =========================================================================
    # Owner GitHub Review Provenance Tests (P1-C Remediation)
    # =========================================================================
    def test_owner_github_review_provenance_success_path(self) -> None:
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-09T10:00:00Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "owner_approval": {
                "approved_decision_ids": ["D-001"],
                "approved_at": "2026-11-09T10:00:00Z",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
            },
            "approval_event": {
                "event_type": "GITHUB_PR_REVIEW_EVENT",
                "provenance_type": "GITHUB_PR_REVIEW",
                "event_id": "123456",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "GATE_MAPPING",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "xiefeifeihu",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8/reviews/123456",
                },
            },
        }
        review_data = {
            "id": 123456,
            "user": {"login": "xiefeifeihu"},
            "state": "APPROVED",
            "commit_id": commit,
            "body": f"MAPPING_DIGEST={digest}\nAPPROVED_DECISION_IDS=D-001\nAPPROVAL_SCOPE=GATE_MAPPING",
            "submitted_at": "2026-11-09T10:00:00Z",
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(review_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "VERIFIED", errors)
        self.assertEqual(errors, [])

    def test_owner_review_agent_self_approval_fails(self) -> None:
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-09T10:00:00Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "owner_approval": {
                "approved_decision_ids": ["D-001"],
                "approved_at": "2026-11-09T10:00:00Z",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
            },
            "approval_event": {
                "event_type": "GITHUB_PR_REVIEW_EVENT",
                "provenance_type": "GITHUB_PR_REVIEW",
                "event_id": "123456",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "GATE_MAPPING",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "xiefeifeihu",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8/reviews/123456",
                },
            },
        }
        review_data = {
            "id": 123456,
            "user": {"login": "CODING_AGENT"},
            "state": "APPROVED",
            "commit_id": commit,
            "body": f"MAPPING_DIGEST={digest}\nAPPROVED_DECISION_IDS=D-001\nAPPROVAL_SCOPE=GATE_MAPPING",
            "submitted_at": "2026-11-09T10:00:00Z",
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(review_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "FAILED")
        self.assertTrue(any("AGENT_SELF_APPROVAL_FORBIDDEN" in e for e in errors), errors)

    def test_owner_review_mapping_digest_change_fails(self) -> None:
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-09T10:00:00Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "owner_approval": {
                "approved_decision_ids": ["D-001"],
                "approved_at": "2026-11-09T10:00:00Z",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
            },
            "approval_event": {
                "event_type": "GITHUB_PR_REVIEW_EVENT",
                "provenance_type": "GITHUB_PR_REVIEW",
                "event_id": "123456",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "GATE_MAPPING",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "xiefeifeihu",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8/reviews/123456",
                },
            },
        }
        review_data = {
            "id": 123456,
            "user": {"login": "xiefeifeihu"},
            "state": "APPROVED",
            "commit_id": commit,
            "body": f"MAPPING_DIGEST={'f' * 64}\nAPPROVED_DECISION_IDS=D-001\nAPPROVAL_SCOPE=GATE_MAPPING",
            "submitted_at": "2026-11-09T10:00:00Z",
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(review_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "FAILED")
        self.assertTrue(any("APPROVAL_REVIEW_CONTENT_BINDING_MISSING" in e for e in errors), errors)

    def test_owner_review_commit_mismatch_fails(self) -> None:
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-09T10:00:00Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "owner_approval": {
                "approved_decision_ids": ["D-001"],
                "approved_at": "2026-11-09T10:00:00Z",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
            },
            "approval_event": {
                "event_type": "GITHUB_PR_REVIEW_EVENT",
                "provenance_type": "GITHUB_PR_REVIEW",
                "event_id": "123456",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "GATE_MAPPING",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "xiefeifeihu",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8/reviews/123456",
                },
            },
        }
        review_data = {
            "id": 123456,
            "user": {"login": "xiefeifeihu"},
            "state": "APPROVED",
            "commit_id": "b" * 40,
            "body": f"MAPPING_DIGEST={digest}\nAPPROVED_DECISION_IDS=D-001\nAPPROVAL_SCOPE=GATE_MAPPING",
            "submitted_at": "2026-11-09T10:00:00Z",
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(review_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "FAILED")
        self.assertTrue(any("APPROVAL_REVIEW_COMMIT_MISMATCH" in e for e in errors), errors)

    def test_owner_review_revoked_dismissed_fails(self) -> None:
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-09T10:00:00Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "owner_approval": {
                "approved_decision_ids": ["D-001"],
                "approved_at": "2026-11-09T10:00:00Z",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
            },
            "approval_event": {
                "event_type": "GITHUB_PR_REVIEW_EVENT",
                "provenance_type": "GITHUB_PR_REVIEW",
                "event_id": "123456",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "GATE_MAPPING",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "xiefeifeihu",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8/reviews/123456",
                },
            },
        }
        review_data = {
            "id": 123456,
            "user": {"login": "xiefeifeihu"},
            "state": "DISMISSED",
            "commit_id": commit,
            "body": f"MAPPING_DIGEST={digest}\nAPPROVED_DECISION_IDS=D-001\nAPPROVAL_SCOPE=GATE_MAPPING",
            "submitted_at": "2026-11-09T10:00:00Z",
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(review_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "FAILED")
        self.assertTrue(any("APPROVAL_REVIEW_NOT_APPROVED" in e for e in errors), errors)

    def test_owner_review_scope_mismatch_fails(self) -> None:
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-09T10:00:00Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "owner_approval": {
                "approved_decision_ids": ["D-001"],
                "approved_at": "2026-11-09T10:00:00Z",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
            },
            "approval_event": {
                "event_type": "GITHUB_PR_REVIEW_EVENT",
                "provenance_type": "GITHUB_PR_REVIEW",
                "event_id": "123456",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "ENGINEERING_BASELINE",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "xiefeifeihu",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8/reviews/123456",
                },
            },
        }
        review_data = {
            "id": 123456,
            "user": {"login": "xiefeifeihu"},
            "state": "APPROVED",
            "commit_id": commit,
            "body": f"MAPPING_DIGEST={digest}\nAPPROVED_DECISION_IDS=D-001\nAPPROVAL_SCOPE=GATE_MAPPING",
            "submitted_at": "2026-11-09T10:00:00Z",
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(review_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "FAILED")
        self.assertTrue(any("EVENT_SCOPE_MISMATCH" in e for e in errors), errors)

    def test_owner_review_time_mismatch_fails(self) -> None:
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-09T10:00:00Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "owner_approval": {
                "approved_decision_ids": ["D-001"],
                "approved_at": "2026-11-09T10:00:00Z",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
            },
            "approval_event": {
                "event_type": "GITHUB_PR_REVIEW_EVENT",
                "provenance_type": "GITHUB_PR_REVIEW",
                "event_id": "123456",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "GATE_MAPPING",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "xiefeifeihu",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8/reviews/123456",
                },
            },
        }
        review_data = {
            "id": 123456,
            "user": {"login": "xiefeifeihu"},
            "state": "APPROVED",
            "commit_id": commit,
            "body": f"MAPPING_DIGEST={digest}\nAPPROVED_DECISION_IDS=D-001\nAPPROVAL_SCOPE=GATE_MAPPING",
            "submitted_at": "2026-11-09T12:00:00Z",
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(review_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "FAILED")
        self.assertTrue(any("APPROVAL_TIME_MISMATCH" in e for e in errors), errors)

    # =========================================================================
    # G16-G21: Concurrency and Cleanup Robustness (P1-D Remediation)
    # =========================================================================
    def test_owner_merge_event_approved_verifies(self) -> None:
        """Section II: Owner PR Merge Event positive verification path."""
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-10T02:09:26Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "owner_approval": {
                "approved_decision_ids": ["D-001"],
                "approved_at": "2026-11-10T02:09:26Z",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
            },
            "approval_event": {
                "event_type": "GITHUB_PR_MERGE_EVENT",
                "provenance_type": "GITHUB_PR_MERGE",
                "event_id": "8",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "GATE_MAPPING",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "xiefeifeihu",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8",
                },
            },
        }
        pr_data = {
            "number": 8,
            "merged": True,
            "merged_by": {"login": "xiefeifeihu"},
            "base": {"ref": "main"},
            "head": {"sha": commit},
            "merged_at": "2026-11-10T02:09:26Z",
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(pr_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "VERIFIED", errors)
        self.assertEqual(errors, [])

    def test_owner_merge_event_unmerged_pr_fails(self) -> None:
        """Section II: Unmerged PR must fail with APPROVAL_PR_NOT_MERGED; status stays OWNER_APPROVAL_REQUIRED."""
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-10T02:09:26Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "owner_approval": {
                "approved_decision_ids": ["D-001"],
                "approved_at": "2026-11-10T02:09:26Z",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
            },
            "approval_event": {
                "event_type": "GITHUB_PR_MERGE_EVENT",
                "provenance_type": "GITHUB_PR_MERGE",
                "event_id": "8",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "GATE_MAPPING",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "xiefeifeihu",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8",
                },
            },
        }
        pr_data = {
            "number": 8,
            "merged": False,
            "merged_by": None,
            "base": {"ref": "main"},
            "head": {"sha": commit},
            "merged_at": None,
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(pr_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "FAILED")
        self.assertTrue(any("APPROVAL_PR_NOT_MERGED" in e for e in errors), errors)

    def test_owner_merge_event_merged_by_non_owner_fails(self) -> None:
        """Section II: PR merged by unauthorized third-party user must fail."""
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-10T02:09:26Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "approval_event": {
                "event_type": "GITHUB_PR_MERGE_EVENT",
                "provenance_type": "GITHUB_PR_MERGE",
                "event_id": "8",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "GATE_MAPPING",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "xiefeifeihu",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8",
                },
            },
        }
        pr_data = {
            "number": 8,
            "merged": True,
            "merged_by": {"login": "attacker-user"},
            "base": {"ref": "main"},
            "head": {"sha": commit},
            "merged_at": "2026-11-10T02:09:26Z",
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(pr_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "FAILED")
        self.assertTrue(any("APPROVAL_ACTOR_MISMATCH" in e for e in errors), errors)

    def test_owner_merge_event_base_branch_not_main_fails(self) -> None:
        """Section II: PR merged into non-main branch must fail."""
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-10T02:09:26Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "approval_event": {
                "event_type": "GITHUB_PR_MERGE_EVENT",
                "provenance_type": "GITHUB_PR_MERGE",
                "event_id": "8",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "GATE_MAPPING",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "xiefeifeihu",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8",
                },
            },
        }
        pr_data = {
            "number": 8,
            "merged": True,
            "merged_by": {"login": "xiefeifeihu"},
            "base": {"ref": "feat/other"},
            "head": {"sha": commit},
            "merged_at": "2026-11-10T02:09:26Z",
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(pr_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "FAILED")
        self.assertTrue(any("APPROVAL_PR_BASE_BRANCH_MISMATCH" in e for e in errors), errors)

    def test_owner_merge_event_head_commit_mismatch_fails(self) -> None:
        """Section II: PR head commit must match candidate commit."""
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-10T02:09:26Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "approval_event": {
                "event_type": "GITHUB_PR_MERGE_EVENT",
                "provenance_type": "GITHUB_PR_MERGE",
                "event_id": "8",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "GATE_MAPPING",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "xiefeifeihu",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8",
                },
            },
        }
        pr_data = {
            "number": 8,
            "merged": True,
            "merged_by": {"login": "xiefeifeihu"},
            "base": {"ref": "main"},
            "head": {"sha": "b" * 40},
            "merged_at": "2026-11-10T02:09:26Z",
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(pr_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "FAILED")
        self.assertTrue(any("APPROVAL_PR_HEAD_COMMIT_MISMATCH" in e for e in errors), errors)

    def test_owner_merge_event_agent_actor_fails(self) -> None:
        """Section II: Agent or bot actor cannot perform Owner merge approval."""
        from unittest.mock import patch
        commit = "a" * 40
        digest = "1a5152a6773f0ceccc961fe528c0187d95c642bff2978eec586260d9e8453f25"
        repo = "xiefeifeihu/AI-Engineering-Standards"
        record = {
            "schema_version": "1.0.0",
            "repository": repo,
            "candidate_commit": commit,
            "content_sha256": f"sha256:{digest}",
            "approved_at": "2026-11-10T02:09:26Z",
            "approval_scope": "GATE_MAPPING",
            "approval_status": "OWNER_APPROVED",
            "approval_event": {
                "event_type": "GITHUB_PR_MERGE_EVENT",
                "provenance_type": "GITHUB_PR_MERGE",
                "event_id": "8",
                "candidate_commit": commit,
                "content_sha256": f"sha256:{digest}",
                "approval_scope": "GATE_MAPPING",
                "actor_identity": {
                    "identity_type": "GITHUB_USER",
                    "identity_id": "claude-code",
                    "service_provenance_ref": f"https://api.github.com/repos/{repo}/pulls/8",
                },
            },
        }
        pr_data = {
            "number": 8,
            "merged": True,
            "merged_by": {"login": "claude-code"},
            "base": {"ref": "main"},
            "head": {"sha": commit},
            "merged_at": "2026-11-10T02:09:26Z",
        }
        with patch.dict(os.environ, {"GITHUB_TOKEN": "mock-token"}):
            with patch("urllib.request.urlopen", return_value=FakeResponse(pr_data)):
                status, errors = verify_approval_event_provenance(record)
        self.assertEqual(status, "FAILED")
        self.assertTrue(any("AGENT_SELF_APPROVAL_FORBIDDEN" in e for e in errors), errors)

    def test_g16_concurrent_upgrade_processes_blocked_by_mutex(self) -> None:
        from tools.standards_sync.core import _os_lock_file
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            (dst / "standards.lock.json").write_text("{}", encoding="utf-8")
            (dst / "engineering-manifest.yaml").write_text("standards: {}", encoding="utf-8")
            lock_file = dst / ".standards_sync.lock"
            fd_holder = os.open(str(lock_file), os.O_CREAT | os.O_RDWR, 0o644)
            os.write(fd_holder, json.dumps({"pid": 999999, "tx_id": "other-process"}).encode("utf-8"))
            _os_lock_file(fd_holder)
            try:
                ok, err = execute_transactional_two_file_update(
                    project_root=dst,
                    new_lock={"version": "3.0.0"},
                    new_manifest_standards={"version": "3.0.0"},
                )
                self.assertFalse(ok)
                self.assertIn("TRANSACTION_CONCURRENCY_BLOCKED", str(err))
            finally:
                os.close(fd_holder)

    def test_g17_upgrade_and_recover_concurrent_blocked(self) -> None:
        from tools.standards_sync.core import _os_lock_file
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            lock_file = dst / ".standards_sync.lock"
            fd_holder = os.open(str(lock_file), os.O_CREAT | os.O_RDWR, 0o644)
            os.write(fd_holder, json.dumps({"pid": 999999, "tx_id": "other-process"}).encode("utf-8"))
            _os_lock_file(fd_holder)
            try:
                ok, err = recover_interrupted_transaction(dst)
                self.assertFalse(ok)
                self.assertIn("TRANSACTION_CONCURRENCY_BLOCKED", str(err))
            finally:
                os.close(fd_holder)

    def test_g18_backup_deletion_failure_preserves_committed_cleanup_pending(self) -> None:
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            (dst / "standards.lock.json").write_text(json.dumps({"version": "2.11.0", "tag": "v2.11.0", "peeled_commit": "abc"}), encoding="utf-8")
            (dst / "engineering-manifest.yaml").write_text("standards:\n  version: '2.11.0'\n  tag: 'v2.11.0'\n  peeled_commit: 'abc'\n", encoding="utf-8")

            new_lock = {"version": "3.0.0", "tag": "v3.0.0", "peeled_commit": "xyz"}
            new_manifest = {"version": "3.0.0", "tag": "v3.0.0", "peeled_commit": "xyz"}

            orig_unlink = Path.unlink
            def failing_unlink(path_self, *args, **kwargs):
                if path_self.name.endswith(".bak"):
                    raise PermissionError(f"Mocked unlink failure on {path_self.name}")
                return orig_unlink(path_self, *args, **kwargs)

            with patch.object(Path, "unlink", side_effect=failing_unlink, autospec=True):
                ok, err = execute_transactional_two_file_update(dst, new_lock, new_manifest)

            self.assertFalse(ok)
            self.assertIn("TRANSACTION_CLEANUP_PENDING", str(err))
            journal_path = dst / ".standards_sync_tx.json"
            self.assertTrue(journal_path.exists())
            jdata = json.loads(journal_path.read_text(encoding="utf-8"))
            self.assertEqual(jdata.get("status"), "CLEANUP_PENDING")
            self.assertEqual(jdata.get("phase"), "COMMITTED")
            curr_lock = json.loads((dst / "standards.lock.json").read_text(encoding="utf-8"))
            self.assertEqual(curr_lock.get("version"), "3.0.0")

    def test_g19_journal_deletion_failure_preserves_committed_cleanup_pending(self) -> None:
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            (dst / "standards.lock.json").write_text(json.dumps({"version": "2.11.0", "tag": "v2.11.0", "peeled_commit": "abc"}), encoding="utf-8")
            (dst / "engineering-manifest.yaml").write_text("standards:\n  version: '2.11.0'\n  tag: 'v2.11.0'\n  peeled_commit: 'abc'\n", encoding="utf-8")

            new_lock = {"version": "3.0.0", "tag": "v3.0.0", "peeled_commit": "xyz"}
            new_manifest = {"version": "3.0.0", "tag": "v3.0.0", "peeled_commit": "xyz"}

            orig_unlink = Path.unlink
            def failing_unlink(path_self, *args, **kwargs):
                if path_self.name == ".standards_sync_tx.json":
                    raise PermissionError("Mocked unlink failure on journal")
                return orig_unlink(path_self, *args, **kwargs)

            with patch.object(Path, "unlink", side_effect=failing_unlink, autospec=True):
                ok, err = execute_transactional_two_file_update(dst, new_lock, new_manifest)

            self.assertFalse(ok)
            self.assertIn("TRANSACTION_CLEANUP_PENDING", str(err))
            journal_path = dst / ".standards_sync_tx.json"
            self.assertTrue(journal_path.exists())
            jdata = json.loads(journal_path.read_text(encoding="utf-8"))
            self.assertEqual(jdata.get("status"), "CLEANUP_PENDING")
            self.assertEqual(jdata.get("phase"), "COMMITTED")

    def test_g20_crash_after_committed_phase_recovers_via_cleanup_not_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            (dst / "standards.lock.json").write_text(json.dumps({"version": "3.0.0"}), encoding="utf-8")
            (dst / "engineering-manifest.yaml").write_text("standards:\n  version: '3.0.0'\n", encoding="utf-8")
            (dst / "standards.lock.json.bak").write_text(json.dumps({"version": "2.11.0"}), encoding="utf-8")
            (dst / "engineering-manifest.yaml.bak").write_text("standards:\n  version: '2.11.0'\n", encoding="utf-8")

            journal_data = {
                "tx_id": "tx-123",
                "phase": "COMMITTED",
                "operation_type": "UPDATE",
                "status": "CLEANUP_PENDING",
                "has_orig_lock": True,
                "has_orig_manifest": True,
                "targets": {
                    "lock_path": "standards.lock.json",
                    "manifest_path": "engineering-manifest.yaml",
                    "lock_bak": "standards.lock.json.bak",
                    "manifest_bak": "engineering-manifest.yaml.bak",
                },
            }
            (dst / ".standards_sync_tx.json").write_text(json.dumps(journal_data), encoding="utf-8")

            ok, err = recover_interrupted_transaction(dst)
            self.assertTrue(ok, err)
            self.assertFalse((dst / ".standards_sync_tx.json").exists())
            self.assertFalse((dst / "standards.lock.json.bak").exists())
            self.assertFalse((dst / "engineering-manifest.yaml.bak").exists())
            curr_lock = json.loads((dst / "standards.lock.json").read_text(encoding="utf-8"))
            self.assertEqual(curr_lock.get("version"), "3.0.0")

    def test_g21_cleanup_retry_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            ok, err = recover_interrupted_transaction(dst)
            self.assertTrue(ok)
            self.assertIsNone(err)

            ok2, err2 = recover_interrupted_transaction(dst)
            self.assertTrue(ok2)
            self.assertIsNone(err2)

    def test_g22_real_multiprocess_lock_concurrency_blocked(self) -> None:
        """P1-A: Real multi-process concurrency test. When parent process holds lock,
        child process attempting to acquire lock is blocked by mutual exclusion.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            ok, err, fd = acquire_transaction_lock(dst, "parent-tx", timeout=1.0)
            self.assertTrue(ok)
            try:
                child_code = f"""
import sys
from pathlib import Path
sys.path.insert(0, r"{ROOT}")
from tools.standards_sync.core import acquire_transaction_lock
ok, err, fd = acquire_transaction_lock(Path(r"{dst}"), "child-tx", timeout=0.2)
if not ok and "TRANSACTION_CONCURRENCY_BLOCKED" in str(err):
    print("CHILD_BLOCKED_OK")
else:
    print(f"CHILD_UNEXPECTED: ok={{ok}}, err={{err}}")
"""
                res = subprocess.run([sys.executable, "-c", child_code], capture_output=True, text=True)
                self.assertIn("CHILD_BLOCKED_OK", res.stdout.strip())
            finally:
                release_transaction_lock(dst, fd)

    def test_g23_stale_lock_recovered_after_holder_process_killed(self) -> None:
        """P1-A: Stale lock recovery when holder process is forcefully terminated (killed)
        mid-transaction. recover_interrupted_transaction safely detects dead process PID,
        checks transaction identity against journal, and restores backups.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            lock_path = dst / "standards.lock.json"
            man_path = dst / "engineering-manifest.yaml"
            lock_path.write_text(json.dumps({"version": "2.11.0", "tag": "v2.11.0", "peeled_commit": "abc"}), encoding="utf-8")
            man_path.write_text("standards:\n  version: '2.11.0'\n  tag: 'v2.11.0'\n  peeled_commit: 'abc'\n", encoding="utf-8")

            child_code = f"""
import sys, time, json, hashlib
from pathlib import Path
sys.path.insert(0, r"{ROOT}")
from tools.standards_sync.core import acquire_transaction_lock
dst = Path(r"{dst}")
ok, err, fd = acquire_transaction_lock(dst, "crashed-tx-001", timeout=1.0)
if not ok:
    print("LOCK_FAILED")
    sys.exit(1)

lock_bytes = (dst / "standards.lock.json").read_bytes()
man_bytes = (dst / "engineering-manifest.yaml").read_bytes()
(dst / "standards.lock.json.bak").write_bytes(lock_bytes)
(dst / "engineering-manifest.yaml.bak").write_bytes(man_bytes)

(dst / "standards.lock.json").write_text(json.dumps({{"version": "corrupted"}}), encoding="utf-8")

journal = {{
    "tx_id": "crashed-tx-001",
    "phase": "PREPARED",
    "operation_type": "UPDATE",
    "status": "IN_PROGRESS",
    "has_orig_lock": True,
    "has_orig_manifest": True,
    "orig_lock_sha256": hashlib.sha256(lock_bytes).hexdigest(),
    "orig_manifest_sha256": hashlib.sha256(man_bytes).hexdigest(),
    "backup_lock_sha256": hashlib.sha256(lock_bytes).hexdigest(),
    "backup_manifest_sha256": hashlib.sha256(man_bytes).hexdigest(),
    "targets": {{
        "lock_path": "standards.lock.json",
        "manifest_path": "engineering-manifest.yaml",
        "lock_bak": "standards.lock.json.bak",
        "manifest_bak": "engineering-manifest.yaml.bak",
    }}
}}
(dst / ".standards_sync_tx.json").write_text(json.dumps(journal), encoding="utf-8")
print("CHILD_READY", flush=True)
while True:
    time.sleep(1)
"""
            proc = subprocess.Popen([sys.executable, "-c", child_code], stdout=subprocess.PIPE, text=True)
            ready_line = proc.stdout.readline()
            self.assertEqual(ready_line.strip(), "CHILD_READY")

            proc.kill()
            proc.stdout.close()
            proc.wait()

            self.assertTrue((dst / ".standards_sync.lock").exists())

            rec_ok, rec_err = recover_interrupted_transaction(dst)
            self.assertTrue(rec_ok, f"Recovery failed: {rec_err}")

            res_lock = json.loads(lock_path.read_text(encoding="utf-8"))
            self.assertEqual(res_lock.get("version"), "2.11.0")
            self.assertFalse((dst / ".standards_sync_tx.json").exists())
            self.assertTrue((dst / ".standards_sync.lock").exists())
            # Persistent lock file exists and can immediately be acquired by a new transaction
            acq_ok, acq_err, fd = acquire_transaction_lock(dst, "test-tx-recovered")
            self.assertTrue(acq_ok, f"Failed to acquire lock: {acq_err}")
            self.assertIsNotNone(fd)
            release_transaction_lock(dst, fd)

    def test_g24_journal_path_traversal_targets_blocked(self) -> None:
        """P1-B: Fault injection for journal path traversal. Targets with '../' traversal
        are detected and blocked with CORRUPT_TRANSACTION_JOURNAL.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            outside_file = dst.parent / "escape.txt"
            outside_file.write_text("outside data", encoding="utf-8")
            try:
                journal = {
                    "tx_id": "malicious-tx-001",
                    "phase": "PREPARED",
                    "operation_type": "UPDATE",
                    "status": "IN_PROGRESS",
                    "has_orig_lock": True,
                    "has_orig_manifest": True,
                    "targets": {
                        "lock_path": "../escape.txt",
                        "manifest_path": "engineering-manifest.yaml",
                        "lock_bak": "../escape.txt",
                        "manifest_bak": "engineering-manifest.yaml.bak",
                    }
                }
                (dst / ".standards_sync_tx.json").write_text(json.dumps(journal), encoding="utf-8")
                det = detect_interrupted_transaction(dst)
                self.assertTrue(det.get("journal_corrupt"))
                rec_ok, rec_err = recover_interrupted_transaction(dst)
                self.assertFalse(rec_ok)
                self.assertIn("CORRUPT_TRANSACTION_JOURNAL", str(rec_err))
                self.assertIn("TARGET_TRAVERSAL", str(rec_err))
                self.assertEqual(outside_file.read_text(encoding="utf-8"), "outside data")
            finally:
                if outside_file.exists():
                    outside_file.unlink()

    def test_g25_journal_absolute_and_drive_path_targets_blocked(self) -> None:
        """P1-B: Fault injection for absolute, drive letter, and UNC paths in journal targets."""
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            bad_targets = [
                "/etc/passwd",
                "C:\\Windows\\system32\\cmd.exe",
                "\\\\server\\share\\file.txt",
            ]
            for bad in bad_targets:
                journal = {
                    "tx_id": "bad-target-tx",
                    "phase": "PREPARED",
                    "operation_type": "UPDATE",
                    "status": "IN_PROGRESS",
                    "has_orig_lock": True,
                    "has_orig_manifest": True,
                    "targets": {
                        "lock_path": bad,
                        "manifest_path": "engineering-manifest.yaml",
                        "lock_bak": "standards.lock.json.bak",
                        "manifest_bak": "engineering-manifest.yaml.bak",
                    }
                }
                (dst / ".standards_sync_tx.json").write_text(json.dumps(journal), encoding="utf-8")
                det = detect_interrupted_transaction(dst)
                self.assertTrue(det.get("journal_corrupt"))
                rec_ok, rec_err = recover_interrupted_transaction(dst)
                self.assertFalse(rec_ok)
                self.assertIn("CORRUPT_TRANSACTION_JOURNAL", str(rec_err))


    def test_g26_journal_internal_normal_files_blocked(self) -> None:
        """Section III-B: Journal path whitelist strictly allows only fixed target files
        (standards.lock.json, engineering-manifest.yaml, and their .bak backups).
        Internal normal files (e.g. README.md, docs/RELEASE-OPERATIONS.md, config files)
        or unknown target keys are blocked with CORRUPT_TRANSACTION_JOURNAL and left untouched.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            readme_file = dst / "README.md"
            readme_file.write_text("# Important Project README\nDo not overwrite!", encoding="utf-8")
            docs_dir = dst / "docs"
            docs_dir.mkdir(parents=True, exist_ok=True)
            doc_file = docs_dir / "RELEASE-OPERATIONS.md"
            doc_file.write_text("# Sensitive Release Ops", encoding="utf-8")

            bad_cases = [
                {"lock_path": "README.md"},
                {"manifest_path": "docs/RELEASE-OPERATIONS.md"},
                {"unknown_key": "standards.lock.json"},
                {"lock_path": "standards.lock.json", "manifest_path": "config.yaml"},
                {"lock_path": "standards.lock.json", "manifest_path": "engineering-manifest.yaml", "temp_lock": "arbitrary_temp.json"},
            ]
            for case in bad_cases:
                targets = {
                    "lock_path": "standards.lock.json",
                    "manifest_path": "engineering-manifest.yaml",
                    "lock_bak": "standards.lock.json.bak",
                    "manifest_bak": "engineering-manifest.yaml.bak",
                }
                targets.update(case)
                journal = {
                    "tx_id": "malicious-internal-tx",
                    "phase": "PREPARED",
                    "operation_type": "UPDATE",
                    "status": "IN_PROGRESS",
                    "has_orig_lock": True,
                    "has_orig_manifest": True,
                    "targets": targets,
                }
                (dst / ".standards_sync_tx.json").write_text(json.dumps(journal), encoding="utf-8")
                det = detect_interrupted_transaction(dst)
                self.assertTrue(det.get("journal_corrupt"), f"Expected journal_corrupt for {case}")
                rec_ok, rec_err = recover_interrupted_transaction(dst)
                self.assertFalse(rec_ok)
                self.assertIn("CORRUPT_TRANSACTION_JOURNAL", str(rec_err))
                self.assertEqual(readme_file.read_text(encoding="utf-8"), "# Important Project README\nDo not overwrite!")
                self.assertEqual(doc_file.read_text(encoding="utf-8"), "# Sensitive Release Ops")

    def test_g27_transaction_lock_multiprocess_concurrency_and_recovery(self) -> None:
        """Section III-A: Real multi-process concurrency, lock handoff, and crash recovery.
        Verifies:
        1. Lock release and immediate acquisition by another process without race window.
        2. Two processes consecutively executing transactions with persistent lock file.
        3. Stale metadata after abnormal termination is recovered and another process can execute.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            lock_path = dst / "standards.lock.json"
            lock_path.write_text(json.dumps({"version": "2.11.0", "digest": "init"}), encoding="utf-8")
            manifest_path = dst / "engineering-manifest.yaml"
            manifest_path.write_text("standards: {}\n", encoding="utf-8")

            # Part 1: Process 1 acquires lock, signals, waits for trigger, then releases.
            # Process 2 waits for trigger and immediately acquires lock.
            child_proc1 = f"""
import sys, time
from pathlib import Path
sys.path.insert(0, r"{ROOT}")
from tools.standards_sync.core import acquire_transaction_lock, release_transaction_lock

dst = Path(r"{dst}")
ok, err, fd = acquire_transaction_lock(dst, "tx-proc-1")
if not ok:
    print(f"PROC1_ERROR: {{err}}", flush=True)
    sys.exit(1)
print("PROC1_HOLDING", flush=True)
cmd = sys.stdin.readline().strip()
release_transaction_lock(dst, fd)
print("PROC1_RELEASED", flush=True)
"""
            child_proc2 = f"""
import sys, time
from pathlib import Path
sys.path.insert(0, r"{ROOT}")
from tools.standards_sync.core import acquire_transaction_lock, release_transaction_lock

dst = Path(r"{dst}")
cmd = sys.stdin.readline().strip()
ok, err, fd = acquire_transaction_lock(dst, "tx-proc-2")
if ok:
    print("PROC2_ACQUIRED", flush=True)
    release_transaction_lock(dst, fd)
    print("PROC2_RELEASED", flush=True)
else:
    print(f"PROC2_FAILED: {{err}}", flush=True)
    sys.exit(2)
"""
            p1 = subprocess.Popen([sys.executable, "-c", child_proc1], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            line1 = p1.stdout.readline().strip()
            self.assertEqual(line1, "PROC1_HOLDING")

            p2 = subprocess.Popen([sys.executable, "-c", child_proc2], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            # Release p1 and trigger p2 simultaneously
            p1.stdin.write("RELEASE\n")
            p1.stdin.flush()
            p2.stdin.write("ACQUIRE\n")
            p2.stdin.flush()

            out2 = p2.stdout.readline().strip()
            self.assertEqual(out2, "PROC2_ACQUIRED")
            rel1 = p1.stdout.readline().strip()
            self.assertEqual(rel1, "PROC1_RELEASED")
            rel2 = p2.stdout.readline().strip()
            self.assertEqual(rel2, "PROC2_RELEASED")
            p1.wait(timeout=5)
            p2.wait(timeout=5)
            p1.stdin.close()
            p1.stdout.close()
            p2.stdin.close()
            p2.stdout.close()
            self.assertEqual(p1.returncode, 0)
            self.assertEqual(p2.returncode, 0)
            self.assertTrue((dst / ".standards_sync.lock").exists())

            # Part 2: Two processes executing consecutive transactions
            step_code = f"""
import sys, json
from pathlib import Path
sys.path.insert(0, r"{ROOT}")
from tools.standards_sync.core import acquire_transaction_lock, release_transaction_lock

dst = Path(r"{dst}")
tx_name = sys.argv[1]
val = sys.argv[2]
ok, err, fd = acquire_transaction_lock(dst, tx_name)
if not ok:
    print(f"FAILED: {{err}}", flush=True)
    sys.exit(3)
lp = dst / "standards.lock.json"
data = json.loads(lp.read_text(encoding="utf-8"))
data["version"] = val
lp.write_text(json.dumps(data), encoding="utf-8")
release_transaction_lock(dst, fd)
print("SUCCESS", flush=True)
"""
            res_c1 = subprocess.run([sys.executable, "-c", step_code, "tx-c1", "2.12.0"], capture_output=True, text=True)
            self.assertEqual(res_c1.returncode, 0)
            self.assertIn("SUCCESS", res_c1.stdout)
            self.assertEqual(json.loads(lock_path.read_text(encoding="utf-8")).get("version"), "2.12.0")

            res_c2 = subprocess.run([sys.executable, "-c", step_code, "tx-c2", "3.0.0"], capture_output=True, text=True)
            self.assertEqual(res_c2.returncode, 0)
            self.assertIn("SUCCESS", res_c2.stdout)
            self.assertEqual(json.loads(lock_path.read_text(encoding="utf-8")).get("version"), "3.0.0")

            # Part 3: Abnormal termination & recovery, then re-execution
            crash_code = f"""
import sys, json, time, hashlib
from pathlib import Path
sys.path.insert(0, r"{ROOT}")
from tools.standards_sync.core import acquire_transaction_lock

dst = Path(r"{dst}")
ok, err, fd = acquire_transaction_lock(dst, "tx-crashed")
if not ok:
    sys.exit(4)
lock_bytes = (dst / "standards.lock.json").read_bytes()
(dst / "standards.lock.json.bak").write_bytes(lock_bytes)
(dst / "standards.lock.json").write_text(json.dumps({{"version": "damaged"}}), encoding="utf-8")
journal = {{
    "tx_id": "tx-crashed",
    "phase": "PREPARED",
    "operation_type": "UPDATE",
    "status": "IN_PROGRESS",
    "has_orig_lock": True,
    "has_orig_manifest": False,
    "orig_lock_sha256": hashlib.sha256(lock_bytes).hexdigest(),
    "backup_lock_sha256": hashlib.sha256(lock_bytes).hexdigest(),
    "targets": {{
        "lock_path": "standards.lock.json",
        "lock_bak": "standards.lock.json.bak",
    }}
}}
(dst / ".standards_sync_tx.json").write_text(json.dumps(journal), encoding="utf-8")
print("CRASH_READY", flush=True)
while True:
    time.sleep(0.5)
"""
            p_crash = subprocess.Popen([sys.executable, "-c", crash_code], stdout=subprocess.PIPE, text=True)
            ready = p_crash.stdout.readline().strip()
            self.assertEqual(ready, "CRASH_READY")
            p_crash.kill()
            p_crash.stdout.close()
            p_crash.wait()

            # Recovery
            rec_ok, rec_err = recover_interrupted_transaction(dst)
            self.assertTrue(rec_ok, f"Recovery failed: {rec_err}")
            self.assertEqual(json.loads(lock_path.read_text(encoding="utf-8")).get("version"), "3.0.0")

            # Post-recovery transaction execution
            res_c3 = subprocess.run([sys.executable, "-c", step_code, "tx-c3", "3.0.1"], capture_output=True, text=True)
            self.assertEqual(res_c3.returncode, 0)
            self.assertIn("SUCCESS", res_c3.stdout)
            self.assertEqual(json.loads(lock_path.read_text(encoding="utf-8")).get("version"), "3.0.1")

    def test_g28_journal_internal_symlink_to_readme_blocked(self) -> None:
        """Negative test: Journal target pointing via project-internal symlink to README.md is rejected.
        Journal path validation rejects all symbolic links to prevent tampering with regular project files.
        """
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            readme_file = dst / "README.md"
            readme_file.write_text("# Sensitive Project README\nDo not overwrite!", encoding="utf-8")
            lock_symlink = dst / "standards.lock.json"

            created_symlink = False
            try:
                lock_symlink.symlink_to(readme_file)
                created_symlink = True
            except OSError:
                # Platform lacks symlink creation privilege (e.g. unprivileged Windows)
                pass

            journal = {
                "tx_id": "malicious-symlink-tx",
                "phase": "PREPARED",
                "operation_type": "UPDATE",
                "status": "IN_PROGRESS",
                "has_orig_lock": True,
                "has_orig_manifest": True,
                "targets": {
                    "lock_path": "standards.lock.json",
                    "manifest_path": "engineering-manifest.yaml",
                    "lock_bak": "standards.lock.json.bak",
                    "manifest_bak": "engineering-manifest.yaml.bak",
                },
            }
            (dst / ".standards_sync_tx.json").write_text(json.dumps(journal), encoding="utf-8")

            if created_symlink:
                ok, path, err = _validate_journal_target(dst, "standards.lock.json", target_key="lock_path", tx_id="malicious-symlink-tx")
                self.assertFalse(ok)
                self.assertIn("TARGET_SYMLINK_PROHIBITED", str(err))

                det = detect_interrupted_transaction(dst)
                self.assertTrue(det.get("journal_corrupt"))
                rec_ok, rec_err = recover_interrupted_transaction(dst)
                self.assertFalse(rec_ok)
                self.assertIn("CORRUPT_TRANSACTION_JOURNAL", str(rec_err))
                self.assertIn("TARGET_SYMLINK_PROHIBITED", str(rec_err))
                self.assertEqual(readme_file.read_text(encoding="utf-8"), "# Sensitive Project README\nDo not overwrite!")
            else:
                orig_is_symlink = Path.is_symlink

                def fake_is_symlink(self_path: Path) -> bool:
                    if self_path.name == "standards.lock.json":
                        return True
                    return orig_is_symlink(self_path)

                with patch.object(Path, "is_symlink", fake_is_symlink):
                    ok, path, err = _validate_journal_target(dst, "standards.lock.json", target_key="lock_path", tx_id="malicious-symlink-tx")
                    self.assertFalse(ok)
                    self.assertIn("TARGET_SYMLINK_PROHIBITED", str(err))

                    det = detect_interrupted_transaction(dst)
                    self.assertTrue(det.get("journal_corrupt"))
                    rec_ok, rec_err = recover_interrupted_transaction(dst)
                    self.assertFalse(rec_ok)
                    self.assertIn("CORRUPT_TRANSACTION_JOURNAL", str(rec_err))
                    self.assertIn("TARGET_SYMLINK_PROHIBITED", str(rec_err))
                    self.assertEqual(readme_file.read_text(encoding="utf-8"), "# Sensitive Project README\nDo not overwrite!")

            # Also test bak target symlink pointing to README.md
            bak_symlink = dst / "standards.lock.json.bak"
            created_bak_symlink = False
            try:
                bak_symlink.symlink_to(readme_file)
                created_bak_symlink = True
            except OSError:
                pass

            if created_bak_symlink:
                ok, path, err = _validate_journal_target(dst, "standards.lock.json.bak", target_key="lock_bak", tx_id="malicious-symlink-tx")
                self.assertFalse(ok)
                self.assertIn("TARGET_SYMLINK_PROHIBITED", str(err))
            else:
                with patch.object(Path, "is_symlink", return_value=True):
                    ok, path, err = _validate_journal_target(dst, "standards.lock.json.bak", target_key="lock_bak", tx_id="malicious-symlink-tx")
                    self.assertFalse(ok)
                    self.assertIn("TARGET_SYMLINK_PROHIBITED", str(err))


class ReleaseEvidenceVersioningTests(unittest.TestCase):
    """R2: Dynamic VERSION-based release evidence resolution, previous-release fallback, and patch-release schema compatibility."""

    def _base_patch_evidence(self) -> Dict[str, Any]:
        return {
            "repository": "xiefeifeihu/AI-Engineering-Standards",
            "version": "3.0.1",
            "task_id": "Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
            "pr_number": 13,
            "pr_status": "MERGED",
            "pr_merged": True,
            "pr_merged_by": "xiefeifeihu",
            "main_head": "a" * 40,
            "candidate_commit": "b" * 40,
            "snapshot_commit": "b" * 40,
            "last_verified_ci_commit": "a" * 40,
            "push_run_id": "123456",
            "push_head_branch": "main",
            "pr_run_id": "123455",
            "main_ci_run_id": "123456",
            "ci_status": "PASS",
            "test_count": 320,
            "test_failed": 0,
            "test_skipped": 0,
            "windows_status": "PASS",
            "ubuntu_status": "PASS",
            "release_tag": "v3.0.1",
            "tag_object_sha": "c" * 40,
            "peeled_commit": "a" * 40,
            "tag_publish_status": "PASS",
            "old_tag_deleted": False,
            "release_flow_status": "RELEASED",
            "observed_at": "2026-11-18T08:00:00Z",
        }

    def test_version_resolution_and_candidate_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "schemas").mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / "schemas" / "release-evidence.schema.json", root / "schemas" / "release-evidence.schema.json")
            rev_dir = root / "docs" / "release-evidence"
            rev_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / "docs" / "release-evidence" / "v3.0.0-reissue.json", rev_dir / "v3.0.0-reissue.json")

            # Initialize real temporary Git repo with real Annotated Tags (F15 production fail-closed check)
            subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
            (root / "VERSION").write_text("3.0.0\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "VERSION"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "v3.0.0"], check=True)
            c300 = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
            subprocess.run(["git", "-C", str(root), "tag", "-a", "v3.0.0", "-m", "v3.0.0"], check=True)
            t300 = subprocess.check_output(["git", "-C", str(root), "rev-parse", "refs/tags/v3.0.0"], text=True).strip()

            std019_ev = json.loads((ROOT / "docs" / "release-evidence" / "std019-final-release.json").read_text(encoding="utf-8"))
            std019_ev["tag_object_sha"] = t300
            std019_ev["peeled_commit"] = c300
            std019_ev["main_head"] = c300
            (rev_dir / "std019-final-release.json").write_text(json.dumps(std019_ev, indent=2), encoding="utf-8")

            # Candidate VERSION=3.0.1 without v3.0.1.json -> safe fallback to verified official v3.0.0 evidence
            (root / "VERSION").write_text("3.0.1\n", encoding="utf-8")
            resolved_cand = resolve_release_evidence_path(root)
            self.assertEqual(resolved_cand.name, "std019-final-release.json")

            # Once v3.0.1 is released and tagged in Git -> default MUST resolve to v3.0.1.json
            subprocess.run(["git", "-C", str(root), "add", "VERSION"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "v3.0.1"], check=True)
            c301 = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
            subprocess.run(["git", "-C", str(root), "tag", "-a", "v3.0.1", "-m", "v3.0.1"], check=True)
            t301 = subprocess.check_output(["git", "-C", str(root), "rev-parse", "refs/tags/v3.0.1"], text=True).strip()

            patch_ev = dict(self._base_patch_evidence(), tag_object_sha=t301, peeled_commit=c301, main_head=c301)
            (rev_dir / "v3.0.1.json").write_text(json.dumps(patch_ev, indent=2), encoding="utf-8")
            resolved_rel = resolve_release_evidence_path(root)
            self.assertEqual(resolved_rel.name, "v3.0.1.json")

            # VERSION=3.0.2 candidate without v3.0.2.json -> falls back to latest verified official v3.0.1.json
            (root / "VERSION").write_text("3.0.2\n", encoding="utf-8")
            resolved_next = resolve_release_evidence_path(root)
            self.assertEqual(resolved_next.name, "v3.0.1.json")

    def test_patch_release_schema_allows_non_reissue_and_blocks_fake_zero_shas(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "schemas").mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / "schemas" / "release-evidence.schema.json", root / "schemas" / "release-evidence.schema.json")
            rev_dir = root / "docs" / "release-evidence"
            rev_dir.mkdir(parents=True, exist_ok=True)

            # Valid patch evidence with old_tag_deleted=False and omitted old_tag_* SHAs
            ev_path = rev_dir / "v3.0.1.json"
            ev = self._base_patch_evidence()
            ev_path.write_text(json.dumps(ev, indent=2), encoding="utf-8")
            ok, errs, loaded = load_release_evidence(root, ev_path)
            self.assertTrue(ok, errs)
            assert loaded is not None

            # Zero dummy SHA rejected
            ev_zero = dict(ev, old_tag_object="0" * 40, old_tag_bundle_sha256="0" * 64)
            ev_path.write_text(json.dumps(ev_zero, indent=2), encoding="utf-8")
            ok_z, errs_z, _ = load_release_evidence(root, ev_path)
            self.assertFalse(ok_z)
            self.assertTrue(errs_z)

            # old_tag_deleted=True without old_tag_object/bundle rejected
            ev_reissue_missing = dict(ev, old_tag_deleted=True)
            ev_path.write_text(json.dumps(ev_reissue_missing, indent=2), encoding="utf-8")
            ok_r, errs_r, _ = load_release_evidence(root, ev_path)
            self.assertFalse(ok_r)
            self.assertTrue(errs_r)


class CandidatePrIdentityAndReleaseFallbackTests(unittest.TestCase):
    """Std-020 PR #13 Independent Review Remediation Tests (A-F Baseline, G-L Release Evidence)."""

    @staticmethod
    def _make_release_evidence(
        version: str = "3.0.1",
        flow_status: str = "RELEASED",
        tag_object_sha: str = "c" * 40,
        peeled_commit: str = "a" * 40,
        tag_publish_status: str = "PASS",
    ) -> dict:
        ev = {
            "repository": "xiefeifeihu/AI-Engineering-Standards",
            "version": version,
            "task_id": "Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
            "pr_number": 13,
            "pr_status": "MERGED" if flow_status == "RELEASED" else "DRAFT",
            "pr_merged": flow_status == "RELEASED",
            "pr_merged_by": "xiefeifeihu",
            "main_head": peeled_commit,
            "candidate_commit": "b" * 40,
            "snapshot_commit": peeled_commit,
            "last_verified_ci_commit": peeled_commit,
            "push_run_id": "44299999991",
            "main_ci_run_id": "44299999991",
            "push_head_branch": "main" if flow_status == "RELEASED" else "release/std-020-v3.0.1",
            "pr_run_id": "44299999992",
            "ci_status": "PASS",
            "test_count": 290,
            "test_failed": 0,
            "test_skipped": 0,
            "windows_status": "PASS",
            "ubuntu_status": "PASS",
            "release_tag": f"v{version}",
            "tag_object_sha": tag_object_sha,
            "peeled_commit": peeled_commit,
            "tag_publish_status": tag_publish_status,
            "old_tag_deleted": False,
            "release_flow_status": flow_status,
            "observed_at": "2026-11-19T00:00:00Z",
        }
        return ev

    # --- Baseline Tests (A-F) ---

    def test_a_historical_merged_never_overrides_current_draft_pr13(self) -> None:
        """A: Historical std019 pr_status=MERGED must NOT overwrite current PR #13 DRAFT."""
        cand_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD^"], text=True).strip()
        head_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        ok, errs, payload, md = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="DRAFT",
            candidate_pr_head=head_sha,
            candidate_pr_base="main",
            push_run_id="44442713519",
            pr_run_id="44442719904",
            ci_status="PASS",
            test_count=331,
            final_evidence_path="docs/release-evidence/std019-final-release.json",
        )
        self.assertTrue(ok, f"Unexpected failure: {errs}")
        assert payload is not None and md is not None

        cand_meta = payload["recent_ci_facts"]["details"]["candidate_pr"]
        self.assertEqual(cand_meta["candidate_pr_number"], 13)
        self.assertEqual(cand_meta["candidate_pr_status"], "DRAFT")
        self.assertEqual(cand_meta["pr_state"], "OPEN")
        self.assertTrue(cand_meta["pr_draft"])
        self.assertEqual(cand_meta["release_status"], "CANDIDATE")
        self.assertNotIn("candidate_pr_head", cand_meta)

        sec19, sec_errs = extract_scope_content(md, "CURRENT_CANDIDATE_PR")
        self.assertEqual(sec_errs, [])
        self.assertIn("`13`", sec19)
        self.assertIn("`DRAFT`", sec19)
        self.assertIn("`OPEN`", sec19)
        self.assertIn("`true`", sec19)
        self.assertIn("`CANDIDATE`", sec19)
        self.assertNotIn("candidate_pr_head", sec19)
        self.assertNotIn("MERGED", sec19)
        self.assertNotIn("已合入", sec19)

        # Also verify legacy pr_number=13, pr_status="DRAFT" does NOT fall back to historical MERGED
        ok_leg, errs_leg, payload_leg, md_leg = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            pr_number=13,
            pr_status="DRAFT",
            final_evidence_path="docs/release-evidence/std019-final-release.json",
        )
        self.assertTrue(ok_leg, f"Legacy DRAFT failed: {errs_leg}")
        assert payload_leg is not None and md_leg is not None
        self.assertEqual(payload_leg["recent_ci_facts"]["details"]["candidate_pr"]["candidate_pr_status"], "DRAFT")
        self.assertEqual(payload_leg["recent_ci_facts"]["details"]["candidate_pr"]["pr_state"], "OPEN")
        self.assertTrue(payload_leg["recent_ci_facts"]["details"]["candidate_pr"]["pr_draft"])

    def test_b_historical_merge_commit_never_used_as_current_pr_merge_commit(self) -> None:
        """B: Historical PR #9 / PR #10 merge commits must never appear as current PR merge commit."""
        cand_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD^"], text=True).strip()
        head_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        hist_pr10_merge = "8b223019c254e0edeb94576b94af46c1e48b0316"
        hist_pr9_merge = "3cd42b69049b148bceea1324d4f8212393cb96df"

        # 1. Unmerged PR #13 has no merge commit and never contains historical merge commits in Section 19
        ok, errs, payload, md = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="OPEN",
            candidate_pr_draft=False,
            final_evidence_path="docs/release-evidence/std019-final-release.json",
        )
        self.assertTrue(ok, errs)
        assert payload is not None and md is not None
        self.assertNotIn("merge_commit_sha", payload["recent_ci_facts"]["details"]["candidate_pr"])
        sec19, _ = extract_scope_content(md, "CURRENT_CANDIDATE_PR")
        self.assertNotIn(hist_pr10_merge, sec19)
        self.assertNotIn(hist_pr9_merge, sec19)

        # 2. Attempting to supply historical PR #10 or PR #9 merge commit as current PR #13 merge_commit_sha MUST BLOCK
        for hist_sha in (hist_pr10_merge, hist_pr9_merge):
            fake_event = {
                "number": 13,
                "merged": True,
                "merged_by": {"login": "xiefeifeihu"},
                "base": {"ref": "main"},
                "head": {"sha": head_sha},
                "merge_commit_sha": hist_sha,
            }
            ok_bad, errs_bad, _, _ = build_engineering_baseline(
                project_root=ROOT,
                standards_root=ROOT,
                observed_at="2026-11-19T01:00:00Z",
                source_commit_override=PROJECT_SOURCE_COMMIT,
                candidate_commit_override=cand_sha,
                candidate_pr_number=13,
                candidate_pr_status="MERGED",
                candidate_pr_head=head_sha,
                candidate_pr_base="main",
                candidate_pr_merge_event=fake_event,
                final_evidence_path="docs/release-evidence/std019-final-release.json",
            )
            self.assertFalse(ok_bad, f"Historical merge commit {hist_sha} should have been rejected")
            self.assertTrue(
                any("CANDIDATE_PR_HISTORICAL_MERGE_COMMIT_POLLUTION" in e for e in errs_bad),
                f"Expected historical merge pollution error, got: {errs_bad}",
            )

    def test_c_candidate_commit_ancestry_verified_and_non_ancestor_blocks(self) -> None:
        """C (F13): candidate_commit as ancestor of PR HEAD passes even when SHAs differ; non-ancestor MUST BLOCK."""
        cand_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD^"], text=True).strip()
        head_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        self.assertNotEqual(cand_sha, head_sha)

        # 1. candidate_commit (parent) is an ancestor of PR HEAD (child) -> PASS without self-reference loop
        ok_anc, errs_anc, _, _ = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="OPEN",
            candidate_pr_head=head_sha,
            candidate_pr_base="main",
        )
        self.assertTrue(ok_anc, f"Ancestor candidate_commit must PASS even when PR HEAD moved ahead: {errs_anc}")

        # 2. candidate_commit is NOT an ancestor of PR HEAD (reversed: child as candidate, parent as PR HEAD) -> BLOCK
        ok_non_anc, errs_non_anc, _, _ = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=head_sha,
            candidate_pr_number=13,
            candidate_pr_status="OPEN",
            candidate_pr_head=cand_sha,
            candidate_pr_base="main",
        )
        self.assertFalse(ok_non_anc)
        self.assertTrue(any("CANDIDATE_COMMIT_NOT_ANCESTOR_OF_PR_HEAD" in e for e in errs_non_anc), f"Got: {errs_non_anc}")

        # 3. verify_current_candidate_pr_facts also catches non-ancestor PR HEAD
        ok_good, errs_good, _, md_good = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=head_sha,
            candidate_pr_number=13,
            candidate_pr_status="OPEN",
            candidate_pr_base="main",
        )
        self.assertTrue(ok_good, errs_good)
        assert md_good is not None
        v_errs = verify_current_candidate_pr_facts(
            md_good,
            version_str="3.0.1",
            project_root=ROOT,
            expected_facts={"candidate_pr_head": cand_sha},
        )
        self.assertTrue(any("CANDIDATE_COMMIT_NOT_ANCESTOR_OF_PR_HEAD" in e for e in v_errs), f"Got: {v_errs}")

    def test_d_candidate_pr_base_not_main_blocks(self) -> None:
        """D: PR #13 candidate_pr_base != 'main' MUST BLOCK both build and verify-only."""
        cand_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD^"], text=True).strip()
        head_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        ok, errs, _, _ = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="DRAFT",
            candidate_pr_head=head_sha,
            candidate_pr_base="develop",
        )
        self.assertFalse(ok)
        self.assertTrue(any("CANDIDATE_PR_BASE_NOT_MAIN" in e for e in errs), f"Got: {errs}")

        # verify_current_candidate_pr_facts also catches tampered base != main
        ok_good, _, _, md_good = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="DRAFT",
            candidate_pr_head=head_sha,
            candidate_pr_base="main",
        )
        self.assertTrue(ok_good)
        assert md_good is not None
        tampered = md_good.replace(
            "- **当前候选 PR Base (`candidate_pr_base`)**：`main`",
            "- **当前候选 PR Base (`candidate_pr_base`)**：`release/other`",
        )
        v_errs = verify_current_candidate_pr_facts(tampered, version_str="3.0.1", project_root=ROOT)
        self.assertTrue(any("CANDIDATE_PR_BASE_NOT_MAIN" in e for e in v_errs), f"Got: {v_errs}")

    def test_e_merged_only_allowed_with_verified_owner_merge_event(self) -> None:
        """E: PR #13 MERGED is blocked without real Owner merge event, and allowed only when fully verified."""
        cand_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD^"], text=True).strip()
        head_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        merge_sha = "7" * 40

        # 1. Missing merge event -> BLOCK
        ok_no_ev, errs_no_ev, _, _ = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="MERGED",
            candidate_pr_head=head_sha,
            candidate_pr_base="main",
        )
        self.assertFalse(ok_no_ev)
        self.assertTrue(any("CANDIDATE_PR_MERGE_NOT_VERIFIED" in e for e in errs_no_ev), f"Got: {errs_no_ev}")

        # 2. Non-owner merger -> BLOCK
        bad_owner_ev = {
            "number": 13,
            "merged": True,
            "merged_by": {"login": "coding-agent-bot"},
            "base": {"ref": "main", "repo": {"full_name": "xiefeifeihu/AI-Engineering-Standards"}},
            "head": {"sha": head_sha},
            "merge_commit_sha": merge_sha,
        }
        ok_bad_owner, errs_bad_owner, _, _ = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="MERGED",
            candidate_pr_head=head_sha,
            candidate_pr_base="main",
            candidate_pr_merge_event=bad_owner_ev,
        )
        self.assertFalse(ok_bad_owner)
        self.assertTrue(any("CANDIDATE_PR_MERGED_BY_UNAUTHORIZED" in e for e in errs_bad_owner), f"Got: {errs_bad_owner}")

        # 3. Unmerged event (merged=False) -> BLOCK
        unmerged_ev = dict(bad_owner_ev, merged=False, merged_by={"login": "xiefeifeihu"})
        ok_unm, errs_unm, _, _ = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="MERGED",
            candidate_pr_head=head_sha,
            candidate_pr_base="main",
            candidate_pr_merge_event=unmerged_ev,
        )
        self.assertFalse(ok_unm)
        self.assertTrue(any("CANDIDATE_PR_NOT_MERGED" in e for e in errs_unm), f"Got: {errs_unm}")

        # 4. Valid Owner merge event -> PASS & records MERGED + merge_commit_sha + merged_by
        valid_ev = {
            "number": 13,
            "merged": True,
            "merged_by": {"login": "xiefeifeihu"},
            "base": {"ref": "main", "repo": {"full_name": "xiefeifeihu/AI-Engineering-Standards"}},
            "head": {"sha": head_sha},
            "merge_commit_sha": merge_sha,
        }
        ok_valid, errs_valid, payload_valid, md_valid = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="MERGED",
            candidate_pr_head=head_sha,
            candidate_pr_base="main",
            candidate_pr_merge_event=valid_ev,
        )
        self.assertTrue(ok_valid, f"Valid owner merge event should PASS: {errs_valid}")
        assert payload_valid is not None and md_valid is not None
        cand_meta = payload_valid["recent_ci_facts"]["details"]["candidate_pr"]
        self.assertEqual(cand_meta["candidate_pr_status"], "MERGED")
        self.assertEqual(cand_meta["pr_state"], "MERGED")
        self.assertFalse(cand_meta["pr_draft"])
        self.assertEqual(cand_meta["merge_commit_sha"], merge_sha)
        self.assertEqual(cand_meta["merged_by"], "xiefeifeihu")
        sec19, _ = extract_scope_content(md_valid, "CURRENT_CANDIDATE_PR")
        self.assertIn(merge_sha, sec19)
        self.assertIn("`xiefeifeihu`", sec19)

    def test_f_no_hardcoded_pr9_pr10_pollution_and_historical_scopes_preserved(self) -> None:
        """F: No hardcoded PR #9 / PR #10 pollutes current facts; no self-referencing PR HEAD; historical scopes preserved."""
        cand_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD^"], text=True).strip()
        ok, errs, payload, md = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="DRAFT",
            push_run_id="44442713519",
            pr_run_id="44442719904",
            ci_status="PASS",
            test_count=331,
        )
        self.assertTrue(ok, errs)
        assert payload is not None and md is not None

        # 1. Section 19 has NO PR #9 / PR #10 and NO static self-referencing candidate_pr_head
        sec19, sec19_errs = extract_scope_content(md, "CURRENT_CANDIDATE_PR")
        self.assertEqual(sec19_errs, [])
        self.assertNotRegex(sec19, r"PR\s*#(9|10)\b")
        self.assertNotIn("candidate_pr_head", sec19)
        self.assertIn("PR #13", sec19)

        # 2. Section 9 summary line has NO PR #9 / PR #10 and dynamically binds PR #13
        sec9_summary = payload["recent_ci_facts"]["summary"]
        self.assertNotRegex(sec9_summary, r"PR\s*#(9|10)\b")
        self.assertIn("PR #13", sec9_summary)

        # 3. Default call with NO pr_number does NOT default to PR #9
        ok_def, errs_def, payload_def, md_def = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
        )
        self.assertTrue(ok_def, errs_def)
        assert payload_def is not None and md_def is not None
        self.assertIsNone(payload_def["recent_ci_facts"]["details"]["candidate_pr"]["candidate_pr_number"])
        sec19_def, _ = extract_scope_content(md_def, "CURRENT_CANDIDATE_PR")
        self.assertNotRegex(sec19_def, r"PR\s*#(9|10)\b")

        # 4. Historical scopes PR9, STD018, STD019 are strictly preserved
        for hist_scope in ("PR9_HISTORICAL_RELEASE_EVIDENCE", "STD018_CURRENT_SNAPSHOT", "STD019_FINAL_RELEASE"):
            _, h_errs = extract_scope_content(md, hist_scope)
            self.assertEqual(h_errs, [], f"Historical scope {hist_scope} missing")

        # 5. verify_current_candidate_pr_facts catches injected PR #9 or wrong expected PR number
        polluted_md = md.replace("- **当前候选 PR 编号 (`candidate_pr_number`)**：`13`", "- **当前候选 PR 编号 (`candidate_pr_number`)**：`9`")
        p_errs = verify_current_candidate_pr_facts(polluted_md, version_str="3.0.1", project_root=ROOT)
        self.assertTrue(any("CANDIDATE_PR_HISTORICAL_NUMBER_POLLUTION" in e for e in p_errs), f"Got: {p_errs}")

        mismatch_errs = verify_current_candidate_pr_facts(
            md,
            version_str="3.0.1",
            project_root=ROOT,
            expected_facts={"candidate_pr_number": 99},
        )
        self.assertTrue(any("CANDIDATE_PR_EXPECTED_FIELD_MISMATCH" in e for e in mismatch_errs), f"Got: {mismatch_errs}")

    # --- Release Evidence Fallback Tests (G-L) with Real Git Repo + Annotated Tags ---

    def _setup_rev_dir(self, tmpdir: str) -> tuple[Path, Path, str, str]:
        root = Path(tmpdir)
        (root / "schemas").mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "schemas" / "release-evidence.schema.json", root / "schemas" / "release-evidence.schema.json")
        rev_dir = root / "docs" / "release-evidence"
        rev_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "docs" / "release-evidence" / "v3.0.0-reissue.json", rev_dir / "v3.0.0-reissue.json")

        # Initialize real temp Git repo with real Annotated v3.0.0 tag so F15 production validation is exercised
        subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(root), "config", "user.email", "test@example.com"], check=True)
        subprocess.run(["git", "-C", str(root), "config", "user.name", "Test"], check=True)
        (root / "README.md").write_text("v3.0.0\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(root), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "v3.0.0"], check=True)
        c300 = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
        subprocess.run(["git", "-C", str(root), "tag", "-a", "v3.0.0", "-m", "v3.0.0"], check=True)
        t300 = subprocess.check_output(["git", "-C", str(root), "rev-parse", "refs/tags/v3.0.0"], text=True).strip()

        std019_ev = json.loads((ROOT / "docs" / "release-evidence" / "std019-final-release.json").read_text(encoding="utf-8"))
        std019_ev["tag_object_sha"] = t300
        std019_ev["peeled_commit"] = c300
        std019_ev["main_head"] = c300
        (rev_dir / "std019-final-release.json").write_text(json.dumps(std019_ev, indent=2), encoding="utf-8")

        (root / "README.md").write_text("v3.0.1\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(root), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "v3.0.1"], check=True)
        c301 = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
        subprocess.run(["git", "-C", str(root), "tag", "-a", "v3.0.1", "-m", "v3.0.1"], check=True)
        t301 = subprocess.check_output(["git", "-C", str(root), "rev-parse", "refs/tags/v3.0.1"], text=True).strip()
        return root, rev_dir, t301, c301

    def test_g_released_301_is_valid_fallback_for_302(self) -> None:
        """G: Verified 3.0.1 RELEASED evidence with matching Git annotated tag is selected as fallback when VERSION=3.0.2."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root, rev_dir, t301, c301 = self._setup_rev_dir(tmpdir)
            (rev_dir / "v3.0.1.json").write_text(
                json.dumps(self._make_release_evidence("3.0.1", "RELEASED", tag_object_sha=t301, peeled_commit=c301), indent=2),
                encoding="utf-8",
            )
            (root / "VERSION").write_text("3.0.2\n", encoding="utf-8")
            resolved = resolve_release_evidence_path(root)
            self.assertEqual(resolved.name, "v3.0.1.json")
            fb = _find_latest_official_fallback(rev_dir, max_version="3.0.2", project_root=root)
            self.assertIsNotNone(fb)
            assert fb is not None
            self.assertEqual(fb.name, "v3.0.1.json")

    def test_h_candidate_and_in_progress_301_not_selected_as_302_fallback(self) -> None:
        """H: 3.0.1 CANDIDATE / IN_PROGRESS must NOT be selected as 3.0.2 fallback (falls back to v3.0.0)."""
        for non_released in ("CANDIDATE", "IN_PROGRESS"):
            with tempfile.TemporaryDirectory() as tmpdir:
                root, rev_dir, t301, c301 = self._setup_rev_dir(tmpdir)
                (rev_dir / "v3.0.1.json").write_text(
                    json.dumps(self._make_release_evidence("3.0.1", non_released, tag_object_sha=t301, peeled_commit=c301), indent=2),
                    encoding="utf-8",
                )
                (root / "VERSION").write_text("3.0.2\n", encoding="utf-8")
                resolved = resolve_release_evidence_path(root)
                self.assertEqual(
                    resolved.name,
                    "std019-final-release.json",
                    f"{non_released} v3.0.1.json must NOT be chosen as fallback",
                )

    def test_i_blocked_301_not_selected_as_fallback(self) -> None:
        """I: 3.0.1 BLOCKED must NOT be selected as fallback (falls back to v3.0.0)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root, rev_dir, t301, c301 = self._setup_rev_dir(tmpdir)
            (rev_dir / "v3.0.1.json").write_text(
                json.dumps(self._make_release_evidence("3.0.1", "BLOCKED", tag_object_sha=t301, peeled_commit=c301), indent=2),
                encoding="utf-8",
            )
            (root / "VERSION").write_text("3.0.2\n", encoding="utf-8")
            resolved = resolve_release_evidence_path(root)
            self.assertEqual(resolved.name, "std019-final-release.json")

    def test_j_corrupt_schema_invalid_or_version_mismatched_file_not_selected_as_fallback(self) -> None:
        """J: Corrupt JSON, schema-invalid JSON, and filename/version mismatch must NOT be selected as fallback."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root, rev_dir, t301, c301 = self._setup_rev_dir(tmpdir)
            (root / "VERSION").write_text("3.0.2\n", encoding="utf-8")

            # 1. Corrupt JSON
            (rev_dir / "v3.0.1.json").write_text("{corrupt_json: [", encoding="utf-8")
            self.assertEqual(resolve_release_evidence_path(root).name, "std019-final-release.json")

            # 2. Schema-invalid JSON (missing required fields)
            (rev_dir / "v3.0.1.json").write_text(
                json.dumps({"version": "3.0.1", "release_flow_status": "RELEASED"}),
                encoding="utf-8",
            )
            self.assertEqual(resolve_release_evidence_path(root).name, "std019-final-release.json")

            # 3. Filename says v3.0.1.json but inner version says 3.0.0
            mismatched = self._make_release_evidence("3.0.0", "RELEASED", tag_object_sha=t301, peeled_commit=c301)
            (rev_dir / "v3.0.1.json").write_text(json.dumps(mismatched), encoding="utf-8")
            self.assertEqual(resolve_release_evidence_path(root).name, "std019-final-release.json")

            # 4. If NO valid RELEASED file exists at all, resolve returns non-existent path (never corrupt file)
            (rev_dir / "std019-final-release.json").unlink()
            (rev_dir / "v3.0.1.json").write_text("{broken", encoding="utf-8")
            resolved_none = resolve_release_evidence_path(root)
            self.assertFalse(resolved_none.exists())

    def test_k_tag_object_mismatch_rejected_as_official_evidence(self) -> None:
        """K: Lightweight tag, zero SHA, non-PASS publish status, or local Git tag object mismatch must be rejected."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root, rev_dir, real_tag_obj, real_commit = self._setup_rev_dir(tmpdir)
            (root / "VERSION").write_text("3.0.2\n", encoding="utf-8")

            # 1. Lightweight tag in evidence (tag_object_sha == peeled_commit)
            ev_lw = self._make_release_evidence("3.0.1", "RELEASED", tag_object_sha=real_commit, peeled_commit=real_commit)
            (rev_dir / "v3.0.1.json").write_text(json.dumps(ev_lw), encoding="utf-8")
            self.assertEqual(resolve_release_evidence_path(root).name, "std019-final-release.json")

            # 2. All-zero tag_object_sha
            ev_zero = self._make_release_evidence("3.0.1", "RELEASED", tag_object_sha="0" * 40, peeled_commit=real_commit)
            (rev_dir / "v3.0.1.json").write_text(json.dumps(ev_zero), encoding="utf-8")
            self.assertEqual(resolve_release_evidence_path(root).name, "std019-final-release.json")

            # 3. tag_publish_status != PASS
            ev_pub = self._make_release_evidence(
                "3.0.1", "RELEASED", tag_object_sha=real_tag_obj, peeled_commit=real_commit, tag_publish_status="SKIPPED"
            )
            (rev_dir / "v3.0.1.json").write_text(json.dumps(ev_pub), encoding="utf-8")
            self.assertEqual(resolve_release_evidence_path(root).name, "std019-final-release.json")

            # 4. Wrong tag_object_sha vs real Git annotated tag -> REJECTED
            wrong_tag_obj = ("f" if real_tag_obj[0] != "f" else "e") + real_tag_obj[1:]
            ev_drift = self._make_release_evidence(
                "3.0.1", "RELEASED", tag_object_sha=wrong_tag_obj, peeled_commit=real_commit
            )
            (rev_dir / "v3.0.1.json").write_text(json.dumps(ev_drift), encoding="utf-8")
            ok_drift, drift_errs, _ = is_verified_released_evidence(root, rev_dir / "v3.0.1.json", expected_version="3.0.1")
            self.assertFalse(ok_drift)
            self.assertTrue(any("LOCAL_TAG_OBJECT_MISMATCH" in e for e in drift_errs), f"Got: {drift_errs}")
            self.assertEqual(resolve_release_evidence_path(root).name, "std019-final-release.json")

            # 5. Exact match with real Git annotated tag -> ACCEPTED
            ev_match = self._make_release_evidence(
                "3.0.1", "RELEASED", tag_object_sha=real_tag_obj, peeled_commit=real_commit
            )
            (rev_dir / "v3.0.1.json").write_text(json.dumps(ev_match), encoding="utf-8")
            ok_match, match_errs, _ = is_verified_released_evidence(root, rev_dir / "v3.0.1.json", expected_version="3.0.1")
            self.assertTrue(ok_match, f"Exact Git tag match should pass: {match_errs}")
            self.assertEqual(resolve_release_evidence_path(root).name, "v3.0.1.json")

    def test_l_multiple_versions_select_highest_valid_released_without_mutating_history(self) -> None:
        """L: Among multiple historical files (RELEASED, CANDIDATE, BLOCKED, corrupt, missing tag),
        select the highest SemVer verified RELEASED evidence and never mutate any file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root, rev_dir, t301, c301 = self._setup_rev_dir(tmpdir)
            (rev_dir / "v3.0.1.json").write_text(
                json.dumps(self._make_release_evidence("3.0.1", "RELEASED", tag_object_sha=t301, peeled_commit=c301), indent=2),
                encoding="utf-8",
            )
            (rev_dir / "v3.0.2.json").write_text(
                json.dumps(self._make_release_evidence("3.0.2", "CANDIDATE", tag_object_sha=t301, peeled_commit=c301), indent=2),
                encoding="utf-8",
            )
            (rev_dir / "v3.0.3.json").write_text(
                json.dumps(self._make_release_evidence("3.0.3", "BLOCKED", tag_object_sha=t301, peeled_commit=c301), indent=2),
                encoding="utf-8",
            )
            (rev_dir / "v3.0.4.json").write_text("{corrupt", encoding="utf-8")
            (rev_dir / "v3.0.5.json").write_text(
                json.dumps(self._make_release_evidence("3.0.5", "RELEASED", tag_object_sha="0" * 40), indent=2),
                encoding="utf-8",
            )
            (root / "VERSION").write_text("3.0.6\n", encoding="utf-8")

            before_bytes = {p.name: p.read_bytes() for p in sorted(rev_dir.glob("*.json"))}
            resolved = resolve_release_evidence_path(root)
            self.assertEqual(resolved.name, "v3.0.1.json")
            after_bytes = {p.name: p.read_bytes() for p in sorted(rev_dir.glob("*.json"))}
            self.assertEqual(before_bytes, after_bytes, "Historical evidence files must never be mutated")

    # =========================================================================
    # F13 / F14 / F15 Final Candidate Governance Closure Tests
    # =========================================================================

    def test_m_f15_local_git_tag_consistency_strictly_fail_closed(self) -> None:
        """F15: Missing .git, missing tag, Git timeout, Git exception -> NOT_VERIFIABLE;
        lightweight tag, tag object mismatch, peeled mismatch -> FAIL;
        NONE of FAIL/NOT_VERIFIABLE may enter RELEASED fallback."""
        with tempfile.TemporaryDirectory() as tmpdir:
            no_git = Path(tmpdir) / "no_git_repo"
            no_git.mkdir(parents=True)
            (no_git / "schemas").mkdir()
            shutil.copy2(ROOT / "schemas" / "release-evidence.schema.json", no_git / "schemas" / "release-evidence.schema.json")
            rev_ng = no_git / "docs" / "release-evidence"
            rev_ng.mkdir(parents=True)
            shutil.copy2(ROOT / "docs" / "release-evidence" / "std019-final-release.json", rev_ng / "std019-final-release.json")
            (no_git / "VERSION").write_text("3.0.1\n", encoding="utf-8")

            # 1. No .git -> NOT_VERIFIABLE and excluded from fallback
            st_ng, errs_ng = _verify_local_git_tag_consistency(
                no_git, "v3.0.0", "8256bb384e62894219db0992a2cb57e16d4fa8cd", "8b223019c254e0edeb94576b94af46c1e48b0316"
            )
            self.assertEqual(st_ng, "NOT_VERIFIABLE", errs_ng)
            self.assertFalse(resolve_release_evidence_path(no_git).exists())
            self.assertIsNone(_find_latest_official_fallback(rev_ng, max_version="3.0.1", project_root=no_git))

            # Explicit semantic-only opt-out verify_local_git_tag=False works for unit-only schema validation
            self.assertEqual(resolve_release_evidence_path(no_git, verify_local_git_tag=False).name, "std019-final-release.json")

        with tempfile.TemporaryDirectory() as tmpdir:
            root, rev_dir, t301, c301 = self._setup_rev_dir(tmpdir)
            (root / "VERSION").write_text("3.0.5\n", encoding="utf-8")

            # 2. Tag does not exist in Git -> NOT_VERIFIABLE & excluded from fallback
            ev_missing = self._make_release_evidence("3.0.2", "RELEASED", tag_object_sha=t301, peeled_commit=c301)
            (rev_dir / "v3.0.2.json").write_text(json.dumps(ev_missing), encoding="utf-8")
            st_miss, _ = _verify_local_git_tag_consistency(root, "v3.0.2", t301, c301)
            self.assertEqual(st_miss, "NOT_VERIFIABLE")
            self.assertNotEqual(resolve_release_evidence_path(root).name, "v3.0.2.json")

            # 3. Lightweight tag -> FAIL & excluded from fallback
            subprocess.run(["git", "-C", str(root), "tag", "v3.0.3", c301], check=True)
            ev_lw = self._make_release_evidence("3.0.3", "RELEASED", tag_object_sha=t301, peeled_commit=c301)
            (rev_dir / "v3.0.3.json").write_text(json.dumps(ev_lw), encoding="utf-8")
            st_lw, errs_lw = _verify_local_git_tag_consistency(root, "v3.0.3", t301, c301)
            self.assertEqual(st_lw, "FAIL")
            self.assertTrue(any("LOCAL_TAG_NOT_ANNOTATED" in e for e in errs_lw))

            # 4. Peeled commit mismatch on real annotated tag -> FAIL
            wrong_peel = ("f" if c301[0] != "f" else "e") + c301[1:]
            st_peel, errs_peel = _verify_local_git_tag_consistency(root, "v3.0.1", t301, wrong_peel)
            self.assertEqual(st_peel, "FAIL")
            self.assertTrue(any("LOCAL_TAG_PEELED_MISMATCH" in e for e in errs_peel))

            # 5. Git timeout -> NOT_VERIFIABLE & excluded
            with patch("tools.release_evidence.subprocess.run", side_effect=subprocess.TimeoutExpired(cmd=["git"], timeout=5)):
                st_to, _ = _verify_local_git_tag_consistency(root, "v3.0.1", t301, c301)
                self.assertEqual(st_to, "NOT_VERIFIABLE")
                self.assertFalse(is_verified_released_evidence(root, rev_dir / "v3.0.1.json", expected_version="3.0.1")[0])

            # 6. Git OSError exception -> NOT_VERIFIABLE & excluded
            with patch("tools.release_evidence.subprocess.run", side_effect=OSError("git crashed")):
                st_ex, _ = _verify_local_git_tag_consistency(root, "v3.0.1", t301, c301)
                self.assertEqual(st_ex, "NOT_VERIFIABLE")
                self.assertFalse(is_verified_released_evidence(root, rev_dir / "v3.0.1.json", expected_version="3.0.1")[0])

    def test_n_f14_live_pr_api_verification_for_baseline_and_handoff(self) -> None:
        """F13 + F14: Shared live PR identity verification across Baseline & Handoff, including
        PR API unavailability (offline NOT_VERIFIABLE vs online CI BLOCK), PR base/number/head drift,
        pull_request event using pull_request.head.sha (never GITHUB_SHA), push event, and merge provenance."""
        cand_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD^"], text=True).strip()
        head_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        synthetic_merge_sha = "f" * 40  # distinct from actual PR head.sha!

        valid_api_pr = {
            "number": 13,
            "state": "open",
            "draft": False,
            "merged": False,
            "base": {"ref": "main", "repo": {"full_name": "xiefeifeihu/AI-Engineering-Standards"}},
            "head": {"ref": "release/std-020-v3.0.1", "sha": head_sha},
        }
        valid_pr_event = {
            "repository": {"full_name": "xiefeifeihu/AI-Engineering-Standards"},
            "pull_request": {
                "number": 13,
                "state": "open",
                "draft": False,
                "base": {"ref": "main"},
                "head": {"ref": "release/std-020-v3.0.1", "sha": head_sha},
            },
        }

        # Generate both Baseline and Handoff (no static candidate_pr_head self-reference!)
        ok_b, errs_b, _, md_b = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-19T01:00:00Z",
            version_override="3.0.1",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="OPEN",
            candidate_pr_draft=False,
            candidate_pr_base="main",
            final_evidence_path="docs/release-evidence/std019-final-release.json",
        )
        self.assertTrue(ok_b, errs_b)
        assert md_b is not None

        ok_h, errs_h, _, md_h = build_handoff_payload(
            project_root=ROOT,
            task_id="Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
            version="3.0.1",
            captured_at="2026-11-19T01:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            snapshot_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="OPEN",
            candidate_pr_draft=False,
            candidate_pr_base="main",
            final_evidence_path="docs/release-evidence/std019-final-release.json",
            standards_root=ROOT,
        )
        self.assertTrue(ok_h, errs_h)
        assert md_h is not None
        self.assertNotIn("candidate_pr_head", extract_scope_content(md_h, "CURRENT_CANDIDATE_PR")[0])

        # 1. Both Baseline and Handoff PASS on pull_request event even when GITHUB_SHA is synthetic PR merge commit!
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_SHA": synthetic_merge_sha}, clear=False):
            errs_bv, det_bv, st_bv = verify_current_candidate_pr_facts(
                md_b, version_str="3.0.1", project_root=ROOT,
                verify_live_pr=True, require_live_pr=True,
                simulate_pr_data=valid_api_pr, simulate_event_data=valid_pr_event, return_details=True,
            )
            self.assertEqual(errs_bv, [], errs_bv)
            self.assertEqual(st_bv, "PASS")
            self.assertEqual(det_bv["pr_head_sha"], head_sha)

            errs_hv, det_hv, st_hv = verify_handoff_candidate_pr_facts(
                md_h, version_str="3.0.1", project_root=ROOT,
                verify_live_pr=True, require_live_pr=True,
                simulate_pr_data=valid_api_pr, simulate_event_data=valid_pr_event, return_details=True,
            )
            self.assertEqual(errs_hv, [], errs_hv)
            self.assertEqual(st_hv, "PASS")
            self.assertEqual(det_hv["pr_head_sha"], head_sha)

        # 2. Historical PR9 / STD018 / STD019 scopes preserved in Handoff & tampered Handoff SHA256-recomputed STILL caught
        for h_scope in ("PR9_HISTORICAL_RELEASE_EVIDENCE", "STD018_CURRENT_SNAPSHOT", "STD019_FINAL_RELEASE"):
            _, h_sc_errs = extract_scope_content(md_h, h_scope)
            self.assertEqual(h_sc_errs, [], f"Handoff historical scope missing: {h_scope}")

        tampered_h = md_h.replace("- **当前候选 PR Base (`candidate_pr_base`)**：`main`", "- **当前候选 PR Base (`candidate_pr_base`)**：`dev`")
        from tools.validate_approval_contract import compute_canonical_document_sha256
        t_sha = compute_canonical_document_sha256(tampered_h)
        tampered_h = re.sub(r'content_sha256:\s*"[^"]*"', f'content_sha256: "{t_sha}"', tampered_h)
        errs_tamper_h, _, _ = verify_handoff_candidate_pr_facts(
            tampered_h, version_str="3.0.1", project_root=ROOT,
            verify_live_pr=True, require_live_pr=True, simulate_pr_data=valid_api_pr, return_details=True,
        )
        self.assertTrue(any("CANDIDATE_PR_BASE_NOT_MAIN" in e for e in errs_tamper_h), errs_tamper_h)

        # 3. PR API unavailable: offline returns NOT_VERIFIABLE (never PASS); online require_live_pr=True BLOCKS
        errs_off, _, st_off = verify_current_candidate_pr_facts(
            md_b, version_str="3.0.1", project_root=ROOT,
            verify_live_pr=True, require_live_pr=False,
            simulate_pr_error="HTTP 503 offline", return_details=True,
        )
        self.assertEqual(st_off, "NOT_VERIFIABLE")
        self.assertEqual(errs_off, [])

        errs_on, det_on, st_on = verify_current_candidate_pr_facts(
            md_b, version_str="3.0.1", project_root=ROOT,
            verify_live_pr=True, require_live_pr=True,
            simulate_pr_error="HTTP 503 offline", return_details=True,
        )
        self.assertEqual(st_on, "FAIL")
        self.assertEqual(det_on["verification_status"], "NOT_VERIFIABLE")
        self.assertTrue(any("LIVE_PR_API_BLOCKED" in e for e in errs_on), errs_on)

        # 3b. push event uses current Push commit + live PR API
        with patch.dict(
            os.environ,
            {
                "GITHUB_EVENT_NAME": "push",
                "GITHUB_REF": "refs/heads/release/std-020-v3.0.1",
                "GITHUB_SHA": head_sha,
            },
            clear=False,
        ):
            st_push_ok, errs_push_ok, _ = verify_live_pr_identity(
                ROOT, "xiefeifeihu/AI-Engineering-Standards", 13, cand_sha,
                expected_pr_status="OPEN", simulate_pr_data=valid_api_pr,
            )
            self.assertEqual(st_push_ok, "PASS", errs_push_ok)

        older_ancestor_for_push = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD~2"], text=True).strip()
        with patch.dict(
            os.environ,
            {
                "GITHUB_EVENT_NAME": "push",
                "GITHUB_REF": "refs/heads/release/std-020-v3.0.1",
                "GITHUB_SHA": older_ancestor_for_push,
            },
            clear=False,
        ):
            st_push_bad, errs_push_bad, _ = verify_live_pr_identity(
                ROOT, "xiefeifeihu/AI-Engineering-Standards", 13, head_sha,
                expected_pr_status="OPEN", simulate_pr_data=valid_api_pr,
            )
            self.assertEqual(st_push_bad, "FAIL")
            self.assertTrue(any("CANDIDATE_COMMIT_NOT_ANCESTOR_OF_PR_HEAD" in e for e in errs_push_bad), errs_push_bad)

        # 4. PR number / base / repository / head change detected by online check
        bad_num_pr = dict(valid_api_pr, number=99)
        st_num, errs_num, _ = verify_live_pr_identity(
            ROOT, "xiefeifeihu/AI-Engineering-Standards", 13, cand_sha,
            expected_pr_status="OPEN", simulate_pr_data=bad_num_pr,
        )
        self.assertEqual(st_num, "FAIL")
        self.assertTrue(any("LIVE_PR_NUMBER_MISMATCH" in e for e in errs_num), errs_num)

        bad_base_pr = dict(valid_api_pr, base={"ref": "develop", "repo": {"full_name": "xiefeifeihu/AI-Engineering-Standards"}})
        st_base, errs_base, _ = verify_live_pr_identity(
            ROOT, "xiefeifeihu/AI-Engineering-Standards", 13, cand_sha,
            expected_pr_status="OPEN", simulate_pr_data=bad_base_pr,
        )
        self.assertEqual(st_base, "FAIL")
        self.assertTrue(any("CANDIDATE_PR_BASE_NOT_MAIN" in e for e in errs_base), errs_base)

        # Online PR HEAD force-pushed to unrelated older commit (candidate_commit no longer ancestor of actual_pr_head) -> FAIL
        older_ancestor = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD~2"], text=True).strip()
        diverged_head_pr = dict(valid_api_pr, head={"ref": "release/std-020-v3.0.1", "sha": older_ancestor})
        st_div, errs_div, _ = verify_live_pr_identity(
            ROOT, "xiefeifeihu/AI-Engineering-Standards", 13, head_sha,
            expected_pr_status="OPEN", simulate_pr_data=diverged_head_pr,
        )
        self.assertEqual(st_div, "FAIL")
        self.assertTrue(any("CANDIDATE_COMMIT_NOT_ANCESTOR_OF_PR_HEAD" in e for e in errs_div), errs_div)

        # 5. Live PR merge event enforces Owner == xiefeifeihu & non-main non-merged rejection
        merged_pr = {
            "number": 13,
            "state": "closed",
            "draft": False,
            "merged": True,
            "merged_by": {"login": "xiefeifeihu"},
            "merge_commit_sha": "a" * 40,
            "base": {"ref": "main", "repo": {"full_name": "xiefeifeihu/AI-Engineering-Standards"}},
            "head": {"ref": "release/std-020-v3.0.1", "sha": head_sha},
        }
        st_m_ok, errs_m_ok, _ = verify_live_pr_identity(
            ROOT, "xiefeifeihu/AI-Engineering-Standards", 13, cand_sha,
            expected_pr_status="MERGED", simulate_pr_data=merged_pr,
        )
        self.assertEqual(st_m_ok, "PASS", errs_m_ok)

        non_owner_merged = dict(merged_pr, merged_by={"login": "someone-else"})
        st_m_bad, errs_m_bad, _ = verify_live_pr_identity(
            ROOT, "xiefeifeihu/AI-Engineering-Standards", 13, cand_sha,
            expected_pr_status="MERGED", simulate_pr_data=non_owner_merged,
        )
        self.assertEqual(st_m_bad, "FAIL")
        self.assertTrue(any("CANDIDATE_PR_MERGED_BY_UNAUTHORIZED" in e for e in errs_m_bad), errs_m_bad)


class PostMergePrFactsAndFirstParentTests(unittest.TestCase):
    """F18 regression tests for post-merge PR #13 candidate facts across Baseline and Handoff."""

    def test_f18_post_merge_pr13_baseline_and_handoff_positive_and_negative_suite(self) -> None:
        cand_sha = "beac5acd7f3cdb86478c4eb733353dde9bf27f58"
        pr13_head = "b373ca0d11b7a2ec6753d256db83f2ed3acf2fb0"
        pr13_merge = "b1a2e55a1612b5f9833d844479116c2ddb8e2d1c"
        pr14_head = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        with patch("tools.generate_engineering_baseline.query_remote_main_head", return_value=pr13_merge), \
             patch("tools.generate_handoff.query_remote_main_head", return_value=pr13_merge):
            self._run_f18_suite(cand_sha, pr13_head, pr13_merge, pr14_head)

    def _run_f18_suite(self, cand_sha: str, pr13_head: str, pr13_merge: str, pr14_head: str) -> None:

        merged_pr13_api = {
            "number": 13,
            "state": "closed",
            "draft": False,
            "merged": True,
            "merged_by": {"login": "xiefeifeihu"},
            "merge_commit_sha": pr13_merge,
            "base": {"ref": "main", "repo": {"full_name": "xiefeifeihu/AI-Engineering-Standards"}},
            "head": {"ref": "release/std-020-v3.0.1", "sha": pr13_head},
        }
        pr14_draft_event = {
            "repository": {"full_name": "xiefeifeihu/AI-Engineering-Standards"},
            "pull_request": {
                "number": 14,
                "state": "open",
                "draft": True,
                "base": {"ref": "main"},
                "head": {"ref": "fix/std-021-mainline-snapshot-first-parent", "sha": pr14_head},
            },
        }
        pr13_event = {
            "repository": {"full_name": "xiefeifeihu/AI-Engineering-Standards"},
            "pull_request": {
                "number": 13,
                "state": "closed",
                "draft": False,
                "base": {"ref": "main"},
                "head": {"ref": "release/std-020-v3.0.1", "sha": pr13_head},
            },
        }

        # 1 & 9. Baseline MERGED with valid Owner/Base=main & RELEASE_STATUS=MERGED_PENDING_TAG -> PASS
        ok_b, errs_b, payload_b, md_b = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-20T02:00:00Z",
            version_override="3.0.1",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="MERGED",
            candidate_pr_base="main",
            candidate_pr_merge_event=merged_pr13_api,
            final_evidence_path="docs/release-evidence/std019-final-release.json",
        )
        self.assertTrue(ok_b, f"Baseline MERGED build failed: {errs_b}")
        assert payload_b is not None and md_b is not None
        cand_b_meta = payload_b["recent_ci_facts"]["details"]["candidate_pr"]
        self.assertEqual(cand_b_meta["candidate_pr_status"], "MERGED")
        self.assertEqual(cand_b_meta["pr_state"], "MERGED")
        self.assertFalse(cand_b_meta["pr_draft"])
        self.assertEqual(cand_b_meta["merge_commit_sha"], pr13_merge)
        self.assertEqual(cand_b_meta["merged_by"], "xiefeifeihu")
        self.assertEqual(cand_b_meta["release_status"], "MERGED_PENDING_TAG")
        sec19_b, _ = extract_scope_content(md_b, "CURRENT_CANDIDATE_PR")
        self.assertIn("`MERGED_PENDING_TAG`", sec19_b)
        self.assertNotIn("`RELEASED`", sec19_b)

        # 2 & 9. Handoff MERGED outputs Merge Commit, merged_by, and MERGED_PENDING_TAG -> PASS
        ok_h, errs_h, _, md_h = build_handoff_payload(
            project_root=ROOT,
            task_id="Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
            version="3.0.1",
            captured_at="2026-11-20T02:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="MERGED",
            candidate_pr_base="main",
            candidate_pr_merge_event=merged_pr13_api,
            final_evidence_path="docs/release-evidence/std019-final-release.json",
            standards_root=ROOT,
        )
        self.assertTrue(ok_h, f"Handoff MERGED build failed: {errs_h}")
        assert md_h is not None
        sec45_h, _ = extract_scope_content(md_h, "CURRENT_CANDIDATE_PR")
        self.assertIn(f"`{pr13_merge}`", sec45_h)
        self.assertIn("`xiefeifeihu`", sec45_h)
        self.assertIn("`MERGED_PENDING_TAG`", sec45_h)
        self.assertNotIn("`RELEASED`", sec45_h)

        # Verify BOTH Baseline and Handoff PASS under new follow-up pull_request event (PR #14 draft) AND PR #13 event
        for ev_name, ev_payload in (("pr14_draft_followup", pr14_draft_event), ("pr13_event", pr13_event)):
            with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "pull_request"}, clear=False):
                errs_bv, det_bv, st_bv = verify_current_candidate_pr_facts(
                    md_b,
                    version_str="3.0.1",
                    project_root=ROOT,
                    verify_live_pr=True,
                    require_live_pr=True,
                    is_current_version_released=False,
                    simulate_pr_data=merged_pr13_api,
                    simulate_event_data=ev_payload,
                    return_details=True,
                )
                self.assertEqual(errs_bv, [], f"Baseline {ev_name} failed: {errs_bv}")
                self.assertEqual(st_bv, "PASS")
                self.assertEqual(det_bv["merge_commit_sha"], pr13_merge)

                errs_hv, det_hv, st_hv = verify_handoff_candidate_pr_facts(
                    md_h,
                    version_str="3.0.1",
                    project_root=ROOT,
                    verify_live_pr=True,
                    require_live_pr=True,
                    is_current_version_released=False,
                    simulate_pr_data=merged_pr13_api,
                    simulate_event_data=ev_payload,
                    return_details=True,
                )
                self.assertEqual(errs_hv, [], f"Handoff {ev_name} failed: {errs_hv}")
                self.assertEqual(st_hv, "PASS")
                self.assertEqual(det_hv["merge_commit_sha"], pr13_merge)

        # 3. PR #13 still recorded as OPEN -> pull_request event MUST detect LIVE_PR_STATE_MISMATCH
        _, _, _, md_b_open = build_engineering_baseline(
            project_root=ROOT,
            standards_root=ROOT,
            observed_at="2026-11-20T02:00:00Z",
            version_override="3.0.1",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="OPEN",
            candidate_pr_draft=False,
            candidate_pr_base="main",
            final_evidence_path="docs/release-evidence/std019-final-release.json",
        )
        _, _, _, md_h_open = build_handoff_payload(
            project_root=ROOT,
            task_id="Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
            version="3.0.1",
            captured_at="2026-11-20T02:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT,
            candidate_commit_override=cand_sha,
            candidate_pr_number=13,
            candidate_pr_status="OPEN",
            candidate_pr_draft=False,
            candidate_pr_base="main",
            final_evidence_path="docs/release-evidence/std019-final-release.json",
            standards_root=ROOT,
        )
        assert md_b_open is not None and md_h_open is not None
        for ev_payload in (pr13_event, pr14_draft_event):
            with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "pull_request"}, clear=False):
                errs_bo, _, st_bo = verify_current_candidate_pr_facts(
                    md_b_open, version_str="3.0.1", project_root=ROOT,
                    verify_live_pr=True, require_live_pr=True,
                    simulate_pr_data=merged_pr13_api, simulate_event_data=ev_payload, return_details=True,
                )
                self.assertEqual(st_bo, "FAIL")
                self.assertTrue(any("LIVE_PR_STATE_MISMATCH" in e for e in errs_bo), errs_bo)

                errs_ho, _, st_ho = verify_handoff_candidate_pr_facts(
                    md_h_open, version_str="3.0.1", project_root=ROOT,
                    verify_live_pr=True, require_live_pr=True,
                    simulate_pr_data=merged_pr13_api, simulate_event_data=ev_payload, return_details=True,
                )
                self.assertEqual(st_ho, "FAIL")
                self.assertTrue(any("LIVE_PR_STATE_MISMATCH" in e for e in errs_ho), errs_ho)

        # 4. MERGED without Merge Commit -> BLOCK (both generation & verification, Baseline & Handoff)
        ev_no_merge = dict(merged_pr13_api, merge_commit_sha="")
        ok_b_nm, errs_b_nm, _, _ = build_engineering_baseline(
            project_root=ROOT, standards_root=ROOT, observed_at="2026-11-20T02:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT, candidate_commit_override=cand_sha,
            candidate_pr_number=13, candidate_pr_status="MERGED", candidate_pr_base="main",
            candidate_pr_merge_event=ev_no_merge,
        )
        self.assertFalse(ok_b_nm)
        self.assertTrue(any("CANDIDATE_PR_INVALID_MERGE_COMMIT" in e for e in errs_b_nm), errs_b_nm)

        ok_h_nm, errs_h_nm, _, _ = build_handoff_payload(
            project_root=ROOT, task_id="Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
            version="3.0.1", captured_at="2026-11-20T02:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT, candidate_commit_override=cand_sha,
            candidate_pr_number=13, candidate_pr_status="MERGED", candidate_pr_base="main",
            candidate_pr_merge_event=ev_no_merge, standards_root=ROOT,
        )
        self.assertFalse(ok_h_nm)
        self.assertTrue(any("CANDIDATE_PR_INVALID_MERGE_COMMIT" in e for e in errs_h_nm), errs_h_nm)

        md_b_no_mc = "\n".join(line for line in md_b.splitlines() if "candidate_pr_merge_commit" not in line)
        md_h_no_mc = "\n".join(line for line in md_h.splitlines() if "candidate_pr_merge_commit" not in line)
        self.assertTrue(any("CANDIDATE_PR_MISSING_FIELD" in e for e in verify_current_candidate_pr_facts(md_b_no_mc, "3.0.1", project_root=ROOT)))
        self.assertTrue(any("CANDIDATE_PR_MISSING_FIELD" in e for e in verify_handoff_candidate_pr_facts(md_h_no_mc, "3.0.1", project_root=ROOT)))

        # 5. merged_by not Owner -> BLOCK (Baseline & Handoff)
        ev_bad_owner = dict(merged_pr13_api, merged_by={"login": "not-owner"})
        ok_b_bo, errs_b_bo, _, _ = build_engineering_baseline(
            project_root=ROOT, standards_root=ROOT, observed_at="2026-11-20T02:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT, candidate_commit_override=cand_sha,
            candidate_pr_number=13, candidate_pr_status="MERGED", candidate_pr_base="main",
            candidate_pr_merge_event=ev_bad_owner,
        )
        self.assertFalse(ok_b_bo)
        self.assertTrue(any("CANDIDATE_PR_MERGED_BY_UNAUTHORIZED" in e for e in errs_b_bo), errs_b_bo)

        ok_h_bo, errs_h_bo, _, _ = build_handoff_payload(
            project_root=ROOT, task_id="Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
            version="3.0.1", captured_at="2026-11-20T02:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT, candidate_commit_override=cand_sha,
            candidate_pr_number=13, candidate_pr_status="MERGED", candidate_pr_base="main",
            candidate_pr_merge_event=ev_bad_owner, standards_root=ROOT,
        )
        self.assertFalse(ok_h_bo)
        self.assertTrue(any("CANDIDATE_PR_MERGED_BY_UNAUTHORIZED" in e for e in errs_h_bo), errs_h_bo)

        # 6. Base not main -> BLOCK (Baseline & Handoff)
        ev_bad_base = dict(merged_pr13_api, base={"ref": "develop", "repo": {"full_name": "xiefeifeihu/AI-Engineering-Standards"}})
        ok_b_bb, errs_b_bb, _, _ = build_engineering_baseline(
            project_root=ROOT, standards_root=ROOT, observed_at="2026-11-20T02:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT, candidate_commit_override=cand_sha,
            candidate_pr_number=13, candidate_pr_status="MERGED", candidate_pr_base="main",
            candidate_pr_merge_event=ev_bad_base,
        )
        self.assertFalse(ok_b_bb)
        self.assertTrue(any("CANDIDATE_PR_BASE_NOT_MAIN" in e for e in errs_b_bb), errs_b_bb)

        ok_h_bb, errs_h_bb, _, _ = build_handoff_payload(
            project_root=ROOT, task_id="Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
            version="3.0.1", captured_at="2026-11-20T02:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT, candidate_commit_override=cand_sha,
            candidate_pr_number=13, candidate_pr_status="MERGED", candidate_pr_base="main",
            candidate_pr_merge_event=ev_bad_base, standards_root=ROOT,
        )
        self.assertFalse(ok_h_bb)
        self.assertTrue(any("CANDIDATE_PR_BASE_NOT_MAIN" in e for e in errs_h_bb), errs_h_bb)

        # 7. Forged Merge Event (merged=False, or tampered merge commit SHA in doc vs live PR API) -> BLOCK
        ev_forged = dict(merged_pr13_api, merged=False)
        ok_h_fg, errs_h_fg, _, _ = build_handoff_payload(
            project_root=ROOT, task_id="Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
            version="3.0.1", captured_at="2026-11-20T02:00:00Z",
            source_commit_override=PROJECT_SOURCE_COMMIT, candidate_commit_override=cand_sha,
            candidate_pr_number=13, candidate_pr_status="MERGED", candidate_pr_base="main",
            candidate_pr_merge_event=ev_forged, standards_root=ROOT,
        )
        self.assertFalse(ok_h_fg)
        self.assertTrue(any("CANDIDATE_PR_NOT_MERGED" in e for e in errs_h_fg), errs_h_fg)

        fake_sha = "f" * 40
        errs_b_drift = verify_current_candidate_pr_facts(
            md_b.replace(pr13_merge, fake_sha), "3.0.1", project_root=ROOT,
            verify_live_pr=True, require_live_pr=True, simulate_pr_data=merged_pr13_api,
        )
        self.assertTrue(any("CANDIDATE_PR_MERGE_COMMIT_MISMATCH" in e for e in errs_b_drift), errs_b_drift)
        errs_h_drift = verify_handoff_candidate_pr_facts(
            md_h.replace(pr13_merge, fake_sha), "3.0.1", project_root=ROOT,
            verify_live_pr=True, require_live_pr=True, simulate_pr_data=merged_pr13_api,
        )
        self.assertTrue(any("CANDIDATE_PR_MERGE_COMMIT_MISMATCH" in e for e in errs_h_drift), errs_h_drift)

        # 8. PR API unavailable -> NOT_VERIFIABLE offline (and BLOCK when require_live_pr=True or generating MERGED online)
        errs_b_off, _, st_b_off = verify_current_candidate_pr_facts(
            md_b, "3.0.1", project_root=ROOT, verify_live_pr=True, require_live_pr=False,
            simulate_pr_error="API unreachable", return_details=True,
        )
        self.assertEqual(st_b_off, "NOT_VERIFIABLE")
        self.assertEqual(errs_b_off, [])

        errs_h_off, _, st_h_off = verify_handoff_candidate_pr_facts(
            md_h, "3.0.1", project_root=ROOT, verify_live_pr=True, require_live_pr=False,
            simulate_pr_error="API unreachable", return_details=True,
        )
        self.assertEqual(st_h_off, "NOT_VERIFIABLE")
        self.assertEqual(errs_h_off, [])

        with patch("tools.generate_handoff._query_pr_via_api", return_value=(False, None, "offline")), \
             patch("tools.generate_handoff._query_pr_via_gh", return_value=(False, None, "offline")):
            ok_h_api_down, errs_h_api_down, _, _ = build_handoff_payload(
                project_root=ROOT, task_id="Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
                version="3.0.1", captured_at="2026-11-20T02:00:00Z",
                source_commit_override=PROJECT_SOURCE_COMMIT, candidate_commit_override=cand_sha,
                candidate_pr_number=13, candidate_pr_status="MERGED", candidate_pr_base="main",
                standards_root=ROOT, allow_offline=False,
            )
            self.assertFalse(ok_h_api_down)
            self.assertTrue(any("CANDIDATE_PR_MERGE_NOT_VERIFIED" in e for e in errs_h_api_down), errs_h_api_down)

        # 10. Before v3.0.1 Tag exists, RELEASE_STATUS=RELEASED is forbidden in both Baseline & Handoff
        md_b_fake_rel = md_b.replace("`MERGED_PENDING_TAG`", "`RELEASED`")
        md_h_fake_rel = md_h.replace("`MERGED_PENDING_TAG`", "`RELEASED`")
        errs_b_rel = verify_current_candidate_pr_facts(
            md_b_fake_rel, "3.0.1", project_root=ROOT, is_current_version_released=False
        )
        self.assertTrue(any("CANDIDATE_PR_RELEASE_STATUS_MISMATCH" in e for e in errs_b_rel), errs_b_rel)
        errs_h_rel = verify_handoff_candidate_pr_facts(
            md_h_fake_rel, "3.0.1", project_root=ROOT, is_current_version_released=False
        )
        self.assertTrue(any("CANDIDATE_PR_RELEASE_STATUS_MISMATCH" in e for e in errs_h_rel), errs_h_rel)

    def test_p0_merge_event_security_chain_and_all_negative_cases(self) -> None:
        """P0: Enforce strict live PR API merge provenance & JSON cross-check across Baseline and Handoff."""
        cand_sha = "beac5acd7f3cdb86478c4eb733353dde9bf27f58"
        pr13_head = "b373ca0d11b7a2ec6753d256db83f2ed3acf2fb0"
        pr13_merge = "b1a2e55a1612b5f9833d844479116c2ddb8e2d1c"
        valid_api_pr13 = {
            "number": 13,
            "state": "closed",
            "draft": False,
            "merged": True,
            "merged_by": {"login": "xiefeifeihu"},
            "merge_commit_sha": pr13_merge,
            "base": {"ref": "main", "repo": {"full_name": "xiefeifeihu/AI-Engineering-Standards"}},
            "head": {"ref": "release/std-020-v3.0.1", "sha": pr13_head},
        }

        def call_both(
            *,
            pr_event=None,
            allow_offline: bool = True,
        ):
            ok_b, errs_b, _, _ = build_engineering_baseline(
                project_root=ROOT,
                standards_root=ROOT,
                observed_at="2026-11-20T08:00:00Z",
                source_commit_override=PROJECT_SOURCE_COMMIT,
                candidate_commit_override=cand_sha,
                candidate_pr_number=13,
                candidate_pr_status="MERGED",
                candidate_pr_base="main",
                candidate_pr_merge_event=pr_event,
                allow_offline=allow_offline,
            )
            ok_h, errs_h, _, _ = build_handoff_payload(
                project_root=ROOT,
                task_id="Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
                version="3.0.1",
                captured_at="2026-11-20T08:00:00Z",
                source_commit_override=PROJECT_SOURCE_COMMIT,
                candidate_commit_override=cand_sha,
                candidate_pr_number=13,
                candidate_pr_status="MERGED",
                candidate_pr_base="main",
                candidate_pr_merge_event=pr_event,
                standards_root=ROOT,
                allow_offline=allow_offline,
            )
            return (ok_b, errs_b), (ok_h, errs_h)

        with patch("tools.generate_engineering_baseline.query_remote_main_head", return_value=pr13_merge), \
             patch("tools.generate_handoff.query_remote_main_head", return_value=pr13_merge):

            # Negative cases 1-6 (both offline JSON validation and online live API payload validation)
            ev_missing_num = dict(valid_api_pr13)
            del ev_missing_num["number"]
            ev_wrong_num = dict(valid_api_pr13, number=99)
            ev_wrong_repo = dict(valid_api_pr13, base={"ref": "main", "repo": {"full_name": "attacker/AI-Engineering-Standards"}})
            ev_missing_repo = dict(valid_api_pr13, base={"ref": "main"})
            ev_not_merged = dict(valid_api_pr13, merged=False)
            ev_wrong_owner = dict(valid_api_pr13, merged_by={"login": "someone-else"})
            ev_missing_merge_sha = dict(valid_api_pr13)
            del ev_missing_merge_sha["merge_commit_sha"]

            negative_cases = [
                ("number_missing", ev_missing_num, "CANDIDATE_PR_NUMBER_MISSING"),
                ("number_mismatch", ev_wrong_num, "CANDIDATE_PR_NUMBER_MISMATCH"),
                ("base_repo_mismatch", ev_wrong_repo, "CANDIDATE_PR_REPOSITORY_MISMATCH"),
                ("base_repo_missing", ev_missing_repo, "CANDIDATE_PR_BASE_REPO_MISSING"),
                ("merged_false", ev_not_merged, "CANDIDATE_PR_NOT_MERGED"),
                ("merged_by_non_owner", ev_wrong_owner, "CANDIDATE_PR_MERGED_BY_UNAUTHORIZED"),
                ("merge_commit_sha_missing", ev_missing_merge_sha, "CANDIDATE_PR_INVALID_MERGE_COMMIT"),
            ]
            for label, bad_ev, expected_code in negative_cases:
                with self.subTest(case=label):
                    (ok_b, errs_b), (ok_h, errs_h) = call_both(pr_event=bad_ev, allow_offline=True)
                    self.assertFalse(ok_b, f"Baseline {label} should block")
                    self.assertTrue(any(expected_code in e for e in errs_b), f"Baseline {label}: {errs_b}")
                    self.assertFalse(ok_h, f"Handoff {label} should block")
                    self.assertTrue(any(expected_code in e for e in errs_h), f"Handoff {label}: {errs_h}")

            # Negative case 7: allow_offline=False & API unavailable, even with forged/valid JSON -> MUST FAIL-CLOSED
            with patch("tools.generate_engineering_baseline._query_pr_via_api", return_value=(False, None, "offline")), \
                 patch("tools.generate_engineering_baseline._query_pr_via_gh", return_value=(False, None, "offline")), \
                 patch("tools.generate_handoff._query_pr_via_api", return_value=(False, None, "offline")), \
                 patch("tools.generate_handoff._query_pr_via_gh", return_value=(False, None, "offline")):
                (ok_b_down, errs_b_down), (ok_h_down, errs_h_down) = call_both(
                    pr_event=valid_api_pr13, allow_offline=False
                )
                self.assertFalse(ok_b_down)
                self.assertTrue(any("CANDIDATE_PR_MERGE_LIVE_API_BLOCKED" in e for e in errs_b_down), errs_b_down)
                self.assertFalse(ok_h_down)
                self.assertTrue(any("CANDIDATE_PR_MERGE_LIVE_API_BLOCKED" in e for e in errs_h_down), errs_h_down)

            # Negative case 8: allow_offline=False, live API returns PR #13, but supplied JSON diverges -> MUST BLOCK
            mismatched_json = dict(valid_api_pr13, merge_commit_sha="f" * 40)
            with patch("tools.generate_engineering_baseline._query_pr_via_api", return_value=(True, valid_api_pr13, "")), \
                 patch("tools.generate_handoff._query_pr_via_api", return_value=(True, valid_api_pr13, "")):
                (ok_b_mm, errs_b_mm), (ok_h_mm, errs_h_mm) = call_both(
                    pr_event=mismatched_json, allow_offline=False
                )
                self.assertFalse(ok_b_mm)
                self.assertTrue(any("CANDIDATE_PR_MERGE_EVENT_API_MISMATCH" in e for e in errs_b_mm), errs_b_mm)
                self.assertFalse(ok_h_mm)
                self.assertTrue(any("CANDIDATE_PR_MERGE_EVENT_API_MISMATCH" in e for e in errs_h_mm), errs_h_mm)

            # Positive: allow_offline=False, live API returns PR #13 and supplied JSON matches -> PASS
            with patch("tools.generate_engineering_baseline._query_pr_via_api", return_value=(True, valid_api_pr13, "")), \
                 patch("tools.generate_handoff._query_pr_via_api", return_value=(True, valid_api_pr13, "")):
                (ok_b_ok, errs_b_ok), (ok_h_ok, errs_h_ok) = call_both(
                    pr_event=valid_api_pr13, allow_offline=False
                )
                self.assertTrue(ok_b_ok, errs_b_ok)
                self.assertTrue(ok_h_ok, errs_h_ok)


class V301PostReleaseEvidenceCloseoutTests(unittest.TestCase):
    """Std-023: Verify official v3.0.1 release evidence, tampering rejection, and RELEASED baseline/handoff rendering."""

    def test_v301_release_evidence_resolution_schema_and_tamper_rejection(self) -> None:
        ev_path = ROOT / "docs" / "release-evidence" / "v3.0.1.json"
        self.assertTrue(ev_path.is_file(), f"Missing v3.0.1 evidence: {ev_path}")
        self.assertEqual(resolve_release_evidence_path(ROOT, version="3.0.1").resolve(), ev_path.resolve())

        ok_rel, errs_rel, data = is_verified_released_evidence(ROOT, ev_path, expected_version="3.0.1")
        self.assertTrue(ok_rel, f"v3.0.1.json verification failed: {errs_rel}")
        assert data is not None
        self.assertEqual(data["release_flow_status"], "RELEASED")
        self.assertEqual(data["pr_number"], 14)
        self.assertEqual(str(data["main_ci_run_id"]), "45099701154")
        self.assertEqual(data["tag_object_sha"], "a712e1689dbd62dc87ecb166e60cc17b6c7fa1c4")
        self.assertEqual(data["peeled_commit"], "4facfdcd17a3003f04e7deaa3dbdcb320ff82afa")

        schema = json.loads((SCHEMAS_DIR / "release-evidence.schema.json").read_text(encoding="utf-8"))
        jsonschema.validate(instance=data, schema=schema)

        # Negative tampering checks against local v3.0.1 annotated tag
        for field, bad_val, expected_err in (
            ("tag_object_sha", "f" * 40, "RELEASE_EVIDENCE_LOCAL_TAG_OBJECT_MISMATCH"),
            ("peeled_commit", "e" * 40, "RELEASE_EVIDENCE_PEELED_MISMATCH"),
            ("release_flow_status", "CANDIDATE", "RELEASE_EVIDENCE_NOT_RELEASED"),
        ):
            with tempfile.TemporaryDirectory() as tmp:
                bad_path = Path(tmp) / "v3.0.1.json"
                bad_obj = dict(data)
                bad_obj[field] = bad_val
                bad_path.write_text(json.dumps(bad_obj), encoding="utf-8")
                ok_bad, errs_bad, _ = is_verified_released_evidence(ROOT, bad_path, expected_version="3.0.1")
                self.assertFalse(ok_bad, f"Tampered {field} should be rejected")
                self.assertTrue(any(expected_err in e for e in errs_bad), f"Expected {expected_err}, got: {errs_bad}")

    def test_v301_released_baseline_and_handoff_render_and_preserve_history(self) -> None:
        pr14_merge = "4facfdcd17a3003f04e7deaa3dbdcb320ff82afa"
        pr14_cand = "4bffd3b280002e54c15ba2731fc2a3e144962319"
        merged_pr14_api = {
            "number": 14,
            "state": "closed",
            "draft": False,
            "merged": True,
            "merged_by": {"login": "xiefeifeihu"},
            "merge_commit_sha": pr14_merge,
            "base": {"ref": "main", "repo": {"full_name": "xiefeifeihu/AI-Engineering-Standards"}},
            "head": {"ref": "fix/std-021-mainline-snapshot-first-parent", "sha": pr14_cand},
        }
        with patch("tools.generate_engineering_baseline.query_remote_main_head", return_value=pr14_merge), \
             patch("tools.generate_handoff.query_remote_main_head", return_value=pr14_merge):
            ok_b, errs_b, payload_b, md_b = build_engineering_baseline(
                project_root=ROOT,
                standards_root=ROOT,
                observed_at="2026-11-23T02:40:00Z",
                source_commit_override=PROJECT_SOURCE_COMMIT,
                candidate_commit_override=pr14_cand,
                candidate_pr_number=14,
                candidate_pr_status="MERGED",
                candidate_pr_base="main",
                candidate_pr_merge_event=merged_pr14_api,
                version_override="3.0.1",
            )
            self.assertTrue(ok_b, f"Released v3.0.1 baseline failed: {errs_b}")
            assert payload_b is not None and md_b is not None
            self.assertEqual(payload_b["recent_ci_facts"]["details"]["candidate_pr"]["release_status"], "RELEASED")

            ok_h, errs_h, _, md_h = build_handoff_payload(
                project_root=ROOT,
                task_id="Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
                version="3.0.1",
                status="COMPLETED",
                captured_at="2026-11-23T02:40:00Z",
                source_commit_override=PROJECT_SOURCE_COMMIT,
                candidate_commit_override=pr14_cand,
                candidate_pr_number=14,
                candidate_pr_status="MERGED",
                candidate_pr_base="main",
                candidate_pr_merge_event=merged_pr14_api,
                standards_root=ROOT,
            )
            self.assertTrue(ok_h, f"Released v3.0.1 handoff failed: {errs_h}")
            assert md_h is not None

        for label, doc_text in (("baseline", md_b), ("handoff", md_h)):
            for scope_name in (
                "PR9_HISTORICAL_RELEASE_EVIDENCE",
                "STD018_CURRENT_SNAPSHOT",
                "STD019_FINAL_RELEASE",
                "STD020_FINAL_RELEASE",
            ):
                sec_txt, sec_errs = extract_scope_content(doc_text, scope_name)
                self.assertEqual(sec_errs, [], f"{label} missing scope {scope_name}: {sec_errs}")
                if scope_name == "STD020_FINAL_RELEASE":
                    self.assertIn("`v3.0.1`", sec_txt)
                    self.assertIn("`RELEASED`", sec_txt)
                    self.assertIn("`45099701154`", sec_txt)
                    self.assertIn("`a712e1689dbd62dc87ecb166e60cc17b6c7fa1c4`", sec_txt)
                    self.assertIn(f"`{pr14_merge}`", sec_txt)

    def test_v302_candidate_handoff_preserves_v301_released_and_emits_candidate_pr(self) -> None:
        cand_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
        v301_ev_path = ROOT / "docs" / "release-evidence" / "v3.0.1.json"
        with patch("tools.generate_handoff.resolve_release_evidence_path", return_value=v301_ev_path):
            ok_h, errs_h, _, md_h = build_handoff_payload(
                project_root=ROOT,
                task_id="Std-020-CONSUMER-FEEDBACK-TOOLCHAIN-REMEDIATION",
                version="3.0.2",
                status="IN_PROGRESS",
                captured_at="2026-11-25T02:00:00Z",
                source_commit_override=PROJECT_SOURCE_COMMIT,
                candidate_commit_override=cand_sha,
                candidate_pr_number=16,
                candidate_pr_status="DRAFT",
                candidate_pr_draft=True,
                candidate_pr_base="main",
                standards_root=ROOT,
            )
        self.assertTrue(ok_h, f"v3.0.2 candidate handoff failed: {errs_h}")
        assert md_h is not None
        std020_sec, std020_errs = extract_scope_content(md_h, "STD020_FINAL_RELEASE")
        self.assertEqual(std020_errs, [], std020_errs)
        self.assertIn("`v3.0.1`", std020_sec)
        cand_sec, cand_errs = extract_scope_content(md_h, "CURRENT_CANDIDATE_PR")
        self.assertEqual(cand_errs, [], cand_errs)
        self.assertIn("`3.0.2`", cand_sec)
        self.assertIn("`v3.0.1`", cand_sec)


class V302PostReleaseEvidenceCloseoutTests(unittest.TestCase):
    """Std-026: Verify official v3.0.2 release evidence, tampering rejection, and RELEASED baseline/handoff rendering."""

    def test_v302_release_evidence_resolution_schema_and_tamper_rejection(self) -> None:
        ev_path = ROOT / "docs" / "release-evidence" / "v3.0.2.json"
        self.assertTrue(ev_path.is_file(), f"Missing v3.0.2 evidence: {ev_path}")
        self.assertEqual(resolve_release_evidence_path(ROOT, version="3.0.2").resolve(), ev_path.resolve())

        ok_rel, errs_rel, data = is_verified_released_evidence(ROOT, ev_path, expected_version="3.0.2")
        self.assertTrue(ok_rel, f"v3.0.2.json verification failed: {errs_rel}")
        assert data is not None
        self.assertEqual(data["release_flow_status"], "RELEASED")
        self.assertEqual(data["pr_number"], 16)
        self.assertEqual(str(data["main_ci_run_id"]), "45559795518")
        self.assertEqual(data["tag_object_sha"], "56578f1b790ea4356cb671cdf1e3348cbd85f9ca")
        self.assertEqual(data["peeled_commit"], "0c1b48a1a6ac2f205ca77b2c34665704f44044f6")
        self.assertEqual(str(data["tag_publish_job"]), "139026054533")

        schema = json.loads((SCHEMAS_DIR / "release-evidence.schema.json").read_text(encoding="utf-8"))
        jsonschema.validate(instance=data, schema=schema)

        for field, bad_val, expected_err in (
            ("tag_object_sha", "f" * 40, "RELEASE_EVIDENCE_LOCAL_TAG_OBJECT_MISMATCH"),
            ("peeled_commit", "e" * 40, "RELEASE_EVIDENCE_PEELED_MISMATCH"),
            ("release_flow_status", "CANDIDATE", "RELEASE_EVIDENCE_NOT_RELEASED"),
        ):
            with tempfile.TemporaryDirectory() as tmp:
                bad_path = Path(tmp) / "v3.0.2.json"
                bad_obj = dict(data)
                bad_obj[field] = bad_val
                bad_path.write_text(json.dumps(bad_obj), encoding="utf-8")
                ok_bad, errs_bad, _ = is_verified_released_evidence(ROOT, bad_path, expected_version="3.0.2")
                self.assertFalse(ok_bad, f"Tampered {field} should be rejected")
                self.assertTrue(any(expected_err in e for e in errs_bad), f"Expected {expected_err}, got: {errs_bad}")

    def test_v302_released_baseline_and_handoff_render_and_preserve_history(self) -> None:
        pr16_merge = "0c1b48a1a6ac2f205ca77b2c34665704f44044f6"
        pr16_cand = "ba39c93b4818e54b95b27e2c6565e36b3d676f0e"
        merged_pr16_api = {
            "number": 16,
            "state": "closed",
            "draft": False,
            "merged": True,
            "merged_by": {"login": "xiefeifeihu"},
            "merge_commit_sha": pr16_merge,
            "base": {"ref": "main", "repo": {"full_name": "xiefeifeihu/AI-Engineering-Standards"}},
            "head": {"ref": "fix/std-024-consumer-ci-provenance-hardening", "sha": pr16_cand},
        }
        with patch("tools.generate_engineering_baseline.query_remote_main_head", return_value=pr16_merge), \
             patch("tools.generate_handoff.query_remote_main_head", return_value=pr16_merge):
            ok_b, errs_b, payload_b, md_b = build_engineering_baseline(
                project_root=ROOT,
                standards_root=ROOT,
                observed_at="2026-11-25T08:06:40Z",
                source_commit_override=PROJECT_SOURCE_COMMIT,
                candidate_commit_override=pr16_cand,
                candidate_pr_number=16,
                candidate_pr_status="MERGED",
                candidate_pr_base="main",
                candidate_pr_merge_event=merged_pr16_api,
                version_override="3.0.2",
            )
            self.assertTrue(ok_b, f"Released v3.0.2 baseline failed: {errs_b}")
            assert payload_b is not None and md_b is not None
            self.assertEqual(payload_b["recent_ci_facts"]["details"]["candidate_pr"]["release_status"], "RELEASED")

            ok_h, errs_h, _, md_h = build_handoff_payload(
                project_root=ROOT,
                task_id="Std-026-v3-0-2-post-release-closeout",
                version="3.0.2",
                status="COMPLETED",
                captured_at="2026-11-25T08:06:40Z",
                source_commit_override=PROJECT_SOURCE_COMMIT,
                candidate_commit_override=pr16_cand,
                candidate_pr_number=16,
                candidate_pr_status="MERGED",
                candidate_pr_base="main",
                candidate_pr_merge_event=merged_pr16_api,
                standards_root=ROOT,
            )
            self.assertTrue(ok_h, f"Released v3.0.2 handoff failed: {errs_h}")
            assert md_h is not None

        self.assertNotIn("CURRENT_CANDIDATE_PR", md_h)
        for label, doc_text in (("baseline", md_b), ("handoff", md_h)):
            for scope_name in (
                "PR9_HISTORICAL_RELEASE_EVIDENCE",
                "STD018_CURRENT_SNAPSHOT",
                "STD019_FINAL_RELEASE",
                "V301_HISTORICAL_RELEASE",
                "STD020_FINAL_RELEASE",
            ):
                sec_txt, sec_errs = extract_scope_content(doc_text, scope_name)
                self.assertEqual(sec_errs, [], f"{label} missing scope {scope_name}: {sec_errs}")
                if scope_name == "V301_HISTORICAL_RELEASE":
                    self.assertIn("`v3.0.1`", sec_txt)
                    self.assertIn("`a712e1689dbd62dc87ecb166e60cc17b6c7fa1c4`", sec_txt)
                    self.assertIn("`4facfdcd17a3003f04e7deaa3dbdcb320ff82afa`", sec_txt)
                if scope_name == "STD020_FINAL_RELEASE":
                    self.assertIn("`v3.0.2`", sec_txt)
                    self.assertIn("`RELEASED`", sec_txt)
                    self.assertIn("`45559795518`", sec_txt)
                    self.assertIn("`56578f1b790ea4356cb671cdf1e3348cbd85f9ca`", sec_txt)
                    self.assertIn(f"`{pr16_merge}`", sec_txt)
                    self.assertIn("`139026054533`", sec_txt)


class HistoricalPrHeadEvolutionGovernanceTests(unittest.TestCase):
    """Std-026 Review Remediation: Historical PR HEAD evolution ancestry & fail-closed regression suite (T01-T17)."""

    CANONICAL_REPO = "xiefeifeihu/AI-Engineering-Standards"
    WORKFLOW_PATH = ".github/workflows/standards-ci.yml"
    FEATURE_BRANCH = "fix/std-016-merged-pr-run-evidence"
    PUSH_RUN_ID = "42983601133"
    PR_RUN_ID = "42983609802"
    PR_NUMBER = 10

    @staticmethod
    def _git(repo_dir: Path, *args: str) -> str:
        res = subprocess.run(
            ["git", "-C", str(repo_dir), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        return res.stdout.strip()

    def _create_temp_git_repo_with_history(self, base_tmp: Path) -> dict[str, Any]:
        """Create a real temporary Git repository with branching/ancestry commit topology."""
        repo_dir = base_tmp / "repo"
        repo_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", str(repo_dir)], capture_output=True, check=True)
        self._git(repo_dir, "config", "user.email", "test@standards.local")
        self._git(repo_dir, "config", "user.name", "Standards Test")
        self._git(repo_dir, "checkout", "-B", "main")

        (repo_dir / "README.md").write_text("base\n", encoding="utf-8")
        self._git(repo_dir, "add", "README.md")
        self._git(repo_dir, "commit", "-m", "c1 base on main")
        c1 = self._git(repo_dir, "rev-parse", "HEAD")

        # Feature branch: c2 (historical run head) -> c3 -> c4 (current PR head, 2 commits ahead)
        self._git(repo_dir, "checkout", "-b", self.FEATURE_BRANCH)
        (repo_dir / "feature.txt").write_text("step 1\n", encoding="utf-8")
        self._git(repo_dir, "add", "feature.txt")
        self._git(repo_dir, "commit", "-m", "c2 historical run commit")
        c2 = self._git(repo_dir, "rev-parse", "HEAD")

        (repo_dir / "feature.txt").write_text("step 2\n", encoding="utf-8")
        self._git(repo_dir, "add", "feature.txt")
        self._git(repo_dir, "commit", "-m", "c3 intermediate commit")
        c3 = self._git(repo_dir, "rev-parse", "HEAD")

        (repo_dir / "feature.txt").write_text("step 3\n", encoding="utf-8")
        self._git(repo_dir, "add", "feature.txt")
        self._git(repo_dir, "commit", "-m", "c4 advanced PR head")
        c4 = self._git(repo_dir, "rev-parse", "HEAD")

        # Diverged branch from c1 (c2 is NOT an ancestor of c_unrelated)
        self._git(repo_dir, "checkout", "-b", "feat/diverged", c1)
        (repo_dir / "diverged.txt").write_text("unrelated\n", encoding="utf-8")
        self._git(repo_dir, "add", "diverged.txt")
        self._git(repo_dir, "commit", "-m", "c_unrelated diverged from c1")
        c_unrelated = self._git(repo_dir, "rev-parse", "HEAD")

        # Merge feature branch back into main to produce a real merge commit
        self._git(repo_dir, "checkout", "main")
        self._git(repo_dir, "merge", "--no-ff", self.FEATURE_BRANCH, "-m", "merge PR #10")
        merge_commit = self._git(repo_dir, "rev-parse", "HEAD")

        return {
            "repo_dir": repo_dir,
            "c1": c1,
            "c2": c2,
            "c3": c3,
            "c4": c4,
            "c_unrelated": c_unrelated,
            "merge_commit": merge_commit,
        }

    def _make_push_run(self, head_sha: str, head_branch: str | None = None) -> dict[str, Any]:
        br = head_branch or self.FEATURE_BRANCH
        return {
            "id": int(self.PUSH_RUN_ID),
            "name": "Standards Schema Validation & Governance CI (STD-034)",
            "head_sha": head_sha,
            "headSha": head_sha,
            "event": "push",
            "status": "completed",
            "conclusion": "success",
            "path": self.WORKFLOW_PATH,
            "head_branch": br,
            "headBranch": br,
            "repository": {"full_name": self.CANONICAL_REPO},
            "jobs": [
                {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
            ],
        }

    def _make_pr_run(self, head_sha: str, head_branch: str | None = None, run_id: str | None = None) -> dict[str, Any]:
        br = head_branch or self.FEATURE_BRANCH
        rid = int(run_id or self.PR_RUN_ID)
        return {
            "id": rid,
            "name": "Standards Schema Validation & Governance CI (STD-034)",
            "head_sha": head_sha,
            "headSha": head_sha,
            "event": "pull_request",
            "status": "completed",
            "conclusion": "success",
            "path": self.WORKFLOW_PATH,
            "head_branch": br,
            "headBranch": br,
            "pull_requests": [],
            "repository": {"full_name": self.CANONICAL_REPO},
            "jobs": [
                {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
            ],
        }

    def _make_pr_api(
        self,
        *,
        pr_head_sha: str,
        pr_head_ref: str | None = None,
        base_ref: str = "main",
        number: int = 10,
        merged: bool = True,
        merged_at: str | None = "2026-11-11T09:33:50Z",
        merge_commit_sha: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "number": number,
            "state": "closed" if merged else "open",
            "draft": False,
            "merged": merged,
            "merged_at": merged_at,
            "merged_by": {"login": "xiefeifeihu"} if merged else None,
            "base": {"ref": base_ref, "repo": {"full_name": self.CANONICAL_REPO}},
            "head": {"ref": pr_head_ref or self.FEATURE_BRANCH, "sha": pr_head_sha},
        }
        if merge_commit_sha:
            payload["merge_commit_sha"] = merge_commit_sha
        return payload

    def _make_snapshot_evidence(self, ci_commit: str, *, candidate_commit: str | None = None, pr_status: str = "DRAFT") -> dict[str, Any]:
        return {
            "repository": self.CANONICAL_REPO,
            "version": "3.0.0",
            "task_id": "Std-018-V3-0-0-REISSUE-CURRENT-BASELINE-HANDOFF-ALIGNMENT",
            "candidate_commit": candidate_commit or ci_commit,
            "snapshot_commit": ci_commit,
            "last_verified_ci_commit": ci_commit,
            "push_run_id": self.PUSH_RUN_ID,
            "push_head_branch": self.FEATURE_BRANCH,
            "pr_run_id": self.PR_RUN_ID,
            "ci_status": "PASS",
            "test_count": 221,
            "test_failed": 0,
            "test_skipped": 0,
            "windows_status": "PASS",
            "ubuntu_status": "PASS",
            "pr_number": self.PR_NUMBER,
            "pr_status": pr_status,
            "main_head": "3cd42b69049b148bceea1324d4f8212393cb96df",
            "release_flow_status": "IN_PROGRESS",
        }

    def test_t01_historical_run_head_equals_current_pr_head_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            topo = self._create_temp_git_repo_with_history(Path(tmp))
            st, errs, meta = verify_single_github_run(
                repo=self.CANONICAL_REPO,
                run_id=self.PR_RUN_ID,
                expected_event="pull_request",
                expected_head_sha=topo["c2"],
                expected_head_branch=self.FEATURE_BRANCH,
                expected_pr_number=self.PR_NUMBER,
                expected_base_ref="main",
                expected_pr_status="DRAFT",
                simulate_data=self._make_pr_run(topo["c2"]),
                simulate_pr_data=self._make_pr_api(pr_head_sha=topo["c2"]),
                project_root=topo["repo_dir"],
            )
            self.assertEqual(st, "PASS", errs)
            self.assertEqual(errs, [])
            self.assertFalse(meta.get("historical_pr_head_advanced"))
            self.assertEqual(meta.get("historical_pr_ancestry_status"), "EXACT_MATCH")

    def test_t02_historical_run_head_is_ancestor_of_merged_pr_head_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            topo = self._create_temp_git_repo_with_history(Path(tmp))
            ev = self._make_snapshot_evidence(topo["c2"], pr_status="DRAFT")
            st, errs, details = verify_github_ci_runs(
                ev,
                project_root=topo["repo_dir"],
                simulate_data_map={
                    self.PUSH_RUN_ID: self._make_push_run(topo["c2"]),
                    self.PR_RUN_ID: self._make_pr_run(topo["c2"]),
                },
                simulate_pr_data_map={
                    str(self.PR_NUMBER): self._make_pr_api(pr_head_sha=topo["c4"], merged=True),
                },
            )
            self.assertEqual(st, "PASS", errs)
            self.assertEqual(errs, [])
            self.assertTrue(details.get("pr_fallback_verified"))
            self.assertTrue(details.get("historical_pr_head_advanced"))
            self.assertEqual(details.get("historical_pr_ancestry_status"), "PASS")
            self.assertTrue(details["pr_run"].get("historical_pr_head_advanced"))
            self.assertEqual(details["pr_run"].get("actual_head_sha"), topo["c2"])
            self.assertEqual(details["pr_run"].get("actual_pr_head_sha"), topo["c4"])

            # Also passes for OPEN historical snapshot when ancestry holds
            st_open, errs_open, meta_open = verify_single_github_run(
                repo=self.CANONICAL_REPO,
                run_id=self.PR_RUN_ID,
                expected_event="pull_request",
                expected_head_sha=topo["c2"],
                expected_head_branch=self.FEATURE_BRANCH,
                expected_pr_number=self.PR_NUMBER,
                expected_base_ref="main",
                expected_pr_status="OPEN",
                simulate_data=self._make_pr_run(topo["c2"]),
                simulate_pr_data=self._make_pr_api(pr_head_sha=topo["c4"], merged=False, merged_at=None),
                project_root=topo["repo_dir"],
            )
            self.assertEqual(st_open, "PASS", errs_open)
            self.assertTrue(meta_open.get("historical_pr_head_advanced"))

    def test_t03_historical_run_head_not_ancestor_of_pr_head_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            topo = self._create_temp_git_repo_with_history(Path(tmp))
            # Diverged branch commit: c2 is NOT an ancestor of c_unrelated
            st_div, errs_div, meta_div = verify_single_github_run(
                repo=self.CANONICAL_REPO,
                run_id=self.PR_RUN_ID,
                expected_event="pull_request",
                expected_head_sha=topo["c2"],
                expected_head_branch=self.FEATURE_BRANCH,
                expected_pr_number=self.PR_NUMBER,
                expected_base_ref="main",
                expected_pr_status="DRAFT",
                simulate_data=self._make_pr_run(topo["c2"]),
                simulate_pr_data=self._make_pr_api(pr_head_sha=topo["c_unrelated"], merged=True),
                project_root=topo["repo_dir"],
            )
            self.assertEqual(st_div, "FAIL")
            self.assertEqual(meta_div.get("historical_pr_ancestry_status"), "FAIL")
            self.assertFalse(meta_div.get("historical_pr_head_advanced"))
            self.assertTrue(any("not an ancestor" in e.lower() for e in errs_div), errs_div)

            # Reversed/rolled-back PR head: c4 is NOT an ancestor of c2
            st_rev, errs_rev, _ = verify_single_github_run(
                repo=self.CANONICAL_REPO,
                run_id=self.PR_RUN_ID,
                expected_event="pull_request",
                expected_head_sha=topo["c4"],
                expected_head_branch=self.FEATURE_BRANCH,
                expected_pr_number=self.PR_NUMBER,
                expected_base_ref="main",
                expected_pr_status="DRAFT",
                simulate_data=self._make_pr_run(topo["c4"]),
                simulate_pr_data=self._make_pr_api(pr_head_sha=topo["c2"], merged=True),
                project_root=topo["repo_dir"],
            )
            self.assertEqual(st_rev, "FAIL")
            self.assertTrue(any("not an ancestor" in e.lower() for e in errs_rev), errs_rev)

    def test_t04_historical_run_head_sha_mismatch_with_candidate_commit_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            topo = self._create_temp_git_repo_with_history(Path(tmp))
            # Case A: Run head_sha (c3) != evidence last_verified_ci_commit / candidate_commit (c2)
            ev = self._make_snapshot_evidence(topo["c2"], pr_status="DRAFT")
            st_a, errs_a, _ = verify_github_ci_runs(
                ev,
                project_root=topo["repo_dir"],
                simulate_data_map={
                    self.PUSH_RUN_ID: self._make_push_run(topo["c2"]),
                    self.PR_RUN_ID: self._make_pr_run(topo["c3"]),
                },
                simulate_pr_data_map={
                    str(self.PR_NUMBER): self._make_pr_api(pr_head_sha=topo["c4"], merged=True),
                },
            )
            self.assertEqual(st_a, "FAIL")
            self.assertTrue(any("head_sha mismatch" in e.lower() for e in errs_a), errs_a)

            # Case B: Evidence candidate_commit (c2) != last_verified_ci_commit (c3) even if runs match c3
            ev_b = self._make_snapshot_evidence(topo["c3"], candidate_commit=topo["c2"], pr_status="DRAFT")
            st_b, errs_b, _ = verify_github_ci_runs(
                ev_b,
                project_root=topo["repo_dir"],
                simulate_data_map={
                    self.PUSH_RUN_ID: self._make_push_run(topo["c3"]),
                    self.PR_RUN_ID: self._make_pr_run(topo["c3"]),
                },
                simulate_pr_data_map={
                    str(self.PR_NUMBER): self._make_pr_api(pr_head_sha=topo["c4"], merged=True),
                },
            )
            self.assertEqual(st_b, "FAIL")
            self.assertTrue(any("EVIDENCE_CANDIDATE_CI_COMMIT_MISMATCH" in e for e in errs_b), errs_b)

    def test_t05_current_pr_base_not_main_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            topo = self._create_temp_git_repo_with_history(Path(tmp))
            st, errs, _ = verify_single_github_run(
                repo=self.CANONICAL_REPO,
                run_id=self.PR_RUN_ID,
                expected_event="pull_request",
                expected_head_sha=topo["c2"],
                expected_head_branch=self.FEATURE_BRANCH,
                expected_pr_number=self.PR_NUMBER,
                expected_base_ref="main",
                expected_pr_status="DRAFT",
                simulate_data=self._make_pr_run(topo["c2"]),
                simulate_pr_data=self._make_pr_api(pr_head_sha=topo["c4"], base_ref="develop", merged=True),
                project_root=topo["repo_dir"],
            )
            self.assertEqual(st, "FAIL")
            self.assertTrue(any("base ref mismatch" in e.lower() for e in errs), errs)

    def test_t06_current_pr_head_ref_mismatch_with_historical_run_head_branch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            topo = self._create_temp_git_repo_with_history(Path(tmp))
            st, errs, _ = verify_single_github_run(
                repo=self.CANONICAL_REPO,
                run_id=self.PR_RUN_ID,
                expected_event="pull_request",
                expected_head_sha=topo["c2"],
                expected_head_branch=self.FEATURE_BRANCH,
                expected_pr_number=self.PR_NUMBER,
                expected_base_ref="main",
                expected_pr_status="DRAFT",
                simulate_data=self._make_pr_run(topo["c2"]),
                simulate_pr_data=self._make_pr_api(pr_head_sha=topo["c4"], pr_head_ref="feat/tampered-branch", merged=True),
                project_root=topo["repo_dir"],
            )
            self.assertEqual(st, "FAIL")
            self.assertTrue(any("head.ref mismatch" in e.lower() for e in errs), errs)

    def test_t07_compare_api_unavailable_and_local_git_cannot_verify_returns_not_verifiable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            topo = self._create_temp_git_repo_with_history(tmp_path)
            missing_desc_sha = "f" * 40
            no_git_dir = tmp_path / "no-git-dir"
            no_git_dir.mkdir(parents=True, exist_ok=True)

            with patch("tools.release_evidence._query_compare_via_api_or_gh", return_value=(False, None, "compare API unavailable")):
                # (a) Local repo has c2, lacks remote head commit, and compare API is unavailable -> NOT_VERIFIABLE
                st_missing_desc, errs_missing_desc, meta_missing_desc = verify_single_github_run(
                    repo=self.CANONICAL_REPO,
                    run_id=self.PR_RUN_ID,
                    expected_event="pull_request",
                    expected_head_sha=topo["c2"],
                    expected_head_branch=self.FEATURE_BRANCH,
                    expected_pr_number=self.PR_NUMBER,
                    expected_base_ref="main",
                    expected_pr_status="DRAFT",
                    simulate_data=self._make_pr_run(topo["c2"]),
                    simulate_pr_data=self._make_pr_api(pr_head_sha=missing_desc_sha, merged=True),
                    project_root=topo["repo_dir"],
                )
                self.assertEqual(st_missing_desc, "NOT_VERIFIABLE", errs_missing_desc)
                self.assertNotEqual(st_missing_desc, "PASS")
                self.assertEqual(meta_missing_desc.get("historical_pr_ancestry_status"), "NOT_VERIFIABLE")
                self.assertFalse(meta_missing_desc.get("historical_pr_head_advanced"))

                # (b) No .git directory and compare API unavailable -> NOT_VERIFIABLE
                st_no_git, errs_no_git, meta_no_git = verify_single_github_run(
                    repo=self.CANONICAL_REPO,
                    run_id=self.PR_RUN_ID,
                    expected_event="pull_request",
                    expected_head_sha=topo["c2"],
                    expected_head_branch=self.FEATURE_BRANCH,
                    expected_pr_number=self.PR_NUMBER,
                    expected_base_ref="main",
                    expected_pr_status="DRAFT",
                    simulate_data=self._make_pr_run(topo["c2"]),
                    simulate_pr_data=self._make_pr_api(pr_head_sha=topo["c4"], merged=True),
                    project_root=no_git_dir,
                )
                self.assertEqual(st_no_git, "NOT_VERIFIABLE", errs_no_git)
                self.assertNotEqual(st_no_git, "PASS")
                self.assertEqual(meta_no_git.get("historical_pr_ancestry_status"), "NOT_VERIFIABLE")

    def test_t08_released_pr_head_mismatch_with_candidate_commit_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            topo = self._create_temp_git_repo_with_history(Path(tmp))
            rel_tag = "v3.0.9"
            tag_obj_sha = "a" * 40
            merge_sha = topo["merge_commit"]
            main_run_id = "45559795518"
            pr_run_id = "45556433037"

            # Even though c2 IS a real Git ancestor of c4, RELEASED requires exact PR HEAD == candidate_commit!
            released_ev = {
                "repository": self.CANONICAL_REPO,
                "version": "3.0.9",
                "pr_number": 16,
                "pr_status": "MERGED",
                "pr_merged": True,
                "pr_merged_by": "xiefeifeihu",
                "main_head": merge_sha,
                "candidate_commit": topo["c2"],
                "snapshot_commit": merge_sha,
                "last_verified_ci_commit": merge_sha,
                "push_run_id": main_run_id,
                "main_ci_run_id": main_run_id,
                "push_head_branch": "main",
                "pr_run_id": pr_run_id,
                "ci_status": "PASS",
                "test_count": 359,
                "test_failed": 0,
                "test_skipped": 0,
                "windows_status": "PASS",
                "ubuntu_status": "PASS",
                "tag_publish_status": "PASS",
                "release_tag": rel_tag,
                "tag_object_sha": tag_obj_sha,
                "peeled_commit": merge_sha,
                "release_flow_status": "RELEASED",
            }
            main_run_sim = {
                "id": int(main_run_id),
                "head_sha": merge_sha,
                "headSha": merge_sha,
                "event": "push",
                "status": "completed",
                "conclusion": "success",
                "path": self.WORKFLOW_PATH,
                "head_branch": "main",
                "headBranch": "main",
                "repository": {"full_name": self.CANONICAL_REPO},
                "jobs": [
                    {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                    {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
                    {"name": "Publish Standards Tag after main CI", "status": "completed", "conclusion": "success"},
                ],
            }
            pr_run_sim = {
                "id": int(pr_run_id),
                "head_sha": topo["c4"],
                "headSha": topo["c4"],
                "event": "pull_request",
                "status": "completed",
                "conclusion": "success",
                "path": self.WORKFLOW_PATH,
                "head_branch": self.FEATURE_BRANCH,
                "headBranch": self.FEATURE_BRANCH,
                "pull_requests": [],
                "repository": {"full_name": self.CANONICAL_REPO},
                "jobs": [
                    {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                    {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
                ],
            }
            pr_api_sim = self._make_pr_api(
                pr_head_sha=topo["c4"],
                number=16,
                merged=True,
                merge_commit_sha=merge_sha,
            )
            ls_remote = f"{tag_obj_sha}\trefs/tags/{rel_tag}\n{merge_sha}\trefs/tags/{rel_tag}^{{}}\n"
            st_rel, errs_rel, _ = verify_github_ci_runs(
                released_ev,
                project_root=topo["repo_dir"],
                simulate_data_map={
                    main_run_id: main_run_sim,
                    pr_run_id: pr_run_sim,
                    "ls_remote": ls_remote,
                },
                simulate_pr_data_map={"16": pr_api_sim},
            )
            self.assertEqual(st_rel, "FAIL")
            self.assertTrue(any("PR_HEAD_CANDIDATE_MISMATCH" in e for e in errs_rel), errs_rel)

            # Direct verify_single_github_run with expected_pr_status=MERGED also refuses head.sha advancement
            st_single, errs_single, _ = verify_single_github_run(
                repo=self.CANONICAL_REPO,
                run_id=pr_run_id,
                expected_event="pull_request",
                expected_head_sha=topo["c2"],
                expected_head_branch=self.FEATURE_BRANCH,
                expected_pr_number=16,
                expected_base_ref="main",
                expected_pr_status="MERGED",
                simulate_data=self._make_pr_run(topo["c2"], run_id=pr_run_id),
                simulate_pr_data=pr_api_sim,
                project_root=topo["repo_dir"],
            )
            self.assertEqual(st_single, "FAIL")
            self.assertTrue(any("PR head.sha mismatch" in e for e in errs_single), errs_single)

    def test_t09_std018_and_historical_evidence_files_remain_byte_identical(self) -> None:
        import hashlib

        expected_canonical_hashes = {
            "std018-current-snapshot.json": "74f05b0d525bf2f9a6d9e7e811a080f6e14f71053c59baab5f651ff1a1c95276",
            "std019-final-release.json": "adc34420015d57f856f3d0eb1608b585937f6032d1224bcd6ca752c3e9fe2b20",
            "v3.0.0-reissue.json": "5453aa93037b1c9f17bfbd274e69b86c0293edf76bb6e03ef3540a876d7422ad",
            "v3.0.1.json": "a39a35dcd3061409bfa004a452d6e0bcd1cb0354a3497db963288ddb11f8ed2b",
            "v3.0.2.json": "6a6f052cad04a467c8fa897678a7c6799c7529f4a53deac4a12ba914be7ef3ea",
        }
        ev_dir = ROOT / "docs" / "release-evidence"
        for fname, exp_sha in expected_canonical_hashes.items():
            fpath = ev_dir / fname
            self.assertTrue(fpath.is_file(), f"Missing historical release evidence: {fpath}")
            raw_bytes = fpath.read_bytes()
            lf_sha = hashlib.sha256(raw_bytes.replace(b"\r\n", b"\n")).hexdigest().lower()
            self.assertEqual(lf_sha, exp_sha, f"Historical evidence '{fname}' LF-normalized content was modified!")

            blob_bytes = subprocess.check_output(
                ["git", "-C", str(ROOT), "show", f"HEAD:docs/release-evidence/{fname}"]
            )
            blob_sha = hashlib.sha256(blob_bytes).hexdigest().lower()
            self.assertEqual(blob_sha, exp_sha, f"Historical evidence '{fname}' Git blob was modified!")

            porcelain = subprocess.check_output(
                ["git", "-C", str(ROOT), "status", "--porcelain", "--", f"docs/release-evidence/{fname}"],
                text=True,
                encoding="utf-8",
            ).strip()
            self.assertEqual(porcelain, "", f"Historical evidence '{fname}' has uncommitted modifications: {porcelain}")

    def test_t10_four_official_release_evidence_files_still_pass(self) -> None:
        ev_dir = ROOT / "docs" / "release-evidence"
        official_specs = [
            ("std019-final-release.json", True, "a6d3284e14c609d8284f2812c206e913a00a0c07", "fix/std-016-merged-pr-run-evidence"),
            ("v3.0.0-reissue.json", False, "336114861b2c720106a6076956eef08c9cd6ded7", "feat/standards-baseline-sync-governance"),
            ("v3.0.1.json", True, "4bffd3b280002e54c15ba2731fc2a3e144962319", "fix/std-021-mainline-snapshot-first-parent"),
            ("v3.0.2.json", True, "ba39c93b4818e54b95b27e2c6565e36b3d676f0e", "fix/std-024-consumer-ci-provenance-hardening"),
        ]
        for fname, is_released, pr_head_sha, pr_head_ref in official_specs:
            with self.subTest(evidence=fname):
                ev_path = ev_dir / fname
                ok_load, errs_load, ev = load_release_evidence(ROOT, ev_path)
                self.assertTrue(ok_load, f"Failed to load {fname}: {errs_load}")
                assert ev is not None

                if is_released:
                    ok_rel, errs_rel, _ = is_verified_released_evidence(ROOT, ev_path, expected_version=ev["version"])
                    self.assertTrue(ok_rel, f"{fname} failed is_verified_released_evidence: {errs_rel}")

                pr_num = int(ev["pr_number"])
                pr_id = str(ev["pr_run_id"])
                push_id = str(ev.get("main_ci_run_id") or ev["push_run_id"])
                sim_data_map: dict[str, Any] = {
                    push_id: {
                        "id": int(push_id),
                        "head_sha": ev["last_verified_ci_commit"],
                        "headSha": ev["last_verified_ci_commit"],
                        "event": "push",
                        "status": "completed",
                        "conclusion": "success",
                        "path": self.WORKFLOW_PATH,
                        "head_branch": ev["push_head_branch"],
                        "headBranch": ev["push_head_branch"],
                        "repository": {"full_name": self.CANONICAL_REPO},
                        "jobs": [
                            {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                            {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
                        ]
                        + (
                            [{"name": "Publish Standards Tag after main CI", "status": "completed", "conclusion": "success"}]
                            if is_released
                            else []
                        ),
                    },
                    pr_id: {
                        "id": int(pr_id),
                        "head_sha": pr_head_sha,
                        "headSha": pr_head_sha,
                        "event": "pull_request",
                        "status": "completed",
                        "conclusion": "success",
                        "path": self.WORKFLOW_PATH,
                        "head_branch": pr_head_ref,
                        "headBranch": pr_head_ref,
                        "pull_requests": [],
                        "repository": {"full_name": self.CANONICAL_REPO},
                        "jobs": [
                            {"name": "Validate (ubuntu-latest)", "status": "completed", "conclusion": "success"},
                            {"name": "Validate (windows-latest)", "status": "completed", "conclusion": "success"},
                        ],
                    },
                }
                pr_api_payload: dict[str, Any] = {
                    "number": pr_num,
                    "state": "closed",
                    "draft": False,
                    "merged": True,
                    "merged_at": "2026-11-25T06:19:53Z",
                    "merged_by": {"login": "xiefeifeihu"},
                    "base": {"ref": "main", "repo": {"full_name": self.CANONICAL_REPO}},
                    "head": {"ref": pr_head_ref, "sha": pr_head_sha},
                }
                if is_released:
                    pr_api_payload["merge_commit_sha"] = ev["peeled_commit"]
                    sim_data_map["ls_remote"] = (
                        f"{ev['tag_object_sha']}\trefs/tags/{ev['release_tag']}\n"
                        f"{ev['peeled_commit']}\trefs/tags/{ev['release_tag']}^{{}}\n"
                    )

                st, errs, det = verify_github_ci_runs(
                    ev,
                    project_root=ROOT,
                    simulate_data_map=sim_data_map,
                    simulate_pr_data_map={str(pr_num): pr_api_payload},
                )
                self.assertEqual(st, "PASS", f"{fname} failed verify_github_ci_runs: {errs}")
                self.assertEqual(errs, [])
                if is_released:
                    self.assertFalse(det["pr_ci_run"].get("historical_pr_head_advanced"))
                else:
                    self.assertFalse(det.get("historical_pr_head_advanced"))

    def _create_remote_only_commit(self, base_tmp: Path, name: str = "remote_only_repo") -> str:
        """Create a real commit in a separate temp Git repo so its SHA is absent from topo['repo_dir']."""
        remote_dir = base_tmp / name
        remote_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", str(remote_dir)], capture_output=True, check=True)
        self._git(remote_dir, "config", "user.email", "test@standards.local")
        self._git(remote_dir, "config", "user.name", "Standards Test")
        (remote_dir / "remote.txt").write_text(f"remote commit in {name}\n", encoding="utf-8")
        self._git(remote_dir, "add", "remote.txt")
        self._git(remote_dir, "commit", "-m", f"remote commit {name}")
        return self._git(remote_dir, "rev-parse", "HEAD")

    @staticmethod
    def _selective_subprocess_run_factory(
        *,
        gh_returncode: int = 1,
        gh_stdout: str = "",
        gh_stderr: str = "gh: Not Found (HTTP 404)",
    ):
        """Wrap real subprocess.run so git commands execute normally while gh CLI calls are controlled."""
        real_run = subprocess.run

        def _wrapped(cmd, *args, **kwargs):
            if isinstance(cmd, (list, tuple)) and cmd and str(cmd[0]) == "gh":
                return subprocess.CompletedProcess(
                    args=cmd,
                    returncode=gh_returncode,
                    stdout=gh_stdout,
                    stderr=gh_stderr,
                )
            return real_run(cmd, *args, **kwargs)

        return _wrapped

    def test_t11_compare_api_http_404_returns_not_verifiable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            topo = self._create_temp_git_repo_with_history(tmp_path)
            remote_only_sha = self._create_remote_only_commit(tmp_path)
            sub_run_404 = self._selective_subprocess_run_factory(
                gh_returncode=1, gh_stdout="", gh_stderr="gh: Not Found (HTTP 404)"
            )

            def _raise_http_error(code: int, reason: str):
                def _opener(req, timeout=10):
                    url = getattr(req, "full_url", str(req))
                    raise urllib.error.HTTPError(url, code, reason, hdrs=None, fp=None)

                return _opener

            with (
                patch("tools.release_evidence._get_github_token", return_value="test-token"),
                patch("tools.release_evidence.urllib.request.urlopen", side_effect=_raise_http_error(404, "Not Found")),
                patch("tools.release_evidence.subprocess.run", side_effect=sub_run_404),
            ):
                cmp_ok, cmp_status, cmp_err = _query_compare_via_api_or_gh(
                    self.CANONICAL_REPO, topo["c2"], remote_only_sha
                )
                self.assertFalse(cmp_ok)
                self.assertIsNone(cmp_status)
                self.assertIn("404", cmp_err)

                anc_st, anc_errs = verify_commit_ancestry(
                    topo["repo_dir"],
                    topo["c2"],
                    remote_only_sha,
                    repository=self.CANONICAL_REPO,
                    allow_remote_compare=True,
                )
                self.assertEqual(anc_st, "NOT_VERIFIABLE", anc_errs)
                self.assertNotEqual(anc_st, "FAIL")
                self.assertNotEqual(anc_st, "PASS")

                st_run, errs_run, meta_run = verify_single_github_run(
                    repo=self.CANONICAL_REPO,
                    run_id=self.PR_RUN_ID,
                    expected_event="pull_request",
                    expected_head_sha=topo["c2"],
                    expected_head_branch=self.FEATURE_BRANCH,
                    expected_pr_number=self.PR_NUMBER,
                    expected_base_ref="main",
                    expected_pr_status="DRAFT",
                    simulate_data=self._make_pr_run(topo["c2"]),
                    simulate_pr_data=self._make_pr_api(pr_head_sha=remote_only_sha, merged=True),
                    project_root=topo["repo_dir"],
                )
                self.assertEqual(st_run, "NOT_VERIFIABLE", errs_run)
                self.assertEqual(meta_run.get("historical_pr_ancestry_status"), "NOT_VERIFIABLE")
                self.assertFalse(meta_run.get("historical_pr_head_advanced"))

            # Also verify HTTP 403, HTTP 429, and network URLError map to NOT_VERIFIABLE when gh fallback fails
            for label, exc_to_raise in (
                ("http_403", urllib.error.HTTPError("https://api.github.com/compare", 403, "Forbidden", hdrs=None, fp=None)),
                ("http_429", urllib.error.HTTPError("https://api.github.com/compare", 429, "Too Many Requests", hdrs=None, fp=None)),
                ("url_error", urllib.error.URLError("network down")),
            ):
                with self.subTest(case=label):
                    with (
                        patch("tools.release_evidence._get_github_token", return_value="test-token"),
                        patch("tools.release_evidence.urllib.request.urlopen", side_effect=exc_to_raise),
                        patch("tools.release_evidence.subprocess.run", side_effect=sub_run_404),
                    ):
                        anc_st_err, anc_errs_err = verify_commit_ancestry(
                            topo["repo_dir"],
                            topo["c2"],
                            remote_only_sha,
                            repository=self.CANONICAL_REPO,
                            allow_remote_compare=True,
                        )
                        self.assertEqual(anc_st_err, "NOT_VERIFIABLE", anc_errs_err)

    def test_t12_compare_api_http_200_missing_status_returns_not_verifiable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            topo = self._create_temp_git_repo_with_history(tmp_path)
            remote_only_sha = self._create_remote_only_commit(tmp_path)
            sub_run_fail = self._selective_subprocess_run_factory(gh_returncode=1, gh_stdout="", gh_stderr="unavailable")

            for payload in ({}, {"status": ""}, {"status": None}):
                with self.subTest(payload=payload):
                    with (
                        patch("tools.release_evidence._get_github_token", return_value="test-token"),
                        patch("tools.release_evidence.urllib.request.urlopen", return_value=FakeResponse(payload)),
                        patch("tools.release_evidence.subprocess.run", side_effect=sub_run_fail),
                    ):
                        anc_st, anc_errs = verify_commit_ancestry(
                            topo["repo_dir"],
                            topo["c2"],
                            remote_only_sha,
                            repository=self.CANONICAL_REPO,
                            allow_remote_compare=True,
                        )
                        self.assertEqual(anc_st, "NOT_VERIFIABLE", anc_errs)
                        self.assertNotEqual(anc_st, "FAIL")
                        self.assertNotEqual(anc_st, "PASS")

            with (
                patch("tools.release_evidence._get_github_token", return_value="test-token"),
                patch("tools.release_evidence.urllib.request.urlopen", return_value=FakeResponse({})),
                patch("tools.release_evidence.subprocess.run", side_effect=sub_run_fail),
            ):
                st_run, errs_run, meta_run = verify_single_github_run(
                    repo=self.CANONICAL_REPO,
                    run_id=self.PR_RUN_ID,
                    expected_event="pull_request",
                    expected_head_sha=topo["c2"],
                    expected_head_branch=self.FEATURE_BRANCH,
                    expected_pr_number=self.PR_NUMBER,
                    expected_base_ref="main",
                    expected_pr_status="DRAFT",
                    simulate_data=self._make_pr_run(topo["c2"]),
                    simulate_pr_data=self._make_pr_api(pr_head_sha=remote_only_sha, merged=True),
                    project_root=topo["repo_dir"],
                )
                self.assertEqual(st_run, "NOT_VERIFIABLE", errs_run)
                self.assertEqual(meta_run.get("historical_pr_ancestry_status"), "NOT_VERIFIABLE")

    def test_t13_compare_api_unknown_status_returns_not_verifiable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            topo = self._create_temp_git_repo_with_history(tmp_path)
            remote_only_sha = self._create_remote_only_commit(tmp_path)
            sub_run_fail = self._selective_subprocess_run_factory(gh_returncode=1, gh_stdout="", gh_stderr="unavailable")

            with (
                patch("tools.release_evidence._get_github_token", return_value="test-token"),
                patch(
                    "tools.release_evidence.urllib.request.urlopen",
                    return_value=FakeResponse({"status": "unknown_state"}),
                ),
                patch("tools.release_evidence.subprocess.run", side_effect=sub_run_fail),
            ):
                anc_st, anc_errs = verify_commit_ancestry(
                    topo["repo_dir"],
                    topo["c2"],
                    remote_only_sha,
                    repository=self.CANONICAL_REPO,
                    allow_remote_compare=True,
                )
                self.assertEqual(anc_st, "NOT_VERIFIABLE", anc_errs)
                self.assertNotEqual(anc_st, "FAIL")
                self.assertNotEqual(anc_st, "PASS")

                st_run, errs_run, meta_run = verify_single_github_run(
                    repo=self.CANONICAL_REPO,
                    run_id=self.PR_RUN_ID,
                    expected_event="pull_request",
                    expected_head_sha=topo["c2"],
                    expected_head_branch=self.FEATURE_BRANCH,
                    expected_pr_number=self.PR_NUMBER,
                    expected_base_ref="main",
                    expected_pr_status="DRAFT",
                    simulate_data=self._make_pr_run(topo["c2"]),
                    simulate_pr_data=self._make_pr_api(pr_head_sha=remote_only_sha, merged=True),
                    project_root=topo["repo_dir"],
                )
                self.assertEqual(st_run, "NOT_VERIFIABLE", errs_run)
                self.assertEqual(meta_run.get("historical_pr_ancestry_status"), "NOT_VERIFIABLE")

            # Defense-in-depth: even if _query_compare_via_api_or_gh returned an unknown status, classify as NOT_VERIFIABLE
            with (
                patch(
                    "tools.release_evidence._query_compare_via_api_or_gh",
                    return_value=(True, "unsupported_state", ""),
                ),
                patch("tools.release_evidence.subprocess.run", side_effect=sub_run_fail),
            ):
                anc_st_def, anc_errs_def = verify_commit_ancestry(
                    topo["repo_dir"],
                    topo["c2"],
                    remote_only_sha,
                    repository=self.CANONICAL_REPO,
                    allow_remote_compare=True,
                )
                self.assertEqual(anc_st_def, "NOT_VERIFIABLE", anc_errs_def)

    def test_t14_compare_api_behind_returns_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            topo = self._create_temp_git_repo_with_history(tmp_path)
            remote_only_sha = self._create_remote_only_commit(tmp_path)
            sub_run_fail = self._selective_subprocess_run_factory()

            with (
                patch("tools.release_evidence._get_github_token", return_value="test-token"),
                patch("tools.release_evidence.urllib.request.urlopen", return_value=FakeResponse({"status": "behind"})),
                patch("tools.release_evidence.subprocess.run", side_effect=sub_run_fail),
            ):
                anc_st, anc_errs = verify_commit_ancestry(
                    topo["repo_dir"],
                    topo["c2"],
                    remote_only_sha,
                    repository=self.CANONICAL_REPO,
                    allow_remote_compare=True,
                )
                self.assertEqual(anc_st, "FAIL", anc_errs)
                self.assertTrue(any("behind" in e for e in anc_errs), anc_errs)

                st_run, errs_run, meta_run = verify_single_github_run(
                    repo=self.CANONICAL_REPO,
                    run_id=self.PR_RUN_ID,
                    expected_event="pull_request",
                    expected_head_sha=topo["c2"],
                    expected_head_branch=self.FEATURE_BRANCH,
                    expected_pr_number=self.PR_NUMBER,
                    expected_base_ref="main",
                    expected_pr_status="DRAFT",
                    simulate_data=self._make_pr_run(topo["c2"]),
                    simulate_pr_data=self._make_pr_api(pr_head_sha=remote_only_sha, merged=True),
                    project_root=topo["repo_dir"],
                )
                self.assertEqual(st_run, "FAIL", errs_run)
                self.assertEqual(meta_run.get("historical_pr_ancestry_status"), "FAIL")
                self.assertFalse(meta_run.get("historical_pr_head_advanced"))

    def test_t15_compare_api_diverged_returns_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            topo = self._create_temp_git_repo_with_history(tmp_path)
            remote_only_sha = self._create_remote_only_commit(tmp_path)
            sub_run_fail = self._selective_subprocess_run_factory()

            with (
                patch("tools.release_evidence._get_github_token", return_value="test-token"),
                patch("tools.release_evidence.urllib.request.urlopen", return_value=FakeResponse({"status": "diverged"})),
                patch("tools.release_evidence.subprocess.run", side_effect=sub_run_fail),
            ):
                anc_st, anc_errs = verify_commit_ancestry(
                    topo["repo_dir"],
                    topo["c2"],
                    remote_only_sha,
                    repository=self.CANONICAL_REPO,
                    allow_remote_compare=True,
                )
                self.assertEqual(anc_st, "FAIL", anc_errs)
                self.assertTrue(any("diverged" in e for e in anc_errs), anc_errs)

                st_run, errs_run, meta_run = verify_single_github_run(
                    repo=self.CANONICAL_REPO,
                    run_id=self.PR_RUN_ID,
                    expected_event="pull_request",
                    expected_head_sha=topo["c2"],
                    expected_head_branch=self.FEATURE_BRANCH,
                    expected_pr_number=self.PR_NUMBER,
                    expected_base_ref="main",
                    expected_pr_status="DRAFT",
                    simulate_data=self._make_pr_run(topo["c2"]),
                    simulate_pr_data=self._make_pr_api(pr_head_sha=remote_only_sha, merged=True),
                    project_root=topo["repo_dir"],
                )
                self.assertEqual(st_run, "FAIL", errs_run)
                self.assertEqual(meta_run.get("historical_pr_ancestry_status"), "FAIL")
                self.assertFalse(meta_run.get("historical_pr_head_advanced"))

    def test_t16_compare_api_ahead_returns_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            topo = self._create_temp_git_repo_with_history(tmp_path)
            remote_only_sha = self._create_remote_only_commit(tmp_path)
            sub_run_fail = self._selective_subprocess_run_factory()

            with (
                patch("tools.release_evidence._get_github_token", return_value="test-token"),
                patch("tools.release_evidence.urllib.request.urlopen", return_value=FakeResponse({"status": "ahead"})),
                patch("tools.release_evidence.subprocess.run", side_effect=sub_run_fail),
            ):
                anc_st, anc_errs = verify_commit_ancestry(
                    topo["repo_dir"],
                    topo["c2"],
                    remote_only_sha,
                    repository=self.CANONICAL_REPO,
                    allow_remote_compare=True,
                )
                self.assertEqual(anc_st, "PASS", anc_errs)
                self.assertEqual(anc_errs, [])

                st_run, errs_run, meta_run = verify_single_github_run(
                    repo=self.CANONICAL_REPO,
                    run_id=self.PR_RUN_ID,
                    expected_event="pull_request",
                    expected_head_sha=topo["c2"],
                    expected_head_branch=self.FEATURE_BRANCH,
                    expected_pr_number=self.PR_NUMBER,
                    expected_base_ref="main",
                    expected_pr_status="DRAFT",
                    simulate_data=self._make_pr_run(topo["c2"]),
                    simulate_pr_data=self._make_pr_api(pr_head_sha=remote_only_sha, merged=True),
                    project_root=topo["repo_dir"],
                )
                self.assertEqual(st_run, "PASS", errs_run)
                self.assertEqual(errs_run, [])
                self.assertEqual(meta_run.get("historical_pr_ancestry_status"), "PASS")
                self.assertTrue(meta_run.get("historical_pr_head_advanced"))

    def test_t17_compare_api_identical_returns_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            topo = self._create_temp_git_repo_with_history(tmp_path)
            remote_only_sha = self._create_remote_only_commit(tmp_path)
            empty_repo_dir = tmp_path / "empty_git_repo"
            empty_repo_dir.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "init", str(empty_repo_dir)], capture_output=True, check=True)
            sub_run_fail = self._selective_subprocess_run_factory()

            with (
                patch("tools.release_evidence._get_github_token", return_value="test-token"),
                patch("tools.release_evidence.urllib.request.urlopen", return_value=FakeResponse({"status": "identical"})),
                patch("tools.release_evidence.subprocess.run", side_effect=sub_run_fail),
            ):
                anc_st, anc_errs = verify_commit_ancestry(
                    topo["repo_dir"],
                    topo["c2"],
                    remote_only_sha,
                    repository=self.CANONICAL_REPO,
                    allow_remote_compare=True,
                )
                self.assertEqual(anc_st, "PASS", anc_errs)
                self.assertEqual(anc_errs, [])

                # Also verify when neither commit exists in an empty real Git repo
                anc_st_empty, anc_errs_empty = verify_commit_ancestry(
                    empty_repo_dir,
                    topo["c2"],
                    remote_only_sha,
                    repository=self.CANONICAL_REPO,
                    allow_remote_compare=True,
                )
                self.assertEqual(anc_st_empty, "PASS", anc_errs_empty)
                self.assertEqual(anc_errs_empty, [])

                st_run, errs_run, meta_run = verify_single_github_run(
                    repo=self.CANONICAL_REPO,
                    run_id=self.PR_RUN_ID,
                    expected_event="pull_request",
                    expected_head_sha=topo["c2"],
                    expected_head_branch=self.FEATURE_BRANCH,
                    expected_pr_number=self.PR_NUMBER,
                    expected_base_ref="main",
                    expected_pr_status="DRAFT",
                    simulate_data=self._make_pr_run(topo["c2"]),
                    simulate_pr_data=self._make_pr_api(pr_head_sha=remote_only_sha, merged=True),
                    project_root=topo["repo_dir"],
                )
                self.assertEqual(st_run, "PASS", errs_run)
                self.assertEqual(errs_run, [])
                self.assertEqual(meta_run.get("historical_pr_ancestry_status"), "PASS")
                self.assertTrue(meta_run.get("historical_pr_head_advanced"))


if __name__ == "__main__":
    unittest.main()
