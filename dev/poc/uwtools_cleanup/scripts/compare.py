#!/usr/bin/env python
"""
Compare composed cleanup values (realized/*.env.yaml, from compose.py) against the values captured
from the existing shell config path (baseline/*.yaml, from capture_baseline.sh) with uwtools.
"""

import argparse
import sys
import tempfile
from pathlib import Path

import yaml
from uwtools.api.config import compare
from uwtools.api.logging import use_uwtools_logger

POC = Path(__file__).resolve().parent.parent

# Baseline keys intentionally not modeled in the YAML layers.
IGNORED = {"GEMPAK_CLEANUP": "GEMPAK is out of scope (being removed; NOAA-EMC/global-workflow#5497)"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=POC / "baseline")
    parser.add_argument("--realized", type=Path, default=POC / "realized")
    args = parser.parse_args()
    use_uwtools_logger(quiet=True)
    baselines = sorted(args.baseline.glob("*/*/*.yaml"))
    if not baselines:
        sys.exit(f"No baseline files under {args.baseline}")
    failed = []
    with tempfile.TemporaryDirectory() as tmp:
        for base in baselines:
            case = base.relative_to(args.baseline).with_suffix("")
            realized = args.realized / f"{case}.env.yaml"
            if not realized.is_file():
                print(f"MISSING {case}: run scripts/compose.py", file=sys.stderr)
                failed.append(case)
                continue
            expected = {k: v for k, v in yaml.safe_load(base.read_text()).items() if k not in IGNORED}
            filtered = Path(tmp) / "expected.yaml"
            filtered.write_text(yaml.safe_dump(expected))
            if compare(filtered, realized):
                print(f"match   {case}")
            else:
                print(f"DIFFERS {case}", file=sys.stderr)
                use_uwtools_logger()  # rerun with logging on to show the diff
                compare(filtered, realized)
                use_uwtools_logger(quiet=True)
                failed.append(case)
    print(f"{len(baselines) - len(failed)}/{len(baselines)} cases match the baseline")
    for key, why in IGNORED.items():
        print(f"ignored: {key} ({why})")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
