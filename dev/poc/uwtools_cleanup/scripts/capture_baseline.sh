#!/usr/bin/env bash
#
# Capture the effective cleanup configuration produced by the existing global-workflow shell
# config path (config.cleanup -> config.resources -> config.resources.<machine>), for each
# system/RUN/machine case. Output: baseline/<system>/<RUN>/<machine>.yaml
#
# Only exported variables are captured, since only those reach exglobal_cleanup.sh. Each case is
# sourced in a clean environment (env -i) containing just the inputs the config files read.
#
# Usage: capture_baseline.sh [-g GW_DIR] [-o OUT_DIR] [-m "MACHINE ..."]
# GW_DIR defaults to the root of the global-workflow checkout containing this script.
# By default every machine supported by each system's config.resources is captured.
# Requires a python with PyYAML on PATH (e.g. the PoC conda env).

set -euo pipefail

poc=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
gw=$(git -C "${poc}" rev-parse --show-toplevel)
out=${poc}/baseline
machines=""

while getopts "g:o:m:" opt; do
    case ${opt} in
        g) gw=$(cd "${OPTARG}" && pwd) ;;
        o) out=${OPTARG} ;;
        m) machines=${OPTARG} ;;
        *) exit 1 ;;
    esac
done

# Machines a system supports: the labels of the `case ${machine} in` block in its config.resources.
supported_machines() {
    # shellcheck disable=SC2016  # literal ${machine} in the sed pattern
    sed -n '/^case \${machine} in/,/^esac/p' "$1/config.resources" |
        grep -oE '^ *"[A-Z0-9-]+"\)' | tr -d ' ")' | sort
}

# RUNs that include the cleanup task, per system (see dev/workflow/applications/*.py).
declare -A runs=(
    [gfs]="gdas gfs enkfgdas enkfgfs"
    [gcafs]="gcafs gcdas"
    [gefs]="gefs"
    [sfs]="sfs"
)

# Last commit touching the config inputs, so PoC commits on this branch don't change the provenance.
gw_commit=$(git -C "${gw}" log -1 --format=%H -- dev/parm/config)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
failures=0

for system in gfs gcafs gefs sfs; do
    expdir=${gw}/dev/parm/config/${system}
    supported=$(supported_machines "${expdir}")
    for run in ${runs[${system}]}; do
        for machine in ${machines:-${supported}}; do
            if ! grep -qx "${machine}" <<< "${supported}"; then
                echo "skip ${system}/${run}/${machine} (machine not supported by ${system} config.resources)"
                continue
            fi
            dst=${out}/${system}/${run}/${machine}.yaml
            mkdir -p "$(dirname "${dst}")"
            # DO_GEMPAK=NO: GEMPAK is out of PoC scope (being removed from production).
            rc=0
            # shellcheck disable=SC2016  # expanded by the inner clean-env shell
            env -i HOME="${HOME}" PATH="/usr/bin:/bin" \
                EXPDIR="${expdir}" RUN="${run}" machine="${machine}" DO_GEMPAK=NO \
                bash -c '
          env -0 >"$1/before"
          source "$EXPDIR/config.cleanup" >"$1/log" 2>&1
          env -0 >"$1/after"
        ' _ "${tmp}" || rc=$?
            if ((rc != 0)); then
                echo "FAIL ${system}/${run}/${machine} (exit ${rc}):" >&2
                sed 's/^/  /' "${tmp}/log" >&2
                rm -f "${dst}"
                failures=$((failures + 1))
                continue
            fi
            python "${poc}/scripts/env_diff.py" "${tmp}/before" "${tmp}/after" \
                --header "Captured by capture_baseline.sh. Do not edit." \
                --header "global-workflow: ${gw_commit}" \
                --header "inputs: system=${system} RUN=${run} machine=${machine} DO_GEMPAK=NO" \
                > "${dst}"
            echo "ok   ${system}/${run}/${machine}"
        done
    done
done

((failures == 0)) || {
    echo "${failures} case(s) failed" >&2
    exit 1
}
