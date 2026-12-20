"""Std-031: Multi-AI Collaboration Governance & Tiered Pre-Authorized Release Contract Tests.

Covers:
1. STD-032 section 1.3.1 PERSONAL_LOCAL tiered pre-authorized release (TIER_1_APP_PATCH vs TIER_2_INFRA_OR_COST).
2. STD-034 section 17 multi-AI role division, single-task isolation, 8-line session header & safe fallback,
   and COMPACT_5_FACTS / copy-ready feedback prompt contract.
3. GEMINI.md thin-reference alignment without hardcoded drifting release version numbers.
4. Pure fail-closed policy evaluation helpers for 8-line task headers, missing-header fallback,
   pre-authorized release gating, and COMPACT_5_FACTS receipts.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STD_032_PATH = ROOT / "standards" / "13-git-release" / "STD-032-release-engineering-contract.md"
STD_034_PATH = ROOT / "standards" / "00-governance" / "STD-034-coding-agent-execution-governance.md"
AGENTS_PATH = ROOT / "AGENTS.md"
CLAUDE_PATH = ROOT / "CLAUDE.md"
GEMINI_PATH = ROOT / "GEMINI.md"
VERSION_PATH = ROOT / "VERSION"
LOCK_PATH = ROOT / "standards.lock.json"

REQUIRED_HEADER_KEYS = (
    "TASK_ID",
    "CHANGE_TIER",
    "AUTO_RELEASE_ON_VERIFY_PASS",
    "WORK_SCOPE",
    "FORBIDDEN_TOUCH",
    "RECEIPT_REQUIRED",
    "RECEIPT_FORMAT",
    "RETURN_TO_MAINLINE",
)

COMPACT_5_FACTS_KEYS = (
    "IDENTITY",
    "VERIFICATION",
    "CHANGES_AND_ROOT_CAUSE",
    "ROLLBACK_POINT",
    "BLOCKERS_AND_NEXT",
)

TIER_2_TRIGGERS = (
    "host_systemd",
    "host_network_or_bridge",
    "host_firewall",
    "cross_repo_write",
    "destructive_migration",
    "real_paid_model_call",
    "official_public_tag",
)


def parse_task_header(text: str) -> dict[str, str]:
    """Parse KEY=VALUE task header lines from a prompt block."""
    parsed: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key in REQUIRED_HEADER_KEYS:
            parsed[key] = value.strip()
    return parsed


def resolve_task_header_with_safe_fallback(
    raw_header: dict[str, str] | None,
    *,
    active_repo: str,
    signals: set[str] | None = None,
    owner_explicit_deploy_auth: bool = False,
    is_engineering_delivery: bool = True,
) -> dict[str, object]:
    """Apply STD-034 §17.3 & STD-032 §1.3.1 fail-closed defaults when header fields are omitted."""
    header = dict(raw_header or {})
    active_signals = set(signals or set())
    has_tier2_signal = bool(active_signals.intersection(TIER_2_TRIGGERS))

    declared_tier = header.get("CHANGE_TIER")
    if declared_tier not in ("TIER_1_APP_PATCH", "TIER_2_INFRA_OR_COST"):
        effective_tier = "TIER_2_INFRA_OR_COST" if has_tier2_signal else "TIER_1_APP_PATCH"
    else:
        effective_tier = "TIER_2_INFRA_OR_COST" if has_tier2_signal else declared_tier

    declared_auto = header.get("AUTO_RELEASE_ON_VERIFY_PASS")
    if declared_auto is None:
        requested_auto = owner_explicit_deploy_auth
    else:
        requested_auto = declared_auto.lower() == "true"

    # Fail-closed: TIER_2_INFRA_OR_COST MUST NEVER allow auto release even if header claims true.
    effective_auto_release = bool(requested_auto and effective_tier == "TIER_1_APP_PATCH")
    auto_release_blocked_reason = (
        "TIER_2_REQUIRES_TWO_STEP_OWNER_APPROVAL"
        if (requested_auto and effective_tier == "TIER_2_INFRA_OR_COST")
        else None
    )

    declared_receipt = header.get("RECEIPT_REQUIRED")
    if declared_receipt is None:
        receipt_required = is_engineering_delivery
    else:
        receipt_required = declared_receipt.lower() == "true"

    receipt_format = header.get("RECEIPT_FORMAT") or ("COMPACT_5_FACTS" if receipt_required else "NONE")

    return {
        "TASK_ID": header.get("TASK_ID") or "INFERRED-LOCAL-TASK",
        "CHANGE_TIER": effective_tier,
        "AUTO_RELEASE_ON_VERIFY_PASS": effective_auto_release,
        "WORK_SCOPE": header.get("WORK_SCOPE") or active_repo,
        "FORBIDDEN_TOUCH": header.get("FORBIDDEN_TOUCH") or "OTHER_REPOS,IMMUTABLE_TAGS",
        "RECEIPT_REQUIRED": receipt_required,
        "RECEIPT_FORMAT": receipt_format if receipt_required else "NONE",
        "RETURN_TO_MAINLINE": header.get("RETURN_TO_MAINLINE") or "NONE",
        "auto_release_blocked_reason": auto_release_blocked_reason,
    }


def evaluate_preauthorized_release(
    resolved_header: dict[str, object],
    *,
    verify_exit_code: int,
    secret_scan_exit_code: int,
    rollback_ready: bool,
) -> tuple[bool, str]:
    """Evaluate STD-032 §1.3.1 continuous merge-backup -> deploy -> smoke eligibility."""
    if resolved_header["CHANGE_TIER"] != "TIER_1_APP_PATCH":
        return False, "BLOCK_TIER_2_TWO_STEP_REQUIRED"
    if not resolved_header["AUTO_RELEASE_ON_VERIFY_PASS"]:
        return False, "STOP_AT_CANDIDATE_AUTO_RELEASE_FALSE"
    if verify_exit_code != 0:
        return False, "BLOCK_VERIFY_FAILED"
    if secret_scan_exit_code != 0:
        return False, "BLOCK_SECRET_SCAN_FAILED"
    if not rollback_ready:
        return False, "BLOCK_ROLLBACK_NOT_READY"
    return True, "ALLOW_CONTINUOUS_LOCAL_RELEASE"


def validate_compact_5_facts_receipt(receipt: dict[str, object]) -> list[str]:
    """Validate that a COMPACT_5_FACTS receipt includes all five non-empty facts."""
    errors: list[str] = []
    for key in COMPACT_5_FACTS_KEYS:
        val = receipt.get(key)
        if not val or (isinstance(val, str) and not val.strip()):
            errors.append(f"MISSING_OR_EMPTY:{key}")
    return errors


class TestStd031MultiAiCollaborationContract(unittest.TestCase):
    """Contract and pure-logic tests for Std-031 multi-AI collaboration governance."""

    def setUp(self) -> None:
        self.std032_text = STD_032_PATH.read_text(encoding="utf-8")
        self.std034_text = STD_034_PATH.read_text(encoding="utf-8")
        self.agents_text = AGENTS_PATH.read_text(encoding="utf-8")
        self.claude_text = CLAUDE_PATH.read_text(encoding="utf-8")
        self.gemini_text = GEMINI_PATH.read_text(encoding="utf-8")

    def test_std032_tiered_preauthorized_release_clauses(self) -> None:
        required_fragments = (
            '<a id="personal-local-tiered-preauthorization"></a>',
            "#### 1.3.1 `PERSONAL_LOCAL` 分级预授权发布机制",
            "TIER_1_APP_PATCH",
            "TIER_2_INFRA_OR_COST",
            "AUTO_RELEASE_ON_VERIFY_PASS=true",
            "AUTO_RELEASE_ON_VERIFY_PASS=false",
            ":prev",
            "STD-007",
            "exit_code=0",
            "merge-backup -> deploy -> smoke",
            "rollback",
            "systemd",
            "HUMAN_ACCEPTED",
            "两步制",
        )
        for fragment in required_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.std032_text)

    def test_std034_multi_ai_governance_clauses(self) -> None:
        required_fragments = (
            '<a id="multi-ai-collaboration-governance"></a>',
            "## 17. 多 AI 协作治理、会话任务头与回执反馈契约",
            "### 17.1 单任务单目标隔离原则",
            "### 17.2 多 AI 角色分工与能力边界",
            "### 17.3 标准 8 行会话任务头与缺省安全兜底",
            "### 17.4 固定回执与跨会话反馈提示词契约",
            "STD-020",
            "ChatGPT",
            "Antigravity",
            "Codex",
            "Windows/WSL/Playwright",
            "COMPACT_5_FACTS",
            ".artifacts/",
            "70 行",
            "可复制",
        )
        for fragment in required_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.std034_text)

        for key in REQUIRED_HEADER_KEYS:
            with self.subTest(header_key=key):
                self.assertIn(f"{key}=", self.std034_text)

        for fact in COMPACT_5_FACTS_KEYS:
            with self.subTest(receipt_fact=fact):
                self.assertIn(f"`{fact}`", self.std034_text)

    def test_gemini_thin_reference_synced_without_drifting_version(self) -> None:
        required_fragments = (
            "STD-032 §1.3.1",
            "STD-034 §17",
            "TIER_1_APP_PATCH",
            "TIER_2_INFRA_OR_COST",
            "AUTO_RELEASE_ON_VERIFY_PASS=true",
            "COMPACT_5_FACTS",
            "STD-020",
            "#personal-local-tiered-preauthorization",
            "#multi-ai-collaboration-governance",
        )
        for fragment in required_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.gemini_text)

        for key in REQUIRED_HEADER_KEYS:
            with self.subTest(gemini_header_key=key):
                self.assertIn(key, self.gemini_text)

        for fact in COMPACT_5_FACTS_KEYS:
            with self.subTest(gemini_fact=fact):
                self.assertIn(fact, self.gemini_text)

        # Thin reference section must not hardcode drifting repository version numbers.
        section_4_match = re.search(
            r"## 4\. 多 AI 协作治理.*?(?=\n## 5\.)",
            self.gemini_text,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(section_4_match)
        assert section_4_match is not None
        self.assertNotRegex(section_4_match.group(0), r"\bv?3\.\d+\.\d+\b")

    def test_candidate_branch_preserves_version_and_lock_baseline(self) -> None:
        from tools.standards_sync.core import parse_semver

        version_text = VERSION_PATH.read_text(encoding="utf-8").strip()
        lock_data = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
        if version_text == "3.2.2":
            self.assertEqual(lock_data["version"], "3.2.2")
            self.assertEqual(lock_data["tag"], "v3.2.2")
        else:
            self.assertGreaterEqual(parse_semver(version_text), (3, 3, 0))
            self.assertIn(lock_data["version"], ("3.2.2", version_text))
            self.assertEqual(lock_data["tag"], f"v{lock_data['version']}")

    def test_header_parser_and_fail_closed_tier2_override(self) -> None:
        valid_tier1_prompt = "\n".join(
            [
                "TASK_ID=HUB-HOTFIX-001",
                "CHANGE_TIER=TIER_1_APP_PATCH",
                "AUTO_RELEASE_ON_VERIFY_PASS=true",
                "WORK_SCOPE=D:\\Projects\\AI-Engineering-Hub",
                "FORBIDDEN_TOUCH=AI-KB,AI-Engineering-Standards",
                "RECEIPT_REQUIRED=true",
                "RECEIPT_FORMAT=COMPACT_5_FACTS",
                "RETURN_TO_MAINLINE=Std-030-F08-F11-VALIDATOR-HARDENING",
            ]
        )
        parsed = parse_task_header(valid_tier1_prompt)
        self.assertEqual(tuple(parsed.keys()), REQUIRED_HEADER_KEYS)
        resolved = resolve_task_header_with_safe_fallback(parsed, active_repo="AI-Engineering-Hub")
        self.assertEqual(resolved["CHANGE_TIER"], "TIER_1_APP_PATCH")
        self.assertTrue(resolved["AUTO_RELEASE_ON_VERIFY_PASS"])
        self.assertIsNone(resolved["auto_release_blocked_reason"])

        allowed, reason = evaluate_preauthorized_release(
            resolved,
            verify_exit_code=0,
            secret_scan_exit_code=0,
            rollback_ready=True,
        )
        self.assertTrue(allowed)
        self.assertEqual(reason, "ALLOW_CONTINUOUS_LOCAL_RELEASE")

        # Negative: verify or secret scan non-zero MUST block release.
        for v_code, s_code, rb, expected in (
            (1, 0, True, "BLOCK_VERIFY_FAILED"),
            (0, 1, True, "BLOCK_SECRET_SCAN_FAILED"),
            (0, 0, False, "BLOCK_ROLLBACK_NOT_READY"),
        ):
            ok, why = evaluate_preauthorized_release(
                resolved,
                verify_exit_code=v_code,
                secret_scan_exit_code=s_code,
                rollback_ready=rb,
            )
            self.assertFalse(ok)
            self.assertEqual(why, expected)

        # Negative: TIER_2_INFRA_OR_COST claiming AUTO_RELEASE_ON_VERIFY_PASS=true MUST fail closed.
        unsafe_tier2 = dict(parsed, CHANGE_TIER="TIER_2_INFRA_OR_COST", AUTO_RELEASE_ON_VERIFY_PASS="true")
        resolved_tier2 = resolve_task_header_with_safe_fallback(unsafe_tier2, active_repo="AI-Engineering-Hub")
        self.assertEqual(resolved_tier2["CHANGE_TIER"], "TIER_2_INFRA_OR_COST")
        self.assertFalse(resolved_tier2["AUTO_RELEASE_ON_VERIFY_PASS"])
        self.assertEqual(
            resolved_tier2["auto_release_blocked_reason"],
            "TIER_2_REQUIRES_TWO_STEP_OWNER_APPROVAL",
        )
        ok_t2, why_t2 = evaluate_preauthorized_release(
            resolved_tier2,
            verify_exit_code=0,
            secret_scan_exit_code=0,
            rollback_ready=True,
        )
        self.assertFalse(ok_t2)
        self.assertEqual(why_t2, "BLOCK_TIER_2_TWO_STEP_REQUIRED")

    def test_missing_header_safe_fallback_and_tier2_escalation(self) -> None:
        # Plain natural-language request with no header defaults to AUTO_RELEASE_ON_VERIFY_PASS=false.
        inferred = resolve_task_header_with_safe_fallback(
            None,
            active_repo="AI-Engineering-Standards",
            signals=set(),
            owner_explicit_deploy_auth=False,
        )
        self.assertEqual(inferred["CHANGE_TIER"], "TIER_1_APP_PATCH")
        self.assertFalse(inferred["AUTO_RELEASE_ON_VERIFY_PASS"])
        self.assertTrue(inferred["RECEIPT_REQUIRED"])
        self.assertEqual(inferred["RECEIPT_FORMAT"], "COMPACT_5_FACTS")

        # Any TIER_2 signal (e.g. systemd/bridge/cross-repo/paid/tag) escalates even if header claims TIER_1.
        for trigger in TIER_2_TRIGGERS:
            with self.subTest(trigger=trigger):
                escalated = resolve_task_header_with_safe_fallback(
                    {"CHANGE_TIER": "TIER_1_APP_PATCH", "AUTO_RELEASE_ON_VERIFY_PASS": "true"},
                    active_repo="AI-Engineering-Hub",
                    signals={trigger},
                )
                self.assertEqual(escalated["CHANGE_TIER"], "TIER_2_INFRA_OR_COST")
                self.assertFalse(escalated["AUTO_RELEASE_ON_VERIFY_PASS"])

    def test_compact_5_facts_receipt_validation(self) -> None:
        good_receipt = {
            "IDENTITY": "TASK_ID=Std-031, branch=feat/std-031-multi-ai-collab-governance, HEAD=abc",
            "VERIFICATION": "6/6 official validators exit_code=0",
            "CHANGES_AND_ROOT_CAUSE": "Updated STD-032, STD-034, GEMINI.md, baseline, tests",
            "ROLLBACK_POINT": "main @ 91b13230e8be2866866b55f15f982ecf0c67d6fc",
            "BLOCKERS_AND_NEXT": "NONE; return to Std-030-F08-F11-VALIDATOR-HARDENING",
        }
        self.assertEqual(validate_compact_5_facts_receipt(good_receipt), [])

        for missing_key in COMPACT_5_FACTS_KEYS:
            with self.subTest(missing_key=missing_key):
                bad_receipt = dict(good_receipt)
                bad_receipt[missing_key] = ""
                errors = validate_compact_5_facts_receipt(bad_receipt)
                self.assertEqual(errors, [f"MISSING_OR_EMPTY:{missing_key}"])

    def test_agents_claude_gemini_cross_entrypoint_consistency_and_guidance_hygiene(self) -> None:
        from tools.standards_sync.core import scan_consumer_guidance_files

        # 1. Consumer guidance scan must pass with zero hardcoded version/SHA/machine-path findings
        scan_report = scan_consumer_guidance_files(ROOT)
        self.assertEqual(scan_report["missing"], [])
        self.assertEqual(scan_report["hardcoded"], [], scan_report["findings"])
        self.assertEqual(scan_report["findings"], [])

        # 2. Coordinator single-writer rule, Owner sole approval, tiered pre-auth, and COMPACT_5_FACTS across entrypoints
        for label, txt in (
            ("STD-034", self.std034_text),
            ("AGENTS.md", self.agents_text),
            ("CLAUDE.md", self.claude_text),
            ("GEMINI.md", self.gemini_text),
        ):
            with self.subTest(entrypoint=label):
                self.assertIn("TIER_1_APP_PATCH", txt if label != "STD-034" else self.std034_text)
                self.assertIn("COMPACT_5_FACTS", txt)
                self.assertIn("@coordinator", txt)
                self.assertIn("Owner", txt)

        for key in REQUIRED_HEADER_KEYS:
            with self.subTest(agents_header_key=key):
                self.assertIn(key, self.agents_text)

        for fact in COMPACT_5_FACTS_KEYS:
            with self.subTest(agents_fact=fact):
                self.assertIn(fact, self.agents_text)

    def test_d2_owner_independence_and_zero_forged_or_fixture_approvals_in_governance_docs(self) -> None:
        # Synthetic approval signer tokens must NEVER leak into non-test tracked governance documents
        for folder in (ROOT / "docs", ROOT / "standards", ROOT / "templates"):
            for p in sorted(folder.rglob("*")):
                if not p.is_file() or p.suffix not in (".md", ".json", ".yaml", ".yml"):
                    continue
                if p == STD_034_PATH:
                    # STD-034 §17.2 explicitly mentions `isolated-test-signer` in a MUST NOT prohibition clause
                    continue
                txt = p.read_text(encoding="utf-8", errors="replace")
                self.assertNotIn("isolated-test-signer", txt, f"Synthetic test fixture leaked into {p}")

        # Candidate proposals and formal docs with YAML frontmatter must not forge OWNER_APPROVED / AI_APPROVED without durable evidence
        aikb_prop = (ROOT / "docs" / "proposals" / "PROPOSAL-AIKB-CANDIDATE-STANDARDS-FEEDBACK-ASSESSMENT.md").read_text(
            encoding="utf-8"
        )
        self.assertIn('status: "CANDIDATE"', aikb_prop)
        self.assertIn('approval_status: "NOT_SUBMITTED"', aikb_prop)

        for doc_path in sorted((ROOT / "docs").rglob("*.md")):
            txt = doc_path.read_text(encoding="utf-8")
            if txt.startswith("---\n"):
                fm_end = txt.find("\n---\n", 4)
                if fm_end > 0:
                    frontmatter = txt[4:fm_end]
                    m_ref = re.search(r'^approval_evidence_ref:\s*(.+)$', frontmatter, flags=re.M)
                    ref_val = (m_ref.group(1).strip().strip('"').strip("'") if m_ref else "null")
                    has_durable_ref = bool(ref_val and ref_val != "null" and not ref_val.startswith(".artifacts/"))
                    if not has_durable_ref:
                        self.assertNotIn('approval_status: "OWNER_APPROVED"', frontmatter, f"Forged OWNER_APPROVED in {doc_path}")
                        self.assertNotIn('approval_status: "AI_APPROVED"', frontmatter, f"Forged AI_APPROVED in {doc_path}")
                        self.assertNotIn('approval_status: "HUMAN_ACCEPTED"', frontmatter, f"Forged HUMAN_ACCEPTED in {doc_path}")

    def test_zero_conflicting_legacy_12_stage_ceremony_against_personal_local(self) -> None:
        # Unqualified mandate requiring all repos/modes to execute 12 stages or remote CI must not remain in STD-032
        self.assertNotIn(
            "AI 平台所有受管工程仓库在执行生产版本发布时 **MUST** 完整覆盖以下 12 个标准阶段",
            self.std032_text,
        )
        self.assertNotIn(
            "所有模式均必须从受信远端 GitHub API 校验目标 main Commit 与对应远端 CI",
            self.std032_text,
        )
        self.assertIn("按 §1.3 适用优先级免除 12 阶段与七组门禁仪式", self.std032_text)
        self.assertIn("12 阶段完整发布流水线与日常验收包要求不适用", self.agents_text)


if __name__ == "__main__":
    unittest.main()
