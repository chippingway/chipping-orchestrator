#!/usr/bin/env bash
# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
#
# The operator's host-side steps for the agent service docker/compose.yml
# defines, run from any directory with the Docker CLI and Compose:
#
#   check        refuse settings that hand the container more of the host than
#                its project directory and logs leaf: a path that is not an
#                absolute, normalized, existing directory; a project directory
#                and logs leaf that overlap each other or the container's
#                home; either of them overlapping the external state
#                directory, ~/.local/state/chipping-orchestrator, anywhere but
#                its logs leaf; and either of them holding the host's home,
#                the settings file, Docker's data root, or the home volume's
#                storage. A local home volume that binds an existing
#                directory hands the container that directory too, which is
#                held to the same refusals and kept apart from both; one whose
#                directory is missing is only reported as unmeasured, and
#                Docker refuses to mount it. Report the space on each,
#                and on the home volume's storage, which bounds what the
#                container can write there
#   probe PLAN   run docker/reachability.py on PLAN in a one-off container of
#                the service, removed on exit, on the service's network and as
#                its account, and exit with its status
#
# Settings come from the environment:
#
#   DEPLOYMENT_ENV  the deployment's settings file, which every Compose command
#                   here is given with --env-file (default
#                   ~/.config/chipping-orchestrator/deployment.env)
#
# Compose takes a setting exported in the shell over the file's, and so does
# every check here. Nothing here changes a file, a volume, or a container but
# the one-off probe's. docs/configuration/operations.md has the runbook.
set -euo pipefail

readonly HOME_TARGET=/home/agent
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
readonly COMPOSE_FILE="$here/compose.yml"
readonly PROBES="$here/reachability.py"
readonly SETTINGS=${DEPLOYMENT_ENV:-$HOME/.config/chipping-orchestrator/deployment.env}
# The external storage layout's state directory, which holds the analytics
# database and its backups beside the logs leaf.
readonly STATE=$HOME/.local/state/chipping-orchestrator
# The settings the check reads, as Compose interpolates them; the directories
# among them that exist, resolved; and what the check refuses.
declare -A settings=() resolved=()
problems=()

usage() {
    cat >&2 <<'EOF'
usage: deployment.sh check
       deployment.sh probe PLAN
EOF
    exit 2
}

