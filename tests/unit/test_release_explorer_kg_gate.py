"""Release preflight KG gate: a release is cut only against a traceable
production KG build (no -dirty stamp, no dev version, production role)."""
import importlib.util
from pathlib import Path

import pytest

_SCRIPT = (Path(__file__).resolve().parents[2]
           / ".claude" / "skills" / "release-explorer" / "release_explorer.py")
_spec = importlib.util.spec_from_file_location("release_explorer", _SCRIPT)
release_explorer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_explorer)

kg_release_problems = release_explorer.kg_release_problems

_GOOD = {"version": "0.1.0-alpha.10", "git_sha_short": "4d813be3",
         "deployment_role": "production"}


def test_release_build_passes():
    assert kg_release_problems(_GOOD) == []


@pytest.mark.parametrize("override, needle", [
    ({"git_sha_short": "4d813be3-dirty"}, "-dirty"),
    ({"version": "0.0.0-dev"}, "0.0.0-dev"),
    ({"deployment_role": "local-dev"}, "local-dev"),
    ({"deployment_role": None}, "deployment_role"),
    ({"version": None}, "version"),
])
def test_each_problem_is_named(override, needle):
    problems = kg_release_problems({**_GOOD, **override})
    assert len(problems) == 1
    assert needle in problems[0]


def test_dev_dirty_local_build_reports_all_three():
    problems = kg_release_problems({"version": "0.0.0-dev",
                                    "git_sha_short": "4d813be3-dirty",
                                    "deployment_role": "local-dev"})
    assert len(problems) == 3


def test_missing_schema_info_is_a_problem():
    assert kg_release_problems(None) != []
