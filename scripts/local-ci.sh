#!/usr/bin/env bash
# scripts/local-ci.sh — local CI mirror for Project Stewardship.
#
# Why this exists: the same gate sequence as .github/workflows/ci.yml, runnable
# offline on one machine, with every log kept as evidence. GitHub Actions runs
# the full OS/Python matrix; this script is the fast local mirror of one cell.
# Gate values match ci.yml; change both together or neither.
#
# Usage:
#   scripts/local-ci.sh                 # all Python gates
#   scripts/local-ci.sh --with-node     # + dashboard/desktop JS gates
#   scripts/local-ci.sh --json          # machine-readable summary at the end
#   scripts/local-ci.sh --quick         # skip byte-compile (slow on big trees)
#
# Exit code 0 only when every selected gate passes.
set -uo pipefail

GREEN='\033[32m'; RED='\033[31m'; DIM='\033[2m'; NC='\033[0m'
FAILURES=0
WITH_NODE=0; JSON_OUT=0; QUICK=0
declare -a RESULTS

pass() { RESULTS+=("PASS|$1|$2"); echo -e "${GREEN}PASS${NC}  $1 ${DIM}($2)${NC}"; }
fail() { FAILURES=$((FAILURES+1)); RESULTS+=("FAIL|$1|$2"); echo -e "${RED}FAIL${NC}  $1 $2"; }

for arg in "$@"; do
  case "$arg" in
    --with-node) WITH_NODE=1 ;;
    --json) JSON_OUT=1 ;;
    --quick) QUICK=1 ;;
    *) echo "unknown arg: $arg" >&2; exit 2 ;;
  esac
done

cd "$(dirname "$0")/.." || exit 1

# --- Use only the already-materialised candidate environment.
PY="$PWD/.venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "FATAL: no usable python venv. Create one:" >&2
  echo "  uv sync --locked --extra dev --extra plugin" >&2
  exit 1
fi
echo "python: $PY ($($PY --version 2>&1))"

# Keep every log, including successful gates, under a unique run directory.
EVIDENCE_PARENT="${STEWARD_CI_EVIDENCE:-${TMPDIR:-/tmp}}"
mkdir -p "$EVIDENCE_PARENT" || exit 1
EVIDENCE=$(mktemp -d "$EVIDENCE_PARENT/dy-localci-XXXXXX") || exit 1
export HERMES_HOME="$EVIDENCE/hermes-home"
export HERMES_KANBAN_HOME="$EVIDENCE/hermes-home"
export COVERAGE_FILE="$EVIDENCE/.coverage"
export PYTHONDONTWRITEBYTECODE=1
unset STEWARD_DB_PATH DOCKYARD_PLUGIN_DB STEWARD_RPC_TOKEN DOCKYARD_PLUGIN_URL DOCKYARD_ACTOR_ID
# Hermetic interpreter: an inherited PYTHONPATH (e.g. a live Hermes checkout)
# would put foreign packages on sys.path, so the suite and the dependency
# audit would judge libraries this project never installs. Drop it, and let
# the audit gate below prove sys.path holds only the candidate venv.
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP
echo "evidence: $EVIDENCE"
"$PY" -c 'from pathlib import Path; import hermes_project_stewardship as p; print("candidate import:", p.__file__); assert Path(p.__file__).resolve().is_relative_to(Path.cwd() / "src")' || exit 1

run_gate() { # name target command...
  local name="$1" target="$2"; shift 2
  local log="$EVIDENCE/$name.log"
  if "$@" >"$log" 2>&1; then
    pass "$name" "exit=0; log=$log"
  else
    local code=$?
    fail "$name" "exit=$code; log=$log"
  fi
}

# --- Gate 1: lockfile is current (non-mutating reproducibility check).
run_gate "lockfile" "uv lock --check" uv lock --check

# --- Gate 2: install check (environment must contain declared extras).
if ! "$PY" -c "import hermes_project_stewardship, httpx2, pytest" >/dev/null 2>&1; then
  echo "FATAL: env incomplete. Sync with:" >&2
  echo "  uv sync --locked --extra dev --extra plugin" >&2
  exit 1
