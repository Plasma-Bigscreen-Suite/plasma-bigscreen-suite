#!/bin/sh
# Run a command line as the person `tv`: the suite refuses root, which a container's jobs run as.
set -eu
for folder in "${CI_RESULTS_DIR:-}" "${CI_COVERAGE_DIR:-}"; do
    [ -z "$folder" ] || {
        mkdir -p "$folder"
        chown -R tv "$folder"
        # Every folder above it must let `tv` through.
        while [ "$folder" != / ]; do
            folder=$(dirname "$folder")
            chmod a+x "$folder"
        done
    }
done
exec su tv -s /bin/sh -c "export PATH=/opt/venv/bin:\$PATH PYTHONDONTWRITEBYTECODE=1; $*"