die() {
    printf 'deployment: %s\n' "$1" >&2
    if (($# > 1)); then
        printf '  %s\n' "${@:2}" >&2
    fi
    exit 1
}

compose() {
    docker compose --env-file "$SETTINGS" -f "$COMPOSE_FILE" "$@"
}

check_settings_file() {
    if [[ ! -f "$SETTINGS" || ! -r "$SETTINGS" ]]; then
        die "$SETTINGS is not a readable settings file." \
            "Copy docker/deployment.env.example there, or name another with DEPLOYMENT_ENV."
    fi
}

read_settings() {
    local environment line
    environment=$(compose config --environment) || die "Compose cannot read the settings in $SETTINGS."
    while IFS= read -r line; do
        case "${line%%=*}" in
            PROJECT_DIR | LOG_DIR | AGENT_HOME_VOLUME) settings[${line%%=*}]=${line#*=} ;;
        esac
    done <<< "$environment"
}

# Whether the path $1 is the path $2 or lies below it.
inside() {
    [[ "$1" == "$2" || "$1" == "${2%/}/"* ]]
}

# Refuses the directory $1 names, $2, unless it is an absolute, normalized,
# existing directory apart from the container's home, the host's home, the
# state directory outside its logs leaf, and the settings file; records where
# it resolves to.
check_directory() {
    local name=$1 value=$2 path state
    if [[ "$value" != /* ]]; then
        problems+=("$name is \"$value\", not an absolute path.")
        return
    fi
    if [[ "$(realpath -m -s -- "$value")" != "$value" ]]; then
        problems+=("$name is $value, not a normalized path: write it without ., .., //, or a trailing /.")
        return
    fi
    if [[ ! -d "$value" ]]; then
        problems+=("$name $value is not an existing directory; Compose does not create it.")
        return
    fi
    path=$(realpath -e -- "$value")
    resolved[$name]=$path
    if [[ "$path" == / ]]; then
        problems+=("$name $value is the host's root directory.")
    fi
    if inside "$value" "$HOME_TARGET" || inside "$HOME_TARGET" "$value"; then
        problems+=("$name $value overlaps $HOME_TARGET, the container's home.")
    fi
    if inside "$(realpath -m -- "$HOME")" "$path"; then
        problems+=("$name $value holds the host home, $HOME.")
    fi
    state=$(realpath -m -- "$STATE")
    if inside "$state" "$path" || { inside "$path" "$state" && ! inside "$path" "$state/logs"; }; then
        problems+=("$name $value overlaps $STATE, which holds the analytics database and backups beside its logs leaf.")
    fi
    if inside "$(realpath -e -- "$SETTINGS")" "$path"; then
        problems+=("$name $value holds the settings file $SETTINGS.")
    fi
}

# What the filesystem holding $2 offers, for the report line named $1.
capacity() {
    local line
    if line=$(df -hP -- "$2" 2> /dev/null \
        | awk 'NR == 2 { print $2 " filesystem mounted on " $6 ", " $4 " free" }'); then
        printf 'deployment: %s %s: %s\n' "$1" "$2" "${line:-of unknown size}"
    fi
}

# Reports what the filesystem holding the home volume $1 offers: Docker's data
# root $4 for a local volume without a device, the directory a local volume
# binds as its device $3, and nothing measured for any other driver $2 or
# device, whose storage the operator measures where it is mounted.
volume_capacity() {
    if [[ "$2" == local && -z "$3" ]]; then
        capacity "the home volume $1, in Docker's data root," "$4"
    elif [[ "$2" == local && -d "$3" ]]; then
        capacity "the home volume $1, bound to" "$3"
    else
        printf 'deployment: the home volume %s, driver %s, device %s, is on storage the check does not measure.\n' \
            "$1" "$2" "${3:-none}"
    fi
}

check() {
    check_settings_file
    compose config --quiet || die "Compose cannot render the service from $SETTINGS."
    read_settings
    local root volume mountpoint='' device='' driver='' name path storage=''
    check_directory PROJECT_DIR "${settings[PROJECT_DIR]:-}"
    check_directory LOG_DIR "${settings[LOG_DIR]:-}"
    if [[ -n "${resolved[PROJECT_DIR]:-}" && -n "${resolved[LOG_DIR]:-}" ]] \
        && { inside "${resolved[PROJECT_DIR]}" "${resolved[LOG_DIR]}" \
            || inside "${resolved[LOG_DIR]}" "${resolved[PROJECT_DIR]}"; }; then
        problems+=("PROJECT_DIR ${settings[PROJECT_DIR]} and LOG_DIR ${settings[LOG_DIR]} overlap.")
    fi
    root=$(docker info --format '{{.DockerRootDir}}') || die "the Docker daemon did not answer."
    volume=${settings[AGENT_HOME_VOLUME]:-}
    if mountpoint=$(docker volume inspect --format '{{.Mountpoint}}' -- "$volume" 2> /dev/null); then
        device=$(docker volume inspect --format '{{index .Options "device"}}' -- "$volume")
        driver=$(docker volume inspect --format '{{.Driver}}' -- "$volume")
    else
        problems+=("the home volume $volume does not exist; provision it with docker/bootstrap.sh volume.")
    fi
    # The device as Docker mounts it: normalizing it here would collapse a
    # `..` the kernel takes after following a symlink, and judge another
    # directory than the one the container gets.
    if [[ "$driver" == local && -d "$device" ]]; then
        check_directory "the home volume's storage" "$device"
        storage=${resolved["the home volume's storage"]:-}
    fi
    if [[ -n "$storage" ]] && inside "$root" "$storage"; then
        problems+=("the home volume's storage $device holds Docker's data root, $root.")
    fi
    for name in PROJECT_DIR LOG_DIR; do
        path=${resolved[$name]:-}
        if [[ -z "$path" ]]; then
            continue
        fi
        if inside "$root" "$path"; then
            problems+=("$name ${settings[$name]} holds Docker's data root, $root.")
        fi
        if [[ -n "$mountpoint" ]] && inside "$mountpoint" "$path"; then
            problems+=("$name ${settings[$name]} holds the home volume $volume, at $mountpoint.")
        fi
        if [[ "$device" == /* ]] && inside "$(realpath -m -- "$device")" "$path"; then
            problems+=("$name ${settings[$name]} holds the storage of the home volume $volume, $device.")
        fi
        if [[ -n "$storage" ]] && inside "$path" "$storage"; then
            problems+=("the home volume's storage $device holds $name ${settings[$name]}.")
        fi
    done
    if ((${#problems[@]})); then
        die "$SETTINGS would hand the agent container more of the host than its two directories:" "${problems[@]}"
    fi
    capacity PROJECT_DIR "${settings[PROJECT_DIR]}"
    capacity LOG_DIR "${settings[LOG_DIR]}"
    volume_capacity "$volume" "$driver" "$device" "$root"
    printf 'deployment: %s passes the check.\n' "$SETTINGS"
}

probe() {
    local plan=$1
    if [[ ! -f "$plan" || ! -r "$plan" ]]; then
        die "the plan $plan is not a readable file."
    fi
    check_settings_file
    local script
    script=$(< "$PROBES")
    exec docker compose --env-file "$SETTINGS" -f "$COMPOSE_FILE" run --rm --no-deps -T \
        --entrypoint python3 agent -I -c "$script" < "$plan"
}

case "${1-}" in
    check)
        (($# == 1)) || usage
        check
        ;;
    probe)
        (($# == 2)) || usage
        probe "$2"
        ;;
    *)
        usage
        ;;
esac