fi
pass "install-extras" "imports ok"

# --- Gate 2: full suite with coverage gate (mirror of ci.yml webui gate).
COV_FAIL_UNDER=87
run_gate "suite+coverage" "fail-under=$COV_FAIL_UNDER" \
  "$PY" -m pytest -c pyproject.toml -rs -p no:cacheprovider \
  --basetemp "$EVIDENCE/pytest" --cov=hermes_project_stewardship \
  --cov-config=pyproject.toml --cov-report=term \
  --cov-report="json:$EVIDENCE/coverage.json" --cov-fail-under=$COV_FAIL_UNDER

# --- Gate 3: static quality/security checks.
run_gate "ruff" "src" "$PY" -m ruff check src
run_gate "type-check" "critical boundaries" "$PY" -m ty check \
  src/hermes_project_stewardship/security/allowlist.py \
  src/hermes_project_stewardship/api/middleware.py \
  src/hermes_project_stewardship/plugin.py \
  src/hermes_project_stewardship/persistence/store.py
run_gate "dependency-audit" "pip-audit" "$PY" -m pip_audit

# --- Gate 4: byte-compile (mirrors ci.yml compileall step).
if [ "$QUICK" -eq 0 ]; then
  run_gate "byte-compile" "src+tests" \
    "$PY" -m compileall -q src tests
fi

# --- Gate 4: api-extra import (mirrors ci.yml api-extra job).
run_gate "api-extra-import" "rpc-ok" \
  "$PY" -c "from hermes_project_stewardship.api.server import create_app; import hermes_project_stewardship.api.server as srv; assert not hasattr(srv, 'app'), 'module-level app must be gone (P addendum fix 1)'; print('rpc-ok')"

# --- Optional JS gates: dashboard + desktop harnesses.
if [ "$WITH_NODE" -eq 1 ]; then
  if command -v npm >/dev/null 2>&1; then
    # pushd/popd (not subshells) so RESULTS propagate to the JSON summary.
    pushd hermes_dockyard_plugin/dashboard >/dev/null
    run_gate "dashboard-typecheck" "tsc --noEmit" ./node_modules/.bin/tsc --noEmit
    run_gate "dashboard-tests" "node --test" npm test
    run_gate "dashboard-build" "npm run build" npm run build
    run_gate "dashboard-audit" "npm audit" npm audit --omit=dev
    popd >/dev/null
    pushd hermes_dockyard_plugin/desktop >/dev/null
    run_gate "desktop-harness" "node --test" \
        env DOCKYARD_CAPTURE_SCREENSHOTS=0 node --experimental-vm-modules --test repro-live.test.mjs milestone-chain.test.mjs backlog-empty-state.test.mjs first-day.test.mjs
    run_gate "desktop-bundle" "drift+loader+surface" \
        node --test drift.test.mjs loader-contract.test.mjs prohibited-api.test.mjs repo-path.test.mjs
    popd >/dev/null
  else
    fail "node-gates" "npm not found; skipping requested JS gates"
  fi
fi

# --- Summary.
TIMESTAMP=$(date -u +%Y-%m-%dT%H:%M:%SZ)
if [ "$JSON_OUT" -eq 1 ]; then
  echo "---"
  "$PY" -c 'import json,sys; print(json.dumps({"tool":"local-ci", "generated_at":sys.argv[1], "python":sys.argv[2], "failures":int(sys.argv[3]), "gates":[dict(zip(("status","gate","detail"), row.split("|",2))) for row in sys.argv[4:]]}, indent=2))' "$TIMESTAMP" "$PY" "$FAILURES" "${RESULTS[@]}"
fi

echo "---"
if [ "$FAILURES" -eq 0 ]; then
  echo -e "${GREEN}ALL GATES PASS${NC} ($TIMESTAMP)"
  exit 0
else
  echo -e "${RED}FAILED GATES: $FAILURES${NC} ($TIMESTAMP)"
  exit 1
fi