#!/usr/bin/env python3
"""Tests for the routing resolver. Pure -- no network, no gh.

Runnable with pytest, or directly: `python3 registry/test_registry.py`.
The live-organisation checks are validate.py's job, not these.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import registry as reg  # noqa: E402
from validate import Report, check_client_facing  # noqa: E402

try:                                       # this file must run under bare python3
    import pytest
except ImportError:                        # pragma: no cover - env-dependent
    pytest = None


def _skip(reason: str) -> None:
    """Skip under pytest; a plain return is the best a bare runner can do."""
    if pytest is not None:
        pytest.skip(reason)

REGISTRY = reg.load()


def test_repo_default_area():
    d = reg.resolve(REGISTRY, "airflow")
    assert (d.skip, d.project, d.area) == (False, 9, "Data")


def test_porci_is_matched_by_its_real_capitalised_name():
    """Regression: the old shell list said `porci`, so `Porci` reached no board."""
    d = reg.resolve(REGISTRY, "Porci")
    assert (d.skip, d.project, d.area) == (False, 11, "Porci")


def test_repo_names_are_matched_exactly():
    d = reg.resolve(REGISTRY, "porci")
    assert d.skip and d.error, "a mis-cased name must fail loudly, not fall through"


def test_unregistered_repo_is_an_error_not_a_default():
    d = reg.resolve(REGISTRY, "some-repo-created-this-morning")
    assert d.skip and d.error
    assert "registry/repos.yml" in d.reason


def test_unlisted_ok_repo_skips_quietly():
    d = reg.resolve(REGISTRY, "brazo-laser")
    assert d.skip and not d.error


def test_label_overrides_the_repo_default():
    d = reg.resolve(REGISTRY, "rumi-api", ["infra"])
    assert (d.project, d.area, d.from_label) == (9, "Infra", True)


def test_label_is_ignored_when_the_area_is_not_on_that_board():
    """`data` names an Area only project 9 has, so it does nothing on #11.

    This used to be asserted with `rumi pro` on a #9 repo. Once "Rumi PRO" was
    added to #9 (2026-09-07) that stopped being an example of the rule, so the
    rule is now pinned from the other side.
    """
    d = reg.resolve(REGISTRY, "rumi-craft", ["data"])
    assert (d.project, d.area, d.from_label) == (11, "Firmware", False)


def test_rumi_pro_label_works_on_the_hardware_board():
    """Dead before the registry: the label existed only in the one excluded repo."""
    d = reg.resolve(REGISTRY, "rumi-pro", ["rumi pro"])
    assert (d.project, d.area, d.from_label) == (11, "Rumi PRO", True)


def test_rumi_pro_label_also_works_on_the_software_board():
    """Consequence of adding "Rumi PRO" to #9: the override now applies there too."""
    d = reg.resolve(REGISTRY, "rumi-api", ["rumi pro"])
    assert (d.project, d.area, d.from_label) == (9, "Rumi PRO", True)


def test_the_new_product_areas_are_reachable_as_repo_defaults():
    for repo, area in [("rumi-pro-api", "Rumi PRO"), ("corni-api", "Corni")]:
        d = reg.resolve(REGISTRY, repo)
        assert (d.project, d.area) == (9, area), repo


def test_label_precedence_is_declaration_order():
    d = reg.resolve(REGISTRY, "rumi-api", ["rumi", "data", "cowtrol"])
    assert d.area == "CoWtrol", "cowtrol is first in label_overrides"


def test_require_label_repo_skips_without_a_label():
    d = reg.resolve(REGISTRY, "management")
    assert d.skip and not d.error
    assert "require_label" in d.reason


def test_require_label_repo_routes_with_a_label():
    d = reg.resolve(REGISTRY, "management", ["data"])
    assert (d.skip, d.project, d.area) == (False, 9, "Data")


def test_every_declared_area_is_declared_for_its_own_project():
    for name, cfg in REGISTRY["repos"].items():
        area, project = cfg.get("area"), cfg.get("project")
        if area is None or project not in REGISTRY["areas"]:
            continue
        assert area in REGISTRY["areas"][project], f"{name}: {area!r} not on #{project}"


def test_every_label_override_names_an_area_of_some_project():
    known = {a for areas in REGISTRY["areas"].values() for a in areas}
    for label, area, *_colour in REGISTRY["label_overrides"]:
        assert area in known, f"label {label!r} maps to unknown area {area!r}"


def test_every_label_override_carries_a_hex_colour():
    """label-sync.yml creates these labels, so each needs a colour."""
    for label, _area, *colour in REGISTRY["label_overrides"]:
        assert colour and len(colour[0]) == 6, f"label {label!r} has no 6-digit colour"
        int(colour[0], 16)



def test_every_workflow_label_repo_is_registered_on_a_board():
    """label-sync.yml only visits registered #9/#11 repos; anything else is silently skipped."""
    for repo in REGISTRY["workflow_labels"]["repos"]:
        cfg = reg.entry(REGISTRY, repo)
        assert cfg is not None, f"workflow_labels repo {repo!r} is not registered"
        assert cfg.get("project") in (9, 11), f"{repo!r} is on no board"


