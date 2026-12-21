# uwtools / global-workflow configuration PoC

Proof of concept for Section 7 of *Integrating uwtools with Global-Workflow*: represent the
`config.cleanup` settings for `exglobal_cleanup.sh` as layered YAML, compose them with
`uwtools.api.config.compose_to_dict()`, validate against a schema, and show the effective values
match the existing shell configuration path.

## Pins

| Component       | Version                                                                    |
| --------------- | -------------------------------------------------------------------------- |
| global-workflow | upstream `develop` @ `f2d59f20206cbbd497dac8d5f641ad62d36cd9a5` (2026-12-14) |
| uwtools         | 2.23.0 (conda-forge)                                                       |

This directory lives on the `feature/uwtools-cleanup-poc` branch of a global-workflow fork, branched
from the pinned commit. Nothing outside `dev/poc/uwtools_cleanup/` is modified.

`config.cleanup` for gefs, gcafs, and sfs are symlinks to the gfs file, so one set of layers covers
all systems.

## Scope notes

- GEMPAK is out of scope: it is being removed from production
  ([NOAA-EMC/global-workflow#5497](https://github.com/NOAA-EMC/global-workflow/pull/5497), targeting
  `dev/gfs.v17`, open as of 2026-12-15). The pinned `develop` commit still contains GEMPAK logic
  (`GEMPAK_CLEANUP`, `DO_GEMPAK`); baselines are captured with `DO_GEMPAK=NO`, and
  `GEMPAK_CLEANUP` is not modeled in the YAML layers.

## Environment

```bash
mamba create -p ./env -c conda-forge --override-channels uwtools=2.23.0 pytest shellcheck go-shfmt pycodestyle
conda activate ./env
# wxflow at the commit pinned by global-workflow's sorc/wxflow submodule (for the compatibility test)
pip install "git+https://github.com/NOAA-EMC/wxflow@293d5f442e5a3d6b2563c6724eb16f06f5b05d9f"
```

## Capturing the baseline

```bash
# from dev/poc/uwtools_cleanup/, with the env active
scripts/capture_baseline.sh   # writes baseline/<system>/<RUN>/<machine>.yaml
```

Each case sources `config.cleanup` (which sources `config.resources` and
`config.resources.<machine>`) in a clean `env -i` environment with only `EXPDIR`, `RUN`, `machine`,
and `DO_GEMPAK=NO` set, and records the exported variables it adds. Values are kept as the strings
the shell produces. Machines are read from each system's `config.resources` `case ${machine}` block.
The header of each file records the last commit touching `dev/parm/config`.

### Baseline findings (pinned commit)

94 cases (gfs: gdas, gfs, enkfgdas, enkfgfs; gcafs: gcafs, gcdas; gefs: gefs; sfs: sfs; each crossed
with every supported machine) reduce to 40 distinct results, explained by three independent factors:

| Factor  | Variables affected                                                       | Values                                                                 |
| ------- | ------------------------------------------------------------------------ | ---------------------------------------------------------------------- |
| RUN     | `selective_exclude_string`                                               | gdas/gfs: prepbufr/cnvstat/analysis patterns; enkf*: `*f006.ens*`; others (gcafs, gcdas, gefs, sfs): empty |
| system  | `walltime`                                                               | gfs/gcafs `00:15:00`; gefs/sfs `00:30:00`                              |
| machine | `max_tasks_per_node`, `memory`, `is_exclusive`, `PARTITION_BATCH`        | e.g. `memory` unset on AWS/GAEAC6/cloud; `is_exclusive=True` on Azure/Google |

Notes:

- gefs and sfs do not support `CONTAINER` (their `config.resources` exits with "Unknown machine").
  GW team: likely an oversight. The PoC reproduces current behavior, so those cases are excluded.
- gcafs RUNs (`gcafs`, `gcdas`) fall through to an empty exclude list, unlike `gdas`/`gfs`.
  GW team: likely an oversight. The PoC reproduces current behavior.
- Machine values are mostly system-independent, with two exceptions that mirror GW's per-system
  `config.resources.<machine>` files: gfs on AWS-EC2 (`PARTITION_BATCH=processing`, no `memory`)
  and gefs/sfs on AWSPW (`max_tasks_per_node=24`, `tasks_per_node=24`, `is_exclusive=True`).

## Layered YAML

`scripts/compose.py` composes these layers in order (later overrides earlier; optional layers are
skipped when absent) with `uwtools.api.config.compose_to_dict()`:

| # | Layer                              | Mirrors                                                        |
| - | ---------------------------------- | -------------------------------------------------------------- |
| 1 | `defaults.yaml`                    | `${VAR:-default}` fallbacks in `exglobal_cleanup.sh`           |
| 2 | `cleanup.yaml`                     | `config.cleanup` (GEMPAK omitted)                              |
| 3 | `resources.yaml`                   | `"cleanup"` step of gfs/gcafs `config.resources`               |
| 4 | `system/<system>.yaml` (optional)  | differences in gefs/sfs `config.resources`                     |
| 5 | `run/<group>.yaml` (optional)      | `case ${RUN}` in `config.cleanup`, chosen via `cases.yaml`     |
| 6 | `machine/<MACHINE>.yaml`           | `case ${machine}` in `config.resources` + `config.resources.<MACHINE>` |
| 7 | `machine/<system>/<MACHINE>.yaml` (optional) | system-specific `config.resources.<MACHINE>` files   |

`layers/cases.yaml` lists the cases (systems, RUNs with a cleanup task, supported machines) and the
RUN-pattern rules; it is not part of the composed config. Machine layers drop keys with the uwtools
`!remove` tag (e.g. `memory`, where `config.resources.<MACHINE>` runs `unset memory`).

The composed config is typed and structured (`cleanup:` and `resources:` blocks; exclude patterns are
a list). It is validated against `schema/cleanup.jsonschema` plus checks in `compose.py`, at three
levels:

| Level   | When                                                                                   | Effect                          |
| ------- | -------------------------------------------------------------------------------------- | ------------------------------- |
| Error   | Known setting missing or invalid (type, enum, range, pattern); `SELECTIVE_CLEANUP_MIN > SELECTIVE_CLEANUP_MAX`; unknown key with a non-scalar value | Case fails; nothing written |
| Warning | Unknown key (a developer option or a typo such as `SELECTIVE_CLEANUP_MAXX`)            | Passed through unvalidated      |
| Scope   | Options this PoC does not model yet                                                    | Documented here, not enforced   |

Config options stay open to developers: unknown keys in `cleanup:`/`resources:` are exported to the
task like any other; unknown top-level blocks are warned about and not exported. The cross-field rule
cannot be expressed in JSON Schema and is checked in `compose.py`.

**This is a proof of concept.** It models the cleanup settings present on `develop` at the pinned
commit, not every option developers may add.

## Compose, compare, adapt, test

```bash
# from dev/poc/uwtools_cleanup/, with the env active
scripts/compose.py    # realized/<system>/<RUN>/<machine>{.yaml,.env.yaml}
scripts/compare.py    # uwtools compare of each .env.yaml against its baseline file
scripts/adapter.py    # realized/expdir/<system>/<machine>/config.cleanup (drop-in replacement)
pytest tests          # equivalence, validation, adapter, and wxflow compatibility tests
```

`*.env.yaml` is the composed config as the exported shell variables the task reads (values as
strings, exclude list joined with `", "` as `config.cleanup` does). `compare.py` ignores
`GEMPAK_CLEANUP`, which is in the baseline but out of scope.

`compose.py` and `adapter.py` accept `--override FILE` (repeatable) to compose an extra YAML layer
last, for tests that need different values, e.g. `layers/test/short_windows.yaml` shortens the cleanup
windows so a few cycles reach the deletion logic. The results then differ from the baseline by design,
so do not run `compare.py` on them.

### Adapter (option 1)

`adapter.py` writes one `config.cleanup` per system/machine, the granularity of an `EXPDIR`. It is
self-contained (does not source `config.resources`) and exports every variable. Values that differ
by RUN go in a `case "${RUN}"` block built from the `run_groups` globs in `cases.yaml` (`gdas | gfs`,
`enkf*`, `*`), so any RUN gets the same values as from the original file, not only the RUNs listed.
Nothing in the existing task or generator changes; uwtools is not needed at runtime.

`tests/test_adapter.py` checks, for every case, that sourcing the generated file in a clean shell
gives the baseline values, that values reach a child process (as `exglobal_cleanup.sh` is), and that
wxflow `Configuration.parse_config()` (as used by the workflow generator) returns the same values
from the generated and original files.

Result at the pinned commit: 94/94 cases compose, validate, and match the baseline, through both
the composed YAML and the generated `config.cleanup` (sourced by bash and parsed by wxflow).

## Using the generated config in an experiment (manual)

After `setup_expt.py` creates `EXPDIR`, and before the workflow XML is generated, copy
`realized/expdir/<system>/<MACHINE>/config.cleanup` over `EXPDIR/config.cleanup`. If the XML was
already generated, re-run `setup_workflow.py` with the same arguments.

- `unset HOMEglobal` before running `setup_workflow.py` by hand. `config.base` exports it, and wxflow
  only collects variables that a config file adds, so a pre-set value makes `HOMEglobal` look missing.
- For ecFlow, `run_ecflow_case.py` creates the experiment, the suite, and loads it in one step, so
  replace `config.cleanup` afterwards, re-run `setup_workflow.py <EXPDIR> ecflow` to rebuild the `.def`
  and `ecf_scripts/`, then replace the suite on the server (`ecflow_client --delete=force yes /<suite>`,
  then `--load=<EXPDIR>/<suite>.def`). The cleanup task's Slurm settings are in
  `ecf_scripts/sbatch_headers/cleanup.hdr`. A new server is started once with `ecflow_start.sh` on
  `uecflow01`.
- On a busy system, jobs in the default `batch` QOS can wait a long time. For short test jobs,
  `scontrol update JobId=<id> QOS=debug TimeLimit=00:30:00` moved pending jobs to the front on Ursa.
  Rocoto only advances when `rocotorun` is called, so keep a polling loop running for as long as the
  longest expected queue wait.

## Decisions

| Topic                         | Decision (2026-12-15)                                                                   |
| ----------------------------- | --------------------------------------------------------------------------------------- |
| Baseline branch               | Upstream `develop` (`dev/gfs.v17` is changing too quickly).                             |
| Validation                    | Three levels: error, warning (unknown keys pass through), documented scope.            |
| Layer selection               | Data file (`cases.yaml`) read by a GW integration module (`compose.py`), per proposal Appendix B; run from experiment setup (`setup_expt.py`) once wired in. |
| Handoff to the existing task  | Generated shell `config.cleanup` with exported variables (`scripts/adapter.py`).        |
| wxflow vs uwtools             | Support both during the PoC; ownership decided in Phase 3 (proposal sections 9, 10, 12). |
| Code location                 | `dev/poc/` on a fork branch now; draft PR to NOAA-EMC/global-workflow for the Phase 1 review. |

## Findings so far

- Composition, overrides, and key removal (`!remove`) covered every layering pattern in the cleanup
  config (script defaults, config file, per-system, per-RUN `case`, per-machine, per-system-machine)
  without Jinja.
- Layer selection (which files to compose for a system/RUN/machine) lives outside uwtools, in
  `cases.yaml` + `compose.py`, as it does in GW today (`EXPDIR` per system, `config.resources.<machine>`).
- JSON Schema cannot express cross-field numeric rules or warnings; a small Python layer adds both.
- uwtools `compare()` takes file paths only, so filtered comparisons need temporary files.
- uwtools 2.23.0 emits a jsonschema `RefResolver` deprecation warning during validation.
- Cleanup resources have two consumers, so any adapter must keep both working:
  - Workflow generation: `Tasks.get_resource()` (`dev/workflow/rocoto/tasks.py`, shared by the ecFlow
    generator) reads `walltime`, `ntasks`, `tasks_per_node`, `threads_per_task`, `memory`, and
    `is_exclusive` via wxflow `Configuration.parse_config()`, which sources the shell configs.
  - Runtime: `JGLOBAL_CLEANUP` sources `config.cleanup` (and so `config.resources`), then
    `env/<machine>.env`, which exits 2 unless `ntasks`, `tasks_per_node`, and `max_tasks_per_node`
    are set. `exglobal_cleanup.sh` itself uses none of the resource variables.
- wxflow is used in 123 Python files (scripts, workflow generator, `ush/python`), mostly `Logger`,
  `AttrDict`, `cast_strdict_as_dtypedict`, `FileHandler`, and `Configuration`. uwtools is not used
  outside this PoC.
- `uw config realize --output-format sh` writes `KEY=value` without `export`. Both consumers need
  exported variables: `exglobal_cleanup.sh` runs as a child process (unexported values would silently
  fall back to script defaults, e.g. `SELECTIVE_CLEANUP_MAX=120` instead of 144), and wxflow
  `Configuration.parse_config()` collects variables with `env -0`. The adapter adds `export`; with
  it removed, 192 adapter tests fail.
- `config.cleanup` is one file per `EXPDIR` serving every RUN through `case ${RUN}` globs, so the
  adapter must generate per system/machine with a `case` block, not per RUN. An early version that
  listed RUN names instead of globs lost `enkf*` matching for RUNs such as `enkfgcdas`.

## Layout

```
SUMMARY.md  results, gaps, and recommendations (deliverable 5)
layers/     layered YAML and cases.yaml (see "Layered YAML")
schema/     JSON Schema for the composed cleanup config
scripts/    capture_baseline.sh, env_diff.py, compose.py, compare.py, adapter.py
baseline/   effective values captured from the existing shell config path
realized/   composed YAML and generated config.cleanup files (generated, not tracked)
tests/      equivalence, validation, adapter, and wxflow compatibility tests
```
