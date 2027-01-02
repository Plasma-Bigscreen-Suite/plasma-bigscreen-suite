#!/bin/sh
# tests/integration/test_services.py under a real service manager, in a container of its own:
#
#   services.sh systemd|runit|dinit RESULTS     on the machine with docker, from the repository
#
# The checkout is mounted read-only and RESULTS gets the JUnit file. Images are pinned by digest.
# The rest of the file runs inside: `prepare` as root, `test` as the person tv.
set -eu

manager=$1
here=/src/tests/platforms/services.sh
case $manager in
    systemd) image=fedora:45@sha256:a7d72ba2745b100a3351087472e5ee7b2450af7cf331e7673007e3817612839c ;;
    runit) image=ghcr.io/void-linux/void-glibc-full@sha256:7e81d4d41eb8c5e98faf52cc600f4ccebb51681562898809d8ced34ec572fd5d ;;
    dinit) image=chimeralinux/chimera@sha256:b58ec2b8c80561ba8f41d8852463585d22299b38737ce36d7d926cabf9c94174 ;;
    *) echo "services.sh: systemd, runit or dinit, not $manager" >&2; exit 2 ;;
esac

packages() {
    case $manager in
        systemd)
            # Together less than the ten minutes the start below waits for systemd.
            CI_DOWNLOAD_SECONDS=450 CI_INSTALL_SECONDS=120 \
                sh "${here%/*}/install.sh" systemd systemd-pam dbus-broker sudo python3 curl openssl \
                util-linux git
            ;;
        runit)
            # xbps itself first, as it asks for. The three share the time for the downloads.
            sh "${here%/*}/install.sh" -u xbps
            sh "${here%/*}/install.sh" -u
            sh "${here%/*}/install.sh" python3 runit curl openssl procps-ng shadow git
            ;;
        dinit)
            sh "${here%/*}/install.sh" python dinit curl openssl git
            ;;
    esac
}

prepare() {
    packages
    if command -v useradd >/dev/null; then
        useradd --create-home --uid 1000 tv
    else
        printf 'tv:x:1000:1000::/home/tv:/bin/sh\n' >>/etc/passwd
        printf 'tv:x:1000:\n' >>/etc/group
        mkdir -p /home/tv
        chown 1000:1000 /home/tv
    fi
    mkdir -p /opt/suite
    git -c safe.directory=/src -C /src archive --output=/tmp/suite.tar HEAD
    python3 -m tarfile -e /tmp/suite.tar /opt/suite  # not every image has tar
    python3 -m venv /opt/venv
    # Without the contract kit's dbus-next, which Python 3.15 cannot import.
    /opt/venv/bin/pip install --quiet --no-deps -e /opt/suite
    /opt/venv/bin/pip install --quiet "pytest>=8" "pytest-asyncio>=0.24"
    chown -R 1000:1000 /opt/suite
}

# What ends and starts the user's service manager, as a restart of the computer does.
relogin() {
    case $manager in
        systemd)
            sudo -n systemctl restart user@1000.service || sudo -n journalctl --no-pager --lines 40
            ;;
        runit)
            pkill -HUP -u 1000 -x runsvdir || true
            while pgrep -u 1000 -x runsv >/dev/null; do sleep 0.2; done
            mkdir -p /home/tv/service
            runsvdir -P /home/tv/service "log: ..........................................." >/dev/null 2>&1 &
            ;;
        dinit)
            dinitctl --user shutdown 2>/dev/null || true
            while dinitctl --user list >/dev/null 2>&1; do sleep 0.2; done
            # What Chimera's own user services provide: a `boot` that starts what is enabled.
            mkdir -p /home/tv/.config/dinit.d/boot.d
            printf 'type = internal\nwaits-for.d: boot.d\n' >/home/tv/.config/dinit.d/boot
            dinit --user >/dev/null 2>&1 &
            ;;
    esac
    for _ in $(seq 100); do
        case $manager in
            systemd) systemctl --user show-environment >/dev/null 2>&1 && return ;;
            runit) pgrep -u 1000 -x runsvdir >/dev/null && return ;;
            dinit) dinitctl --user list >/dev/null 2>&1 && return ;;
        esac
        sleep 0.2
    done
    echo "services.sh: the user's $manager does not answer" >&2
    exit 1
}

case ${2:-} in
    prepare) prepare ;;
    relogin) relogin ;;
    test)
        export HOME=/home/tv USER=tv XDG_RUNTIME_DIR=/run/user/1000 PATH="/opt/venv/bin:$PATH"
        export SERVICES_BACKEND="$manager-user" SERVICES_RELOGIN="sh $here $manager relogin"
        export PYTHONDONTWRITEBYTECODE=1
        cd /opt/suite
        relogin
        exec python -m pytest -p no:cacheprovider -rA tests/integration/test_services.py \
            --junitxml=/results/integration.xml
        ;;
    *)
        results=$(realpath "$2")
        name=suite-$manager
        chmod 777 "$results"
        if [ "$manager" = systemd ]; then
            # systemd as process 1 needs its own cgroups, and to mount.
            docker run --detach --name "$name" --privileged --cgroupns private --env container=docker \
                --tmpfs /run --volume "$PWD:/src:ro" --volume "$results:/results" "$image" \
                sh -c "sh $here systemd prepare >/results/prepare.log 2>&1 && exec /usr/lib/systemd/systemd"
        else
            docker run --detach --init --name "$name" --volume "$PWD:/src:ro" \
                --volume "$results:/results" "$image" sleep 7200
            docker exec "$name" sh "$here" "$manager" prepare
            docker exec "$name" sh -c \
                "mkdir -p /run/user/1000 && chown 1000:1000 /run/user/1000 && chmod 700 /run/user/1000"
        fi
        trap 'docker logs "$name" | tail -n 50; docker rm --force "$name" >/dev/null' EXIT
        if [ "$manager" = systemd ]; then
            for attempt in $(seq 300); do
                state=$(docker exec "$name" systemctl is-system-running 2>/dev/null || true)
                case $state in running | degraded) break ;; esac
                # It ends when `prepare` fails.
                [ "$(docker inspect --format '{{.State.Running}}' "$name")" = true ] || attempt=300
                [ "$attempt" != 300 ] || { tail -n 50 "$results/prepare.log"; echo "systemd: $state"; exit 1; }
                sleep 2
            done
            docker exec "$name" sh -c \
                "echo 'tv ALL=(root) NOPASSWD: ALL' >/etc/sudoers.d/tv && loginctl enable-linger tv"
        fi
        rm -f "$results/prepare.log"
        docker exec --user 1000 "$name" sh "$here" "$manager" test
        ;;
esac
