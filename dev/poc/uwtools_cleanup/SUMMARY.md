# uwtools configuration PoC: summary

Section 7 of *Integrating uwtools with Global-Workflow* asked whether uwtools can manage
configuration for one existing GW task. Task: `exglobal_cleanup.sh`. Baseline: upstream `develop`
@ `f2d59f2`. uwtools 2.23.0; wxflow 0.4.1 (GW submodule pin). Details are in [README.md](README.md).

## Result

The PoC meets the section 7.4 success criteria. For all 94 supported system/RUN/machine
combinations (gfs, gcafs, gefs, sfs; 12 machines), the cleanup configuration:

- composes from layered YAML with `uwtools.api.config.compose_to_dict()`,
- validates against a schema, and
- matches the values produced by the current shell config path, checked with
  `uwtools.api.config.compare()`.

A generated drop-in `config.cleanup` gives the same values when sourced by bash, when read by a
child process (as `exglobal_cleanup.sh` is), and when parsed by wxflow `Configuration.parse_config()`
(as the Rocoto/ecFlow generators do). No GW code outside `dev/poc/` changed, and uwtools is not
needed at runtime. 207 tests cover this.

| Deliverable (7.3)              | Status                                                                 |
| ------------------------------ | ---------------------------------------------------------------------- |
| 1. Layered YAML                | Done: 7 layers incl. per-system, per-RUN, per-machine, system-machine |
| 2. Schema                      | Done: errors for invalid values, warnings for unknown keys            |
| 3. Equivalence check           | Done: `uw` compare, 94/94 match                                       |
| 4. Adapter                     | Done: generated `config.cleanup`, bash- and wxflow-compatible         |
| 5. Summary                     | This document                                                         |

## Real run: C48_ATM on Ursa

The PoC `config.cleanup` was used in a real experiment, not only in the equivalence tests.

- **Setup:** Rocoto, `dev/ci/cases/pr/C48_ATM.yaml` (forecast-only GFS, one cycle), on Ursa with the GW
  tree at the branch head. Two experiments were created from the same case: a control with the stock
  `config.cleanup`, and a PoC experiment in which `EXPDIR/config.cleanup` was replaced by the file from
  `scripts/adapter.py` before the workflow XML was regenerated.
- **Workflow generation:** the generated Rocoto XML is identical for both experiments except for the
  creation timestamp.
- **Run:** all 35 tasks succeeded in both experiments, and the cycle completed. `gfs_cleanup` exited 0
  in both (about 9 s each).
- **Job behavior:** the cleanup logs show the same values for `SELECTIVE_CLEANUP_MIN/MAX`,
  `RTOFS_CLEANUP`, `selective_exclude_string`, and the resource variables. The remaining differences
  are expected: the stock file also exports `GEMPAK_CLEANUP` (out of scope), it sets values in several
  steps by sourcing `config.resources` where the PoC file exports final values directly, and job
  numbers, PIDs, and timestamps differ.
- **Re-run on Ursa:** 94/94 cases compose and validate, 94/94 match the baseline, a freshly
  re-captured baseline is identical to the committed one, and 207 tests pass (uwtools 2.23.0,
  wxflow 0.4.1).

Limits of this test: it is a single cycle, so cleanup found little or nothing old enough to delete. It
shows that the generated file loads and that the real job behaves the same, but it does not exercise
the deletion logic on aged data (see the multi-cycle test below). The config swap was done by hand;
nothing in `setup_expt.py` calls the adapter.

### ecFlow (C48_ATM_ecflow, ecFlow 5.11.4)

The same control-versus-PoC comparison was repeated with ecFlow, using
`dev/ci/cases/ecflowpr/C48_ATM_ecflow.yaml` and a server on `uecflow01`:

- The PoC suite was rebuilt after the `config.cleanup` swap. Its `.def`, `sbatch_headers/cleanup.hdr`,
  and the rest of `ecf_scripts/` are identical to the control's apart from the experiment name. The
  cleanup header carries the walltime, node, task, and CPU settings.
