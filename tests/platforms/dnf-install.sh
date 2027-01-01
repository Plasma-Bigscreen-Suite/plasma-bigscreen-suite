#!/bin/sh
# Install packages with dnf in a container of the CI, as root, without waiting for a slow mirror:
#
#   dnf-install.sh PACKAGE...
#
# dnf itself stays with a mirror as long as it sends 1000 bytes a second. Here a download that stays
# below `minrate` for `timeout` seconds goes on at another mirror. When that fails twice, no mirror is
# fast enough, so the last two attempts take what there is: dnf's own minrate and timeout. The
# bootstraps of platform-legs.yml and cross.yml, which run before the checkout, do the same; what
# they settled on stays (tests/unit/test_dnf_mirrors.py compares them).
#
# The time limits are only the last resort. They must let everything through that would still leave
# time for the tests, and end before the job does, which would hide the message. Of the 30 minutes of
# a job of platform-legs.yml:
#   25  all downloads, from the start of the bootstrap on
#    3  the installation (measured: 35 seconds for the 641 packages of fedora-44)
#    2  left for the image and the checkout (measured: 20 seconds)
# Fedora 44 is the largest: 50 MiB of metadata and 683 MiB of packages, one of them 107 MiB. At 250
# KiB/s a connection, ten at a time, that is at most 155 + 240 + 437 seconds, 14 minutes (measured: 10).
# The jobs of cross.yml have 60 minutes: 45 for the downloads and 3 for the installation. Their tests
# take 10 to 14.
#
# The installation is a command of its own, so that the first limit never stops rpm half way.
# Whatever cannot be installed fails.
set -eu

download_seconds=${DNF_DOWNLOAD_SECONDS:-1500}  # where no bootstrap has set the end
install_seconds=${DNF_INSTALL_SECONDS:-180}
pause=${DNF_PAUSE_SECONDS:-20}
settings=${DNF_SETTINGS_DIR:-/etc/dnf/libdnf5.conf.d}/90-ci-mirrors.conf
deadline=${DNF_DEADLINE_FILE:-/run/dnf-deadline}

start=$(date +%s)
if [ -e "$deadline" ]; then
    end=$(cat "$deadline")
else
    end=$((start + download_seconds))
fi
if [ ! -e "$settings" ]; then
    mkdir -p "${settings%/*}"
    printf '[main]\nminrate=200k\ntimeout=10\nmax_parallel_downloads=10\n' >"$settings"
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# limited SECONDS ARGUMENT...: dnf with a time limit; its output is shown and kept.
limited() {
    seconds=$1
    shift
    {
        status=0
        timeout -k 10 "$seconds" dnf install -y --setopt=install_weak_deps=False "$@" || status=$?
        echo "$status" >"$work/status"
    } 2>&1 | tee -a "$work/output"
    status=$(cat "$work/status")
    # busybox's timeout gives 143 where the other one gives 124.
    case $status in
        0) return 0 ;;
        124 | 137 | 143) echo "dnf-install.sh: stopped after $seconds seconds" >&2 ;;
        *) echo "dnf-install.sh: dnf failed with status $status" >&2 ;;
    esac
    return 1
}

# The hosts dnf gave up a download from, and how often.
given_up() {
    sed -n 's|^.*>>> .* for [a-z]*://\([^/ ]*\)/.*$|\1|p' "$work/output" | sort | uniq -c | sort -rn
}

failed() {
    echo "dnf-install.sh: the packages could not be downloaded in $1 attempts and" \
        "$(($(date +%s) - start)) seconds. Downloads given up, by mirror:" >&2
    given_up >&2
    exit 1
}

touch "$work/output"
attempt=1
while
    left=$((end - $(date +%s)))
    [ "$left" -gt 0 ] || failed "$((attempt - 1))"
    ! limited "$left" --downloadonly "$@"
do
    [ "$attempt" != 4 ] && [ "$((end - $(date +%s)))" -gt "$pause" ] || failed "$attempt"
    # The packages that are complete stay. Without the metadata dnf asks for mirrors again; one can
    # also lack for a while what its index already lists.
    sleep "$pause"
    dnf clean metadata
    attempt=$((attempt + 1))
    if [ "$attempt" = 3 ]; then
        echo "dnf-install.sh: no mirror is fast enough, so a slow one will do"
        printf '[main]\nmax_parallel_downloads=10\n' >"$settings"
    fi
done
echo "dnf-install.sh: downloaded in $(($(date +%s) - start)) seconds. Downloads given up, by mirror:"
given_up

limited "$install_seconds" "$@" || {
    echo "dnf-install.sh: the packages were downloaded but could not be installed" >&2
    exit 1
}
