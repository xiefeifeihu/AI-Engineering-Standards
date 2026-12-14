"""Synthetic records test validation only. No service is deployed."""
import os
from unittest.mock import patch
import tempfile
import unittest
from pathlib import Path

from tools.release_evidence import verify_candidate_pr_section
from tools.validate_personal_local import validate


class LocalContract(unittest.TestCase):
    def setUp(self):
        self.project = dict(id="sample", release_profile="PERSONAL_LOCAL", deployment_kind="SERVICE")
        names = "unit contract integration secrets browser merge push rollback_ready deploy health live core"
        self.record = dict(project_id="sample", previous_commit="b"*40, ui_changed=True,
                           read_only=True, health_path="/health",
                           runs=[dict(name=n, command=n, log_ref=n, exit_code=0) for n in names.split()])
        for field in ("head", "tested_commit", "remote_main", "build_commit", "live_commit"):
            self.record[field] = "a"*40

    def test_local_without_cloud_fields(self):
        validate(self.project, self.record)
        self.record["runs"].pop(4)
        with self.assertRaises(ValueError):
            validate(self.project, self.record)
        self.record.update(ui_changed=False, diff_ref="diff.log")
        validate(self.project, self.record)

    def test_fail_closed(self):
        for field, value in (("live_commit", "b"*40), ("read_only", False), ("human_accepted", True),
                             ("remote_main", ""), ("health_path", "/"), ("ui_changed", 1)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate(self.project, dict(self.record, **{field: value}))
        for profile in ("MAINTAINER_RELEASE", "HIGH_ASSURANCE", ""):
            with self.assertRaises(ValueError):
                validate(dict(self.project, release_profile=profile), self.record)
        for code in (1, False, None):
            self.record["runs"][0]["exit_code"] = code
            with self.assertRaises(ValueError):
                validate(self.project, self.record)

    def test_no_pr_is_candidate_only(self):
        section = "## 19. Candidate (CURRENT_CANDIDATE_PR)\n" + "\n".join(
            f"- (`{k}`)：`{v}`" for k, v in dict(
                candidate_version="9.0.0", candidate_pr_number="NOT_ASSIGNED",
                candidate_pr_status="NO_PR", PR_STATE="NO_PR", PR_DRAFT="false",
                candidate_pr_base="main", candidate_commit="a"*40, RELEASE_STATUS="CANDIDATE").items())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def check(text, strict=False):
                return verify_candidate_pr_section(text, "9.0.0", project_root=root,
                                                   verify_live_pr=True, apply_actions_policy=True, require_live_pr=strict)[0]
            manifest = root / "engineering-manifest.yaml"
            self.assertTrue(check(section))
            manifest.write_text("project: {release_profile: PERSONAL_LOCAL}", encoding="utf-8")
            with patch.dict(os.environ, GITHUB_ACTIONS="true", GITHUB_EVENT_NAME="push"):
                self.assertEqual(check(section), [])
                self.assertTrue(check(section, True))
                self.assertTrue(check(section.replace("NO_PR", "OPEN")))
            with patch.dict(os.environ, GITHUB_ACTIONS="true", GITHUB_EVENT_NAME="pull_request"):
                self.assertTrue(check(section))
            self.assertTrue(check(section, True))
            self.assertTrue(check(section.replace("NOT_ASSIGNED", "20")))
            self.assertTrue(check(section.replace("`CANDIDATE`", "`RELEASED`")))
            manifest.write_text("project: {release_profile: HIGH_ASSURANCE}", encoding="utf-8")
            self.assertTrue(check(section))