- Both suites ran to completion with no aborted tasks. `gfs_cleanup` exited 0 in both, with the same
  cleanup variables and exclude string in the job logs.

### Second machine: C48_ATM on Hercules (Rocoto)

The C48_ATM Rocoto comparison was repeated on Hercules (MSU), with the same pins (uwtools 2.23.0,
wxflow `293d5f4`, environment from the `miniconda3` module) and the branch checked out there:

- The PoC checks reproduce: 94/94 cases compose, validate, and match the baseline, a freshly
  re-captured baseline is identical to the committed one, and 208 tests pass.
- The generated `config.cleanup` for `HERCULES` carries the Hercules value `max_tasks_per_node=80`
  (Ursa: 192). The PoC experiment's Rocoto XML, regenerated after the swap, is identical to the
  control's apart from the creation timestamp.
- Both experiments ran to completion (31 tasks each; the archive tasks are absent because
  Hercules defaults to `DO_ARCHCOM="NO"`). `gfs_cleanup` exited 0 in both, with identical cleanup
  variables, resource values, and exclude string in the job logs.
- The queue was not a problem on Hercules: both experiments finished in about 40 minutes with no QOS
  changes.
- `HOMEDIR` in the Hercules host file (`/work2/noaa/global/${USER}`) does not exist for every user;
  it was not needed for this case.

This is the single-cycle case again, so it does not exercise the deletion logic on Hercules.

### Multi-cycle deletion test (C96C48_hybatmDA, Rocoto, Ursa)

To exercise the deletion logic, the cycled hybrid DA case `dev/ci/cases/pr/C96C48_hybatmDA.yaml` was
run for 4 cycles (2021122018 to 2021122112, `edate` extended in a scratch copy of the case) as a
control and a PoC experiment. Both used the same short cleanup windows (`SELECTIVE_CLEANUP_MIN=6`,
`SELECTIVE_CLEANUP_MAX=12`): edited in the control's `config.cleanup`, and in the PoC through
`adapter.py --override layers/test/short_windows.yaml`. The generated Rocoto XML was identical for the
two apart from the timestamp.

- **Run:** all 4 cycles completed in both experiments ("This cycle is complete: Success").
- **Result:** the COM trees match. The file lists differ by 3 job-log files only, from task reruns
  and failed archive tasks around a login-node reboot, not from data files. File counts per cycle
  directory are identical. The 12/21 06Z cycle was cleaned by the later cleanup in both: `gdas` went from
  about 550 files to 8 (the files inspected were `*analysis.atm.a*.nc` and `cnvstat.tar` files, the
  `gdas` exclude patterns) and the `enkfgdas` directory was removed.
- **First pass limit:** the delete-everything stage was not exercised. Cleanup only deletes a cycle
  once that cycle's Rocoto log shows "This cycle is complete: Success". The 18Z and 00Z cycles completed
  only after the later cleanups had run (held by the 3-hour `gfs_fcst_seg0` job that cleanup waits on),
  so those cleanups skipped them and only the selective stage (files between MIN and MAX hours old, with
  the exclude patterns) was compared.
- **Second pass (delete-everything stage):** once all four cycles had completed, `gdas_cleanup` and
  `enkfgdas_cleanup` for the 12Z cycle were rerun with `rocotoboot` in both experiments. The file lists
  in COM were identical afterwards (3508 files before, 1994 after, in each). The 12/20 18Z cycle, older
  than `MAX`, was removed completely (`gdas` 311 to 0 files, `enkfgdas` 299 to 0). The 12/21 00Z `gdas`
  cycle was thinned from 552 files to 8, all of which match the exclude patterns (`*analysis.atm.a*.nc`,
  `*cnvstat.tar*`, `*prepbufr*`); the 00Z `enkfgdas` cycle was removed completely. The 12Z cycle and
  the `gfs` directory were untouched, as the windows predict.
