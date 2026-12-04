#!/usr/bin/env sh
# pqc-check for any CI system or a local shell: CircleCI, Drone, Woodpecker, TeamCity,
# Buildkite, Tekton, Gitea/Forgejo Actions, Travis, plain cron.
#
#   curl -fsSL https://raw.githubusercontent.com/t11z/pqc-check/v0.1.1/integrations/generic/pqc-check.sh | sh -s -- scan .
#
# Uses Docker if available, otherwise Python 3.11+ with a pinned release tarball.
# Exit codes: 0 pass, 1 gate failed, 2 usage or configuration error.
set -eu

VERSION="${PQC_CHECK_VERSION:-0.1.1}"
[ "$#" -gt 0 ] || set -- scan .

if [ -z "${PQC_CHECK_NO_DOCKER:-}" ] && command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  exec docker run --rm -v "$PWD:/repo" -w /repo -e PQC_CHECK_AS_OF "ghcr.io/t11z/pqc-check:$VERSION" pqc-check "$@"
fi

PY="$(command -v python3 || command -v python || true)"
[ -n "$PY" ] || { echo "pqc-check: needs Docker or Python 3.11+" >&2; exit 2; }
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 2)' || { echo "pqc-check: needs Python 3.11+" >&2; exit 2; }

DIR="${PQC_CHECK_CACHE:-${TMPDIR:-/tmp}/pqc-check-$VERSION}"
if [ ! -d "$DIR/src/pqc_check" ]; then
  mkdir -p "$DIR"
  curl -fsSL "https://github.com/t11z/pqc-check/archive/refs/tags/v$VERSION.tar.gz" | tar -xz -C "$DIR" --strip-components=1
fi
PYTHONPATH="$DIR/src" exec "$PY" -m pqc_check "$@"
