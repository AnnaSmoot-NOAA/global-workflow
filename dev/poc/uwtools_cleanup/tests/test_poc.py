"""
Tests for the uwtools cleanup configuration PoC.

Run from dev/poc/uwtools_cleanup/ with the PoC env active: pytest tests
"""

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

POC = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(POC / "scripts"))

import compose  # noqa: E402

CASES = yaml.safe_load((POC / "layers" / "cases.yaml").read_text())
CASE = ("gfs", "gdas", "URSA")


def composed(outdir: Path, override: str | None = None) -> bool:
    """
    Compose CASE into outdir, optionally adding a highest-precedence layer given as YAML text.
    """
    layers_for = compose.layers_for
    if override:
        extra = outdir.parent / f"{outdir.name}-override.yaml"
        extra.write_text(override)
        compose.layers_for = lambda *a: layers_for(*a) + [extra]
    try:
        return compose.compose_case(*CASE, CASES, outdir)
    finally:
        compose.layers_for = layers_for


def test_all_cases_match_baseline(tmp_path):
    realized = tmp_path / "realized"
    scripts = POC / "scripts"
    subprocess.run([sys.executable, scripts / "compose.py", "-o", realized], check=True)
    subprocess.run([sys.executable, scripts / "compare.py", "--realized", realized], check=True)


def test_later_layer_overrides_earlier(tmp_path):
    assert composed(tmp_path / "out", "cleanup:\n  SELECTIVE_CLEANUP_MAX: 168\n")
    env = yaml.safe_load((tmp_path / "out/gfs/gdas/URSA.env.yaml").read_text())
    assert env["SELECTIVE_CLEANUP_MAX"] == "168"


def test_override_option_is_composed_last(tmp_path):
    compose.set_overrides([POC / "layers" / "test" / "short_windows.yaml"])
    try:
        assert compose.compose_case(*CASE, CASES, tmp_path / "out")
    finally:
        compose.set_overrides([])
    env = yaml.safe_load((tmp_path / "out/gfs/gdas/URSA.env.yaml").read_text())
    assert (env["SELECTIVE_CLEANUP_MIN"], env["SELECTIVE_CLEANUP_MAX"]) == ("6", "12")


def test_composition_is_reproducible(tmp_path):
    assert composed(tmp_path / "a") and composed(tmp_path / "b")
    for name in ("URSA.yaml", "URSA.env.yaml"):
        a, b = (tmp_path / x / "gfs/gdas" / name for x in ("a", "b"))
        assert a.read_text() == b.read_text()


@pytest.mark.parametrize(
    "override",
    [
        pytest.param("cleanup:\n  CLEANUP_COM: MAYBE\n", id="bad-enum"),
        pytest.param("cleanup:\n  RTOFS_CLEANUP: -1\n", id="negative-hours"),
        pytest.param("cleanup:\n  SELECTIVE_CLEANUP_MAX: '144'\n", id="string-not-int"),
        pytest.param("cleanup:\n  selective_exclude: ['*a*, *b*']\n", id="comma-in-pattern"),
        pytest.param("resources:\n  walltime: 15 minutes\n", id="bad-walltime"),
        pytest.param("resources:\n  memory: lots\n", id="bad-memory"),
        pytest.param("resources:\n  walltime: !remove\n", id="missing-required"),
        pytest.param("cleanup:\n  SELECTIVE_CLEANUP_MIN: 200\n", id="min-greater-than-max"),
        pytest.param("cleanup:\n  MY_OPTION: [a, b]\n", id="unknown-key-not-exportable"),
    ],
)
def test_invalid_config_is_rejected(tmp_path, override):
    assert not composed(tmp_path / "out", override)
    assert not (tmp_path / "out/gfs/gdas/URSA.yaml").exists()


@pytest.mark.parametrize(
    ("override", "key", "exported"),
    [
        pytest.param("cleanup:\n  SELECTIVE_CLEANUP_MAXX: 168\n", "cleanup.SELECTIVE_CLEANUP_MAXX",
                     "SELECTIVE_CLEANUP_MAXX", id="typo"),
        pytest.param("cleanup:\n  MY_DEV_OPTION: 7\n", "cleanup.MY_DEV_OPTION", "MY_DEV_OPTION",
                     id="developer-option"),
        pytest.param("experimental:\n  foo: 1\n", "experimental", None, id="top-level-block"),
    ],
)
def test_unknown_key_warns_and_passes_through(tmp_path, capsys, override, key, exported):
    assert composed(tmp_path / "out", override)
    assert f"WARNING gfs/gdas/URSA: unknown key {key}," in capsys.readouterr().err
    env = yaml.safe_load((tmp_path / "out/gfs/gdas/URSA.env.yaml").read_text())
    if exported:
        assert exported in env
    assert env["SELECTIVE_CLEANUP_MAX"] == "144"