- **Other limits:** one system (gfs) on one machine (Ursa). The `enkf*` exclude pattern
  (`*f006.ens*`) matched no file in this case (the ensemble files are named like
  `enkfgdas.t18z.ensmean.atm.f006.nc`), so retention of excluded files for that RUN was not
  observed; the pattern may not match current file names, which is a question for the GW team.
  ecFlow was not tested for the cycled case: the cleanup script reads Rocoto cycle logs, so it deletes
  nothing under ecFlow, and the repository's ecFlow generator is forecast-only.
- **Environment note:** `DO_ARCHCOM` defaults to `YES` on Ursa, and the cycled archive tasks failed
  with `hsi chgrp rstprod ... HPSS_EPERM` (no HPSS permission to set the restricted group). The archive
  tasks were turned off in both experiments (`DO_ARCHCOM="NO"` in `config.base`, then the XML was
  regenerated). This is unrelated to cleanup and was identical in the control.

## What works with current uwtools

- Layering: later files override earlier ones; `!remove` reproduces `unset memory`; lists replace
  rather than merge, as needed. No Jinja was required for cleanup.
- Validation: JSON Schema catches type, enum, range, pattern, and missing-key errors before any task
  runs, with clear messages.
- Comparison: `compare()` reports value-level differences; a deliberately broken layer was caught.
- Typed configuration: the exclude list is a real list instead of a comma-joined string.

## Gaps

| Gap                                                                  | Workaround in PoC                     |
| -------------------------------------------------------------------- | ------------------------------------- |
| Shell output (`--output-format sh`) has no `export`; values silently miss child processes and wxflow | Adapter writes `export` lines |
| No conditional output (`case ${RUN}`) for one file serving many RUNs  | Adapter generates the `case` block    |
| JSON Schema cannot express cross-field rules (MIN <= MAX) or warnings | Small Python check in `compose.py`    |
| Choosing layers for a system/RUN/machine is outside uwtools          | `cases.yaml` + `compose.py`           |
| `compare()` accepts file paths only                                  | Temporary files                       |
| jsonschema `RefResolver` deprecation warning during validation        | None (cosmetic)                       |

Resolution and machine settings: machine settings were fully covered. Cleanup has no resolution
(`CASE`) dependence, so resolution layering was not exercised.

GW findings (outside uwtools): gefs/sfs lack `CONTAINER` support, and gcafs RUNs get no
selective-cleanup exclusions. The GW team considers both likely oversights. In the multi-cycle test,
the `enkf*` exclude pattern `*f006.ens*` matched no file in the case, whose ensemble files are named
like `enkfgdas.t18z.ensmean.atm.f006.nc`; it may be stale.

## Recommendations

1. Review these results with the GW team and Alex at the Phase 1 review, via a draft PR to
   NOAA-EMC/global-workflow.
1a. Repeat the multi-cycle test on another system (gefs, sfs, gcafs) and on Hercules or another machine
   (the single-cycle C48_ATM test has been done on Ursa and Hercules).
2. Propose to the uwtools team: an `export` option for shell output, and a way to express
   cross-field rules or warnings alongside schemas.
3. Phase 2: apply the same pattern to a task with resolution-dependent settings (e.g.
   `exglobal_prep_sfc.sh`), and to a pygfs task (`exglobal_stage_ic.py`) for a Python comparison.
4. Phase 2: run the composition from experiment setup (`setup_expt.py`) so `EXPDIR` receives the
   generated config (opt-in, after the manual test above), and add the equivalence check to CI.
5. Phase 3: decide wxflow/uwtools ownership by area (section 10). The PoC touched wxflow only through
   `Configuration.parse_config()`, which needed no changes.

Out of scope, unchanged: J-job/ex-script generation, NCO/EE2 compliance, runtime changes, GEMPAK.