def test_every_workflow_label_has_a_hex_colour_and_a_description():
    for label, colour, desc in REGISTRY["workflow_labels"]["labels"]:
        assert len(colour) == 6, f"label {label!r} has no 6-digit colour"
        int(colour, 16)
        assert desc and len(desc) <= 100, f"label {label!r}: GitHub caps descriptions at 100 chars"


def test_workflow_labels_never_shadow_an_area_label():
    """An area label routes issues; a workflow label must never be mistaken for one."""
    areas = {override[0] for override in REGISTRY["label_overrides"]}
    names = [lbl for lbl, *_ in REGISTRY["workflow_labels"]["labels"]]
    assert len(names) == len(set(names)), "duplicate workflow label"
    assert not areas & set(names), areas & set(names)

def test_every_area_on_every_board_is_reachable_by_label():
    """Adding an Area without a label override fails here.

    Without a label an Area can only be a repo default, so an issue in some other
    repo cannot be tagged into it -- `Corni` was in exactly that state until the
    `corni` label was added.
    """
    labelled = {area for _label, area, *_c in REGISTRY["label_overrides"]}
    for project, areas in REGISTRY["areas"].items():
        for area in areas:
            assert area in labelled, f"#{project} area {area!r} has no label override"


def test_a_label_never_moves_an_issue_between_boards():
    """`project` comes from the repo, never from a label."""
    for repo, cfg in REGISTRY["repos"].items():
        home = cfg.get("project")
        if home not in (9, 11):
            continue
        for label, _area, *_c in REGISTRY["label_overrides"]:
            d = reg.resolve(REGISTRY, repo, [label])
            if not d.skip:
                assert d.project == home, f"{repo}: label {label!r} moved it to #{d.project}"


def test_a_label_for_another_boards_area_is_ignored():
    assert reg.resolve(REGISTRY, "rumi-craft", ["data"]).area == "Firmware"
    assert reg.resolve(REGISTRY, "rumi-api", ["porci"]).area == "Rumi"


def test_the_json_fallback_matches_the_yaml():
    """The tools must run without PyYAML, and give the same answers.

    repos.json is generated and CI-checked for staleness, so reading it when
    PyYAML is missing is equivalent -- but only if the shape is normalised: export
    stringifies the project keys and writes label_overrides as objects.
    """
    if reg.yaml is None:
        _skip("PyYAML absent: only the fallback path is reachable")
        return
    saved = reg.yaml
    try:
        reg.yaml = None
        fallback = reg.load()
    finally:
        reg.yaml = saved

    assert set(fallback["areas"]) == set(REGISTRY["areas"])
    for project, areas in REGISTRY["areas"].items():
        assert fallback["areas"][project] == areas, project
    assert [list(override) for override in fallback["label_overrides"]] == [
        list(override) for override in REGISTRY["label_overrides"]
    ]
    assert fallback["repos"] == REGISTRY["repos"]
    assert fallback["workflow_labels"]["repos"] == REGISTRY["workflow_labels"]["repos"]
    assert [list(entry) for entry in fallback["workflow_labels"]["labels"]] == [
        list(entry) for entry in REGISTRY["workflow_labels"]["labels"]
    ]

    labels = [override[0] for override in REGISTRY["label_overrides"]]
    for repo in REGISTRY["repos"]:
        for label_set in [[]] + [[lbl] for lbl in labels]:
            assert reg.resolve(fallback, repo, label_set) == reg.resolve(
                REGISTRY, repo, label_set
            ), (repo, label_set)


def test_client_facing_must_be_a_boolean_not_a_string():
    rep = Report("text")
    check_client_facing(
        "bad-repo",
        {"project": 9, "area": "Infra", "platform": "required", "client_facing": "false"},
        rep,
    )
    assert rep.errors and "client_facing must be true or false" in rep.errors[0]
    assert not rep.warnings


def test_client_facing_true_and_false_are_accepted():
    for value in (True, False):
        rep = Report("text")
        check_client_facing(
            "ok-repo",
            {"project": 9, "area": "Infra", "platform": "required", "client_facing": value},
            rep,
        )
        assert not rep.errors and not rep.warnings, value


def test_client_facing_missing_emits_a_warning():
    rep = Report("text")
    check_client_facing(
        "new-repo",
        {"project": 9, "area": "Infra", "platform": "required"},
        rep,
    )
    assert not rep.errors
    assert rep.warnings and "missing client_facing" in rep.warnings[0]


def test_no_repo_is_both_registered_and_unlisted():
    assert not (set(REGISTRY["repos"]) & set(REGISTRY["unlisted_ok"]))


def test_every_registered_repo_resolves_or_skips_deliberately():
    for name in REGISTRY["repos"]:
        d = reg.resolve(REGISTRY, name)
        assert not d.error, f"{name}: {d.reason}"


if __name__ == "__main__":
    failures = 0
    for fname, fn in sorted(globals().items()):
        if not fname.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print(f"ok    {fname}")
        except AssertionError as exc:
            failures += 1
            print(f"FAIL  {fname}: {exc}")
        except BaseException as exc:                       # pytest.skip raises Skipped
            if type(exc).__name__ == "Skipped":
                print(f"skip  {fname}: {exc}")
            else:
                raise
    print(f"\n{failures} failure(s)")
    sys.exit(1 if failures else 0)
