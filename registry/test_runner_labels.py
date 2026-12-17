#!/usr/bin/env python3
"""Where the reusable workflows of this repo run (issue #80).

`add-issue-to-project.yml` and `pr-review-status.yml` are called from ~75 jobs in the
org's private repos and are sub-minute jobs, which GitHub-hosted runners bill as a whole
minute each. They run on the always-warm `innogando-ci` runners instead. This repo is
public, so it cannot use that (private-only) runner group and keeps its own callers and
its own workflows on hosted runners. These tests read the shipped YAML:
- every `workflow_call` workflow takes its runner from a `runner` input defaulting to
  `innogando-ci`, so a caller that cannot use that group can override it;
- this repo's own callers of those workflows pass a hosted label;
- no job of this repo asks for `innogando-ci` directly (it would queue forever here);
- no workflow of this repo is triggered by `pull_request_target`.

Needs PyYAML. No network.
"""

import glob
import os
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, ".github", "workflows")
HOSTED_PREFIXES = ("ubuntu-", "macos-", "windows-")


def load(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def all_workflows():
    return [(os.path.basename(p), load(p)) for p in sorted(glob.glob(os.path.join(WORKFLOWS, "*.yml")))]


def triggers(doc):
    # PyYAML (YAML 1.1) reads the bare key `on` as the boolean True.
    on = doc.get("on", doc.get(True)) or {}
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {name: None for name in on}
    return on


def reusables():
    return [(n, d) for n, d in all_workflows() if "workflow_call" in triggers(d)]


class ReusableWorkflowsTakeTheirRunner(unittest.TestCase):
    def test_the_two_known_reusables_are_found(self):
        names = [n for n, _ in reusables()]
        self.assertIn("add-issue-to-project.yml", names)
        self.assertIn("pr-review-status.yml", names)

    def test_runner_input_defaults_to_innogando_ci(self):
        for name, doc in reusables():
            with self.subTest(workflow=name):
                runner = (triggers(doc)["workflow_call"].get("inputs") or {}).get("runner")
                self.assertIsNotNone(runner, f"{name}: no `runner` input")
                self.assertEqual(runner["type"], "string")
                self.assertEqual(runner["default"], "innogando-ci")
                self.assertFalse(runner.get("required", False))

    def test_every_job_runs_on_the_runner_input(self):
        for name, doc in reusables():
            for job, body in doc["jobs"].items():
                with self.subTest(workflow=name, job=job):
                    self.assertEqual(body.get("runs-on"), "${{ inputs.runner }}")


class PublicRepoStaysHosted(unittest.TestCase):
    def test_own_callers_pass_a_hosted_runner(self):
        reusable_files = {n for n, _ in reusables()}
        for name, doc in all_workflows():
            for job, body in doc["jobs"].items():
                uses = body.get("uses", "")
                target = uses.split("@")[0].rsplit("/", 1)[-1]
                if target in reusable_files:
                    with self.subTest(workflow=name, job=job):
                        runner = (body.get("with") or {}).get("runner", "")
                        self.assertTrue(runner.startswith(HOSTED_PREFIXES),
                                        f"{name}/{job} calls {target} without a hosted `runner`")

    def test_no_own_job_runs_on_innogando_ci(self):
        reusable_files = {n for n, _ in reusables()}
        for name, doc in all_workflows():
            if name in reusable_files:
                continue  # the runner comes from the caller, checked above
            for job, body in doc["jobs"].items():
                if "uses" in body:
                    continue
                with self.subTest(workflow=name, job=job):
                    self.assertNotIn("innogando-ci", str(body.get("runs-on")))

    def test_no_workflow_uses_pull_request_target(self):
        # A public repo + a self-hosted label + pull_request_target is the classic
        # way to hand fork code a privileged runner. Keep it out of this repo.
        for name, doc in all_workflows():
            with self.subTest(workflow=name):
                self.assertNotIn("pull_request_target", triggers(doc))


if __name__ == "__main__":
    unittest.main()
