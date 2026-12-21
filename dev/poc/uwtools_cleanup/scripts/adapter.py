#!/usr/bin/env python
"""
Generate a drop-in config.cleanup per system/machine from the layered YAML.

Writes <outdir>/<system>/<machine>/config.cleanup, a self-contained replacement for the EXPDIR copy of
config.cleanup (it does not source config.resources). Values that are the same for every RUN are
exported directly; values that differ are set in a `case "${RUN}"` block built from the run_groups
glob patterns in layers/cases.yaml, mirroring config.cleanup (the `*)` branch has no RUN layer).

Everything is exported: exglobal_cleanup.sh runs as a child process and wxflow
Configuration.parse_config() reads `env -0`, so neither sees unexported variables.
"""

import argparse
import shlex
import sys
from pathlib import Path

import yaml
from uwtools.api.logging import use_uwtools_logger

import compose

FALLBACK = "*"


def shell_lines(env: dict[str, str | None], indent: str = "") -> list[str]:
    """
    Export (or unset, for None) each variable.
    """
    return [
        f"{indent}unset {k}" if v is None else f"{indent}export {k}={shlex.quote(v)}"
        for k, v in sorted(env.items())
    ]


def render(system: str, machine: str, envs: dict[str, dict[str, str]]) -> str:
    """
    Render config.cleanup from env dicts keyed by `case` label (FALLBACK is the `*)` branch).
    """
    keys = sorted(set().union(*envs.values()))
    common = {k: envs[FALLBACK][k] for k in keys
              if all(k in e and e[k] == envs[FALLBACK][k] for e in envs.values())}
    by_label = {label: {k: e.get(k) for k in keys if k not in common} for label, e in envs.items()}
    lines = [
        "#! /usr/bin/env bash",
        "",
        "########## config.cleanup ##########",
        "# Generated from dev/poc/uwtools_cleanup/layers by scripts/adapter.py. Do not edit.",
        f"# system={system} machine={machine}",
        'echo "BEGIN: config.cleanup"',
        "",
        *shell_lines(common),
    ]
    if any(by_label.values()):
        # Merge branches with identical values, keeping cases.yaml order.
        merged: dict[str, list[str]] = {}
        for label, values in by_label.items():
            if label != FALLBACK:
                merged.setdefault(yaml.safe_dump(values), []).append(label)
        lines += ["", 'case "${RUN}" in']
        for labels in merged.values():
            lines += [f"    {' | '.join(labels)})", *shell_lines(by_label[labels[0]], " " * 8), "        ;;"]
        lines += ["    *)", *shell_lines(by_label[FALLBACK], " " * 8), "        ;;", "esac"]
    lines += ["", 'echo "END: config.cleanup"', ""]
    return "\n".join(lines)


def generate(outdir: Path, cases: dict) -> bool:
    """
    One `case` branch per run_groups entry in cases.yaml, using its glob patterns as the labels, as
    config.cleanup does; each is composed with its first pattern as RUN, which selects that group's
    layer. The fallback is composed with no RUN layer.
    """
    ok = True
    branches = {" | ".join(g["patterns"]): g["patterns"][0] for g in cases["run_groups"]}
    branches[FALLBACK] = ""
    for system, spec in cases["systems"].items():
        for machine in spec["machines"]:
            envs = {}
            for label, run in branches.items():
                config = compose.compose_config(system, run, machine, cases)
                if config is None:
                    ok = False
                    break
                envs[label] = compose.to_env(config)
            else:
                dst = outdir / system / machine / "config.cleanup"
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(render(system, machine, envs))
    return ok


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-o", "--outdir", type=Path, default=compose.POC / "realized" / "expdir")
    parser.add_argument("--override", action="append", type=Path, metavar="FILE",
                        help="Extra YAML layer composed last, e.g. to shorten cleanup windows for a test "
                        "(can be repeated)")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show uwtools log output")
    args = parser.parse_args()
    compose.set_overrides(args.override)
    use_uwtools_logger(quiet=not args.verbose)
    cases = yaml.safe_load((compose.LAYERS / "cases.yaml").read_text())
    ok = generate(args.outdir, cases)
    print(f"config.cleanup files written under {args.outdir}" if ok else "FAILED", file=sys.stderr)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
