"""Std-029: a signed-off local-mode release still binds real Git and CI identities."""
import json
import tempfile
import unittest
from pathlib import Path

from tools.release_evidence import (
    is_verified_released_evidence, load_release_evidence,
    resolve_release_evidence_path, verify_github_ci_runs,
)

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "docs/release-evidence/v3.1.0.json"


class PersonalReleaseEvidence(unittest.TestCase):
    def setUp(self):
        self.ev = json.loads(PATH.read_text(encoding="utf-8"))

    def test_current_evidence_and_immutable_tag(self):
        version = (ROOT / "VERSION").read_text().strip()
        if version == "3.1.0":
            self.assertEqual(resolve_release_evidence_path(ROOT), PATH)
        ok, errors, ev = is_verified_released_evidence(ROOT, PATH, expected_version="3.1.0")
        self.assertTrue(ok, errors)
        self.assertEqual(ev["peeled_commit"], "a7fbbb90507519ac089ca9a805113e583d149249")
        self.assertEqual(ev["tag_object_sha"], "fae1ecb5a2d992acaedae2eccd3b175966d5966c")
        self.assertEqual(ev["main_ci_run_id"], "49231914822")
        self.assertEqual(ev["test_count"], 382)

    def test_reject_false_identity_and_partial_success(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / PATH.name
            for key, val in (("pr_number", 16), ("pr_run_id", "123"), ("pr_merged", True),
                             ("pr_merged_by", "someone"), ("release_profile", "HIGH_ASSURANCE"),
                             ("ci_status", "FAIL"), ("windows_status", "FAIL"), ("test_failed", 1),
                             ("push_head_branch", "topic"), ("candidate_commit", "b"*40),
                             ("last_verified_ci_commit", "a"*40), ("main_ci_run_id", "999")):
                with self.subTest(key=key):
                    p.write_text(json.dumps(dict(self.ev, **{key: val})), encoding="utf-8")
                    self.assertFalse(load_release_evidence(ROOT, p)[0])

    def test_main_and_tag_required_without_pr(self):
        # Synthetic API responses for contract tests only.
        e = self.ev
        run = dict(repository={"full_name": e["repository"]}, id=int(e["main_ci_run_id"]),
                   head_branch="main", head_sha=e["peeled_commit"], event="push",
                   path=".github/workflows/standards-ci.yml", status="completed", conclusion="success",
                   jobs=[dict(name=name, id=int(e[key]), status="completed", conclusion="success")
                         for name, key in [("Ubuntu", "ubuntu_job"), ("Windows", "windows_job"),
                                           ("Publish Standards Tag", "tag_publish_job")]])
        refs = (e["tag_object_sha"]+"\trefs/tags/v3.1.0\n"
                +e["peeled_commit"]+"\trefs/tags/v3.1.0^{}\n")
        def verify(refs):
            return verify_github_ci_runs(e, project_root=ROOT,
                simulate_data_map={e["main_ci_run_id"]: run, "ls_remote": refs})
        status, errors, details = verify(refs)
        self.assertEqual(status, "PASS", errors)
        self.assertEqual(details["chains"]["chain_b_pr_ci"], "NOT_APPLICABLE")
        self.assertEqual(details["chains"]["chain_c_pr_merge"], "NOT_APPLICABLE")
        self.assertEqual(verify(refs.replace(e["peeled_commit"], "c"*40))[0], "FAIL")
        run["jobs"][0]["id"] += 1
        self.assertEqual(verify(refs)[0], "FAIL")
