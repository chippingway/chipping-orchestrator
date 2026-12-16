#!/usr/bin/env bash
# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
#
# The operator's host-side steps for the agent image's home, run from any
# directory with the Docker CLI:
#
#   volume               create the named volume mounted as /home/agent if
#                        there is none, and check that it belongs to the
#                        image's account. The script changes no volume: one
#                        still empty is filled from the image's home, owned by
#                        the account with mode 0700, as Docker fills any empty
#                        volume it mounts over a directory, and one owned by
#                        anyone else is refused
#   setup [COMMAND ...]  the same, then the image's setup mode in a container
#                        removed on exit: the image's account, the volume as
#                        its home, and PROJECT_DIR mounted at its own path as
#                        the working directory, as the daemon gets them.
#                        COMMAND, an interactive shell by default, runs with
#                        the container's keyring unlocked and nothing polling.
#
# Settings come from the environment:
#
#   AGENT_IMAGE        the agent image, which must already be on this host
#                      (default chipping-orchestrator:agent)
#   AGENT_HOME_VOLUME  the volume's name (default chipping-orchestrator-agent-home)
#   PROJECT_DIR        for setup: the absolute path of the project directory
#
# The volume is created outside any Compose project. A Compose file that
# mounts it has to declare it by name with `external: true`, so that
# `docker compose down`, with or without `--volumes`, leaves it; declared as an
# ordinary volume, `down --volumes` deletes it. docs/configuration/operations.md
# has the runbook.
set -euo pipefail

readonly HOME_TARGET=/home/agent
readonly LABEL=io.github.chippingway.chipping-orchestrator.agent-home
readonly IMAGE=${AGENT_IMAGE:-chipping-orchestrator:agent}
readonly VOLUME=${AGENT_HOME_VOLUME:-chipping-orchestrator-agent-home}
# Run as root in a throwaway container of the image over the volume, whose
# shell expands it: the volume, filled from the image if it was empty, is held
# to the account's ownership and left as it is.
# shellcheck disable=SC2016
readonly OWNERSHIP='set -eu
account="$(id -u agent):$(id -g agent)"
owner=$(stat -c %u:%g "$1")
if [ "$owner" != "$account" ]; then
    echo "$1 belongs to $owner, not to the account agent, $account." >&2
    exit 1
fi'

usage() {
    cat >&2 <<'EOF'
usage: bootstrap.sh volume
       bootstrap.sh setup [COMMAND ...]
EOF
    exit 2
}

die() {
    printf 'bootstrap: %s\n' "$1" >&2
    if (($# > 1)); then
        printf '  %s\n' "${@:2}" >&2
    fi
    exit 1
}

check_settings() {
    if [[ ! "$VOLUME" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]+$ ]]; then
        die "AGENT_HOME_VOLUME must be a Docker volume name, not \"$VOLUME\"."
    fi
}

check_project() {
    if [[ -z "${PROJECT_DIR:-}" ]]; then
        die "PROJECT_DIR must name the project directory the daemon mounts."
    fi
    if [[ "$PROJECT_DIR" != /* || "$PROJECT_DIR" == *,* ]]; then
        die "PROJECT_DIR must be an absolute path without a comma, not \"$PROJECT_DIR\"."
    fi
    if [[ ! -d "$PROJECT_DIR" ]]; then
        die "PROJECT_DIR $PROJECT_DIR is not a directory."
    fi
}

provision_volume() {
    if ! docker image inspect "$IMAGE" > /dev/null 2>&1; then
        die "the image $IMAGE is not on this host; build it first, or name another with AGENT_IMAGE."
    fi
    # Creating an existing volume returns it unchanged, so a failed inspection
    # changes nothing either.
    if ! docker volume inspect "$VOLUME" > /dev/null 2>&1; then
        docker volume create --label "$LABEL=true" "$VOLUME" > /dev/null
    fi
    if ! docker run --rm --pull never --network none --user 0:0 --entrypoint sh \
        --mount "type=volume,source=$VOLUME,target=$HOME_TARGET" \
        "$IMAGE" -c "$OWNERSHIP" ownership "$HOME_TARGET"; then
        # `agent:` names the account and its login group, which a shared GID gives another name, such as `users`.
        local repair="docker run --rm --user 0:0 --entrypoint chown"
        repair+=" --mount type=volume,source=$VOLUME,target=$HOME_TARGET $IMAGE -R agent: $HOME_TARGET"
        die "the volume $VOLUME cannot be the home of $IMAGE's account; nothing in it was changed." \
            "Rebuild the image with the IDs that own the volume, or, deliberately, give the volume to the account:" \
            "$repair"
    fi
}

setup() {
    check_project
    provision_volume
    local users
    users=$(docker ps --quiet --filter "volume=$VOLUME")
    if [[ -n "$users" ]]; then
        die "a running container already uses $VOLUME; stop it first, so that one keyring daemon writes its keyring."
    fi
    local terminal=()
    if [[ -t 0 && -t 1 ]]; then
        terminal=(--tty)
    fi
    exec docker run --rm --interactive "${terminal[@]}" --init --pull never \
        --mount "type=volume,source=$VOLUME,target=$HOME_TARGET" \
        --mount "type=bind,source=$PROJECT_DIR,target=$PROJECT_DIR" \
        --workdir "$PROJECT_DIR" \
        "$IMAGE" setup "$@"
}

check_settings
case "${1-}" in
    volume)
        (($# == 1)) || usage
        provision_volume
        printf 'bootstrap: %s is ready as the home of %s.\n' "$VOLUME" "$IMAGE"
        ;;
    setup)
        shift
        setup "$@"
        ;;
    *)
        usage
        ;;
esac
