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
- gcafs RUNs (`gcafs`, `gcdas`) fall through to an empty exclude list, unlike `gdas`/`gfs`.
  Possibly intentional; worth confirming with GW maintainers.

## Layout

```
layers/     layered YAML (defaults, base, run/<RUN>.yaml)
schema/     JSON Schema for the composed cleanup config
scripts/    capture_baseline.sh, compose.py
baseline/   effective values captured from the existing shell config path
realized/   composed + realized YAML (generated, not tracked)
tests/      equivalence and validation tests
```
