#!/bin/sh
# Install the Plasma Bigscreen Suite on a television, as its desktop user, with one line:
#
#   curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download/get.sh | sh
#
# Options go after "sh -s --":
#
#   --apps stremio-tv,couchside   these applications as well (stremio-tv, couchside, vacuumtube,
#                                 flimmer)
#   --all                         every application as well
#   --only bridge,glance          exactly these and nothing else (components or applications)
#   --no-auto-update              leave every automatic update off, the suite's included
#
# Without options it installs the core set: bridge, remote, glance, ambient and assist.
# The same through the environment: BIGSCREEN_SUITE_APPS=stremio-tv, BIGSCREEN_SUITE_ALL=1,
# BIGSCREEN_SUITE_ONLY=bridge,glance, BIGSCREEN_SUITE_NO_AUTO_UPDATE=1.
# BIGSCREEN_SUITE_VERSION=v1.2.3 uses that release of the suite instead of the latest.
#
# Nothing here runs as root and nothing asks a question; what needs root is printed. The suite's command is checked against
# its release's SHA256SUMS before it runs; it checks every component's installer the same way
# before running it. Running this again repairs and completes an install; it never downgrades.
set -eu

# All of it is in a function, so a download that stops halfway runs nothing.
main() {
    organization=Plasma-Bigscreen-Suite
    github=${BIGSCREEN_SUITE_GITHUB:-https://github.com}
    case "$github" in
        https://*) ;;
        *)
            echo "BIGSCREEN_SUITE_GITHUB must be an https:// address" >&2
            exit 2
            ;;
    esac
    releases=$github/$organization/plasma-bigscreen-suite/releases
    tag=${BIGSCREEN_SUITE_VERSION:-}

    if [ "$(id -u)" = 0 ]; then
        echo "Run this as the television's desktop user, not as root (no sudo)." >&2
        exit 1
    fi
    for tool in curl sha256sum python3; do
        command -v "$tool" >/dev/null 2>&1 || {
            echo "get.sh needs $tool" >&2
            exit 1
        }
    done
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' || {
        echo "The suite needs Python 3.12 or newer as python3." >&2
        exit 1
    }

    if [ -z "$tag" ]; then
        # The page of the latest release redirects to that release, whose address ends in its tag.
        page=$(curl --proto '=https' -fsSL --max-time 30 -o /dev/null -w '%{url_effective}' "$releases/latest") ||
            page=
        case "$page" in
            */releases/tag/*) tag=${page##*/} ;;
            *)
                echo "Cannot find the latest release of the suite. Is this computer online?" >&2
                exit 1
                ;;
        esac
    fi
    version=${tag#v}
    case "$version" in
        '' | *[!0-9.]* | .* | *. | *..*)
            echo "Not a release: $tag" >&2
            exit 1
            ;;
    esac
    program=bigscreen-suite-$version.pyz

    work=$(mktemp -d "${TMPDIR:-/tmp}/bigscreen-suite.XXXXXX")
    trap 'rm -rf "$work"' EXIT
    echo "Plasma Bigscreen Suite $tag: downloading its command and SHA256SUMS"
    for file in SHA256SUMS "$program"; do
        curl --proto '=https' -fsSL --max-time 300 -o "$work/$file" "$releases/download/$tag/$file" || {
            echo "Cannot download $file of the suite $tag; nothing was installed." >&2
            exit 1
        }
    done
    grep "  $program\$" "$work/SHA256SUMS" >"$work/wanted" || {
        echo "$program is not listed in SHA256SUMS; nothing was installed." >&2
        exit 1
    }
    # Compared here, not with sha256sum -c: its options differ between systems.
    read -r wanted _ <"$work/wanted"
    found=$(sha256sum <"$work/$program")
    [ "${found%% *}" = "$wanted" ] || {
        echo "$program does not match SHA256SUMS; nothing was installed." >&2
        exit 1
    }

    # The checked program installs itself, then each component through its own checked installer.
    python3 "$work/$program" install --self "$work/$program" "$@"
}

main "$@"
