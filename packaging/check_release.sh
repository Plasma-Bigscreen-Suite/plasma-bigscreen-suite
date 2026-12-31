#!/bin/sh
# Checks the release files in a folder: every file is there and matches SHA256SUMS, and the program
# runs and says its version. CI runs it on every change (as 0.0.0) and on the files it releases.
#
#     sh packaging/check_release.sh FOLDER VERSION
set -eu
folder=$1
version=$2

cd "$folder"
sha256sum -c SHA256SUMS
for file in "bigscreen-suite-$version.pyz" get.sh bigscreen_probe.py \
    "plasma_bigscreen_suite-$version-py3-none-any.whl" "plasma_bigscreen_suite-$version.tar.gz"; do
    # Named in SHA256SUMS, so the installers find its hash there; `sha256sum -c` read it.
    grep -q "^[0-9a-f]\{64\}  $file\$" SHA256SUMS || { echo "not in SHA256SUMS: $file" >&2; exit 1; }
done
health=$(python3 "bigscreen-suite-$version.pyz" health)
[ "$health" = "$version" ] || { echo "the program says $health, not $version" >&2; exit 1; }
echo "release files of $version: checked"
