"""
Tests for the option-1 adapter: the generated config.cleanup must give the existing task and the
wxflow-based workflow generator the same values as the original shell config.
"""

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

POC = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(POC / "scripts"))

import adapter  # noqa: E402
import compose  # noqa: E402
from compare import IGNORED  # noqa: E402
from env_diff import IGNORE, read_env  # noqa: E402

GW = Path(subprocess.run(["git", "-C", POC, "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True, check=True).stdout.strip())
BASELINES = sorted((POC / "baseline").glob("*/*/*.yaml"))


def case_of(baseline: Path) -> tuple[str, str, str]:
    system, run, machine = baseline.relative_to(POC / "baseline").with_suffix("").parts
    return system, run, machine


def expected(baseline: Path) -> dict:
    return {k: v for k, v in yaml.safe_load(baseline.read_text()).items() if k not in IGNORED}


@pytest.fixture(scope="module")
def expdir(tmp_path_factory):
    out = tmp_path_factory.mktemp("expdir")
    cases = yaml.safe_load((compose.LAYERS / "cases.yaml").read_text())
    assert adapter.generate(out, cases)
    return out


def source(config: Path, run: str, machine: str, tmp: Path) -> dict:
    """
    Exported variables added by sourcing config in a clean environment.
    """
    script = 'env -0 > "$1/before"; source "$2" > /dev/null; env -0 > "$1/after"'
    subprocess.run(["env", "-i", "PATH=/usr/bin:/bin", f"RUN={run}", f"machine={machine}",
                    f"EXPDIR={config.parent}", "bash", "-c", script, "_", tmp, config], check=True)
    before, after = read_env(tmp / "before"), read_env(tmp / "after")
    return {k: v for k, v in after.items() if k not in IGNORE and before.get(k) != v}


@pytest.mark.parametrize("baseline", BASELINES, ids=lambda p: "/".join(case_of(p)))
def test_sourced_values_match_baseline(expdir, tmp_path, baseline):
    system, run, machine = case_of(baseline)
    assert source(expdir / system / machine / "config.cleanup", run, machine, tmp_path) == expected(baseline)


def test_values_reach_child_process(expdir):
    # exglobal_cleanup.sh is a child of JGLOBAL_CLEANUP; unexported values would fall back to defaults.
    script = 'source "$1" > /dev/null; bash -c \'echo "${SELECTIVE_CLEANUP_MAX:-120}"\''
    out = subprocess.run(["env", "-i", "PATH=/usr/bin:/bin", "RUN=gdas", "bash", "-c", script, "_",
                          expdir / "gfs/URSA/config.cleanup"], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "144"


@pytest.mark.parametrize(
    ("system", "run", "exclude"),
    [
        pytest.param("gfs", "enkfgcdas", "*f006.ens*", id="enkf-glob"),
        pytest.param("gfs", "newrun", "", id="unmatched"),
        pytest.param("gefs", "gdas", "*prepbufr*, *cnvstat.tar*, *analysis.atm.a*.nc", id="shared-file"),
    ],
)
def test_runs_outside_cases_match_original(expdir, tmp_path, system, run, exclude):
    # config.cleanup is one file per EXPDIR that branches on RUN with globs; any RUN must match it.
    original = GW / "dev/parm/config" / system
    for config in (original / "config.cleanup", expdir / system / "URSA/config.cleanup"):
        assert source(config, run, "URSA", tmp_path)["selective_exclude_string"] == exclude


@pytest.mark.parametrize("baseline", BASELINES, ids=lambda p: "/".join(case_of(p)))
def test_wxflow_parse_config_matches_original(expdir, baseline):
    wxflow = pytest.importorskip("wxflow")
    system, run, machine = case_of(baseline)
    original = GW / "dev/parm/config" / system
    envvars = {"RUN": run, "machine": machine, "DO_GEMPAK": "NO", "EXPDIR": str(original)}
    old = wxflow.Configuration(original).parse_config("config.cleanup", **envvars)
    new = wxflow.Configuration(expdir / system / machine).parse_config("config.cleanup", **envvars)
    assert new == {k: v for k, v in old.items() if k not in IGNORED}
