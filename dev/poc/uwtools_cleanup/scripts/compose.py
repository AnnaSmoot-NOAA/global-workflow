#!/usr/bin/env python
"""
Compose, validate, and realize the cleanup configuration for each system/RUN/machine case.

Validation has three levels:
  error    known setting has an invalid value or is missing (schema), a cross-field rule fails, or an
           unknown key cannot be exported as a shell variable; the case is not written
  warning  unknown key (developer option or typo); it is passed through unvalidated
  scope    options not yet modeled by this PoC are documented in README.md, not enforced

For each case, writes under the output directory:
  <system>/<RUN>/<machine>.yaml      composed, validated config (typed YAML)
  <system>/<RUN>/<machine>.env.yaml  the same values as the exported shell variables the task sees
"""

import argparse
import fnmatch
import json
import sys
from pathlib import Path

import yaml
from uwtools.api.config import compose_to_dict, realize, validate
from uwtools.api.logging import use_uwtools_logger

POC = Path(__file__).resolve().parent.parent
LAYERS = POC / "layers"
SCHEMA = POC / "schema" / "cleanup.jsonschema"
# Extra layers (--override) composed after all others, so they take precedence.
OVERRIDES: list[Path] = []


def layers_for(system: str, run: str, machine: str, cases: dict) -> list[Path]:
    """
    Ordered config layers for a case; later layers override earlier ones. Optional layers are
    included only if they exist.
    """
    run_layer = next(
        (g["layer"] for g in cases["run_groups"]
         if any(fnmatch.fnmatchcase(run, p) for p in g["patterns"])),
        None,
    )
    # (path, required) in composition order.
    ordered = [
        (LAYERS / "defaults.yaml", True),
        (LAYERS / "cleanup.yaml", True),
        (LAYERS / "resources.yaml", True),
        (LAYERS / "system" / f"{system}.yaml", False),
        (LAYERS / run_layer if run_layer else None, False),
        (LAYERS / "machine" / f"{machine}.yaml", True),
        (LAYERS / "machine" / system / f"{machine}.yaml", False),
    ]
    for path, required in ordered:
        if required and not path.is_file():
            raise FileNotFoundError(path)
    return [p for p, _ in ordered if p and p.is_file()] + OVERRIDES


def check_constraints(config: dict) -> list[str]:
    """
    Errors: cross-field rules from config.cleanup that JSON Schema cannot express, and unknown keys
    whose values cannot be exported as shell variables.
    """
    c = config["cleanup"]
    errors = []
    if c["SELECTIVE_CLEANUP_MIN"] > c["SELECTIVE_CLEANUP_MAX"]:
        errors.append(
            "Invalid selective cleanup times: SELECTIVE_CLEANUP_MIN=%s > SELECTIVE_CLEANUP_MAX=%s"
            % (c["SELECTIVE_CLEANUP_MIN"], c["SELECTIVE_CLEANUP_MAX"])
        )
    for key in unknown_keys(config):
        block, _, name = key.partition(".")
        if name and isinstance(config[block][name], (dict, list)):
            errors.append(f"Unknown key {key} has a non-scalar value that cannot be exported")
    return errors


def unknown_keys(config: dict) -> list[str]:
    """
    Keys not described by the schema, as dotted paths. Allowed so developers can add options, but
    reported as warnings because they are unvalidated and may be typos.
    """
    props = json.loads(SCHEMA.read_text())["properties"]
    unknown = []
    for block, value in config.items():
        if block not in props:
            unknown.append(block)
        elif isinstance(value, dict):
            unknown += [f"{block}.{k}" for k in value if k not in props[block]["properties"]]
    return unknown


def to_env(config: dict) -> dict[str, str]:
    """
    The composed config as the exported shell variables the existing task reads.
    """

    def sh(value: object) -> str:
        return str(value)  # bools become True/False, matching config.resources

    env = {k: sh(v) for k, v in config["cleanup"].items() if k != "selective_exclude"}
    # Arrays cannot be exported, so config.cleanup joins the patterns with ", ".
    env["selective_exclude_string"] = ", ".join(config["cleanup"]["selective_exclude"])
    env.update({k: sh(v) for k, v in config["resources"].items()})
    return dict(sorted(env.items()))


def compose_config(system: str, run: str, machine: str, cases: dict) -> dict | None:
    """
    Compose and validate one case. Returns None (after reporting errors) if it is invalid.
    """
    name = f"{system}/{run or '*'}/{machine}"
    layers = layers_for(system, run, machine, cases)
    config = compose_to_dict(configs=layers, realize=True)
    if not validate(schema_file=SCHEMA, config_data=config):
        print(f"FAIL {name}: schema validation", file=sys.stderr)
        return None
    if errors := check_constraints(config):
        for error in errors:
            print(f"FAIL {name}: {error}", file=sys.stderr)
        return None
    for key in unknown_keys(config):
        note = "" if "." in key else " (top-level block; not exported to the task)"
        print(f"WARNING {name}: unknown key {key}, not validated; check for typos{note}", file=sys.stderr)
    shown = [str(p.relative_to(LAYERS)) if p.is_relative_to(LAYERS) else str(p) for p in layers]
    print(f"ok   {name}: " + " ".join(shown))
    return config


def compose_case(system: str, run: str, machine: str, cases: dict, outdir: Path) -> bool:
    config = compose_config(system, run, machine, cases)
    if config is None:
        return False
    dst = outdir / system / run / f"{machine}.yaml"
    dst.parent.mkdir(parents=True, exist_ok=True)
    realize(input_config=config, output_file=dst, total=True)
    with (outdir / system / run / f"{machine}.env.yaml").open("w") as f:
        yaml.safe_dump(to_env(config), f, default_flow_style=False)
    return True


def set_overrides(paths: list[Path] | None) -> None:
    """
    Use these YAML files as extra highest-precedence layers for every case.
    """
    for path in paths or []:
        if not path.is_file():
            sys.exit(f"Override layer not found: {path}")
    OVERRIDES[:] = [p.resolve() for p in paths or []]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-o", "--outdir", type=Path, default=POC / "realized")
    parser.add_argument("--case", action="append", metavar="SYSTEM/RUN/MACHINE",
                        help="Compose only these cases (default: all in layers/cases.yaml)")
    parser.add_argument("--override", action="append", type=Path, metavar="FILE",
                        help="Extra YAML layer composed last, e.g. to shorten cleanup windows for a test "
                        "(can be repeated; results then differ from the baseline by design)")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show uwtools log output")
    args = parser.parse_args()
    set_overrides(args.override)
    use_uwtools_logger(quiet=not args.verbose)
    cases = yaml.safe_load((LAYERS / "cases.yaml").read_text())
    selected = [
        (s, r, m)
        for s, spec in cases["systems"].items()
        for r in spec["runs"]
        for m in spec["machines"]
    ]
    if args.case:
        wanted = {tuple(c.split("/")) for c in args.case}
        if unknown := wanted - set(selected):
            sys.exit(f"Unknown case(s): {sorted('/'.join(c) for c in unknown)}")
        selected = [c for c in selected if c in wanted]
    ok = [compose_case(s, r, m, cases, args.outdir) for s, r, m in selected]
    print(f"{sum(ok)}/{len(ok)} cases composed and validated")
    sys.exit(0 if all(ok) else 1)


if __name__ == "__main__":
    main()
