#!/usr/bin/env bash
# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
#
# The operator's host-side steps for the analytics sync
# docker/analytics-sync.yml defines, run from any directory with the Docker
# CLI, Compose, and flock:
#
#   check    refuse settings the sync cannot run on: settings Compose cannot
#            render the service from; a LOG_DIR that is not an absolute,
#            normalized, existing directory; an ANALYTICS_LOG_PATH that is not
#            an absolute path inside it, as written and with links resolved,
#            in an existing directory; an ANALYTICS_DB_PASSFILE that is not an
#            absolute path to an existing regular file this account reads,
#            that its group or others may access, which libpq ignores, or that
#            lies inside LOG_DIR, which the container mounts; an
#            ANALYTICS_DB_HOST, ANALYTICS_DB_NAME, or ANALYTICS_DB_USER holding
#            a character the URL built from them would read as more than
#            itself; an ANALYTICS_DB_URL, POSTGRES_PASSWORD, or PGPASSWORD the
#            settings file sets, whose values it never prints; an
#            ANALYTICS_DB_NETWORK Docker has not got; an ANALYTICS_DB_HOST no
#            running container on that network answers to, more than one
#            answers to, or whose one container does not expose port 5432; a
#            SYNC_IMAGE this host has not got; and a SYNC_OUTPUT or SYNC_LOCK
#            that is not an absolute path outside this checkout in an existing
#            directory. Report the container answering the alias and the
#            image's ID
#   render [OPTION ...]
#            print the service as run starts it: `docker compose config
#            OPTION ...`, which holds no password
#   run      take SYNC_LOCK without waiting, check, and replay once in a
#            one-off container removed on exit: append a start line, the
#            check's report or refusals, the sync's own output, and an exit
#            line to SYNC_OUTPUT, and exit with the sync's status, 1 for a
#            refusal. While another run holds the lock, run nothing, append a
#            line saying so, and exit 75. A line for a status other than 0
#            goes to standard error too, which cron mails and systemd keeps
#
# Settings come from the environment:
#
#   SYNC_ENV  the sync's settings file, which every Compose command here is
#             given with --env-file (default
#             ~/.config/chipping-orchestrator/analytics-sync.env)
#
# Compose takes a setting exported in the shell over the file's, and so does
# every check here. Nothing here changes anything but SYNC_OUTPUT, SYNC_LOCK,
# and the one-off container run starts and removes. The runbook is in
# docs/observability/analytics-database.md.
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
readonly COMPOSE_FILE="$here/analytics-sync.yml"
readonly CHECKOUT=${here%/*}
readonly SETTINGS=${SYNC_ENV:-$HOME/.config/chipping-orchestrator/analytics-sync.env}
readonly SERVICE=sync
readonly DEFAULT_IMAGE=chipping-orchestrator:runtime
readonly DEFAULT_OUTPUT=$HOME/.local/state/chipping-orchestrator/logs/analytics-sync.log
# EX_TEMPFAIL: another run holds the lock, and this one ran nothing.
readonly BUSY=75
# What the URL the service builds reads as itself in its user, host, and
# path, and what Docker names a network with.
readonly PLAIN_NAME='^[A-Za-z0-9][A-Za-z0-9_.-]*$'
# The settings a database credential goes by, which belong in no settings
# file: the password is the password file's alone.
readonly SECRET_NAMES=(ANALYTICS_DB_URL POSTGRES_PASSWORD PGPASSWORD)
# The containers attached to a network, one ID a line: a stopped container is
# attached to none.
# shellcheck disable=SC2016
readonly NETWORK_CONTAINERS='{{range $id, $endpoint := .Containers}}{{$id}}{{"\n"}}{{end}}'
# The settings Compose reads, the shell's over the file's; what the check
# reports; and what it refuses.
declare -A settings=()
reports=()
problems=()

usage() {
    cat >&2 <<'EOF'
usage: analytics-sync.sh check
       analytics-sync.sh render [OPTION ...]
       analytics-sync.sh run
EOF
    exit 2
}

die() {
    printf 'analytics-sync: %s\n' "$*" >&2
    exit 1
}

# Refuse the settings for the reason the words make, joined.
refuse() {
    problems+=("$*")
}

compose() {
    docker compose --env-file "$SETTINGS" -f "$COMPOSE_FILE" "$@"
}

check_settings_file() {
    if [[ ! -f "$SETTINGS" || ! -r "$SETTINGS" ]]; then
        die "$SETTINGS is not a readable settings file;" \
            "copy docker/analytics-sync.env.example there, or name another with SYNC_ENV."
    fi
}

# The settings as Compose reads them, asked of a file with no service, so
# that a required setting left out stops nothing here.
read_settings() {
    local environment line
    environment=$(docker compose --env-file "$SETTINGS" -f - config --environment <<< 'services: {}') ||
        die "Compose cannot read $SETTINGS."
    while IFS= read -r line; do
        if [[ "$line" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]]; then
            settings[${line%%=*}]=${line#*=}
        fi
    done <<< "$environment"
}

# A setting, or DEFAULT where it is unset or empty, as Compose's `:-` reads it.
setting() {
    local value=${settings[$1]:-}
    printf '%s' "${value:-${2:-}}"
}

normalized() {
    [[ "$1" == /* && "$1" != *//* && "$1/" != */./* && "$1/" != */../* && ("$1" == / || "$1" != */) ]]
}

# Whether PATH lies strictly inside DIRECTORY.
inside() {
    [[ "$2" == / || "$1" == "$2"/* ]]
}

# Whether PATH lies inside DIRECTORY as written or with every link resolved.
resolves_inside() {
    inside "$1" "$2" || inside "$(realpath -m -- "$1")" "$(realpath -m -- "$2")"
}

check_render() {
    local refusal
    if ! refusal=$(compose config --quiet 2>&1); then
        refuse "Compose cannot render the service from $SETTINGS: ${refusal:-no reason given}"
    fi
}

check_logs() {
    local log_dir log_path
    log_dir=$(setting LOG_DIR)
    log_path=$(setting ANALYTICS_LOG_PATH "$log_dir/analytics.jsonl")
    if ! normalized "$log_dir"; then
        refuse "LOG_DIR is \"$log_dir\", not an absolute, normalized path."
        return
    fi
    if [[ ! -d "$log_dir" ]]; then
        refuse "LOG_DIR $log_dir is not an existing directory; Compose does not create it."
        return
    fi
    if ! normalized "$log_path" || ! inside "$log_path" "$log_dir" ||
        ! inside "$(realpath -m -- "$log_path")" "$(realpath -- "$log_dir")"; then
        refuse "ANALYTICS_LOG_PATH $log_path does not lie inside LOG_DIR $log_dir," \
            "the one directory the container mounts."
    elif [[ ! -d "${log_path%/*}" ]]; then
        refuse "ANALYTICS_LOG_PATH $log_path is in no existing directory."
    fi
}

check_password_file() {
    local passfile mode log_dir
    passfile=$(setting ANALYTICS_DB_PASSFILE)
    log_dir=$(setting LOG_DIR)
    if ! normalized "$passfile"; then
        refuse "ANALYTICS_DB_PASSFILE is \"$passfile\", not an absolute, normalized path."
        return
    fi
    if [[ ! -f "$passfile" || ! -r "$passfile" ]]; then
        refuse "ANALYTICS_DB_PASSFILE $passfile is not an existing regular file this account can read."
        return
    fi
    mode=$(stat -L -c %a -- "$passfile")
    if ((8#$mode & 8#077)); then
        refuse "ANALYTICS_DB_PASSFILE $passfile has mode $mode; libpq ignores a password file" \
            "its group or others can access, so give it mode 0600."
    fi
    if normalized "$log_dir" && resolves_inside "$passfile" "$log_dir"; then
        refuse "ANALYTICS_DB_PASSFILE $passfile lies inside LOG_DIR $log_dir, which the container mounts."
    fi
}

check_url_parts() {
    local name value
    local -A defaults=(
        [ANALYTICS_DB_HOST]=analytics-db [ANALYTICS_DB_NAME]=orchestrator_analytics [ANALYTICS_DB_USER]=orchestrator
    )
    for name in ANALYTICS_DB_HOST ANALYTICS_DB_NAME ANALYTICS_DB_USER; do
        value=$(setting "$name" "${defaults[$name]}")
        if [[ ! "$value" =~ $PLAIN_NAME ]]; then
            refuse "$name is \"$value\"; the database URL takes letters, digits, '.', '_', and '-' there," \
                "starting with a letter or digit."
        fi
    done
}

check_secret_names() {
    local name
    for name in "${SECRET_NAMES[@]}"; do
        # Compose holds it, and this shell does not export it: the file sets it.
        if [[ -n "${settings[$name]+set}" && -z "${!name+set}" ]]; then
            refuse "$SETTINGS sets $name; the password belongs in ANALYTICS_DB_PASSFILE alone, and the" \
                "service builds the URL from ANALYTICS_DB_HOST, ANALYTICS_DB_NAME, and ANALYTICS_DB_USER."
        fi
    done
}

# What a container answers to on NETWORK, its name and network aliases and
# DNS names, and the ports it exposes: NAME|NAMES|PORTS.
answers_template() {
    # shellcheck disable=SC2016
    printf '{{.Name}}|{{with index .NetworkSettings.Networks "%s"}}%s%s{{end}}|%s' "$1" \
        '{{range .Aliases}}{{.}} {{end}}' '{{range .DNSNames}}{{.}} {{end}}' \
        '{{range $port, $value := .Config.ExposedPorts}}{{$port}} {{end}}'
}

check_network() {
    local network host listed name names ports
    local -a ids=() answering=() exposing=()
    network=$(setting ANALYTICS_DB_NETWORK)
    host=$(setting ANALYTICS_DB_HOST analytics-db)
    if [[ ! "$network" =~ $PLAIN_NAME ]]; then
        refuse "ANALYTICS_DB_NETWORK is \"$network\", not a Docker network's name."
        return
    fi
    if ! listed=$(docker network inspect --format "$NETWORK_CONTAINERS" "$network" 2>/dev/null); then
        refuse "Docker has no network $network;" \
            "the analytics database's Compose project creates it when it starts."
        return
    fi
    mapfile -t ids < <(grep -v '^$' <<< "$listed" || true)
    if ((${#ids[@]})); then
        while IFS='|' read -r name names ports; do
            name=${name#/}
            if [[ " $name $names " == *" $host "* ]]; then
                answering+=("$name")
                if [[ " $ports " == *" 5432/tcp "* ]]; then
                    exposing+=("$name")
                fi
            fi
        done < <(docker container inspect --format "$(answers_template "$network")" "${ids[@]}")
    fi
    case ${#answering[@]} in
        0)
            refuse "No running container on $network answers to $host;" \
                "start the analytics database, or set ANALYTICS_DB_HOST to its Compose service name."
            ;;
        1)
            if ((${#exposing[@]})); then
                reports+=("ANALYTICS_DB_HOST $host on $network: ${answering[0]}, port 5432")
            else
                refuse "${answering[0]}, the one container answering to $host on $network," \
                    "does not expose port 5432."
            fi
            ;;
        *)
            refuse "${#answering[@]} containers on $network answer to $host, so a connection could reach" \
                "any of them: ${answering[*]}. Give the database an alias no other container there answers to."
            ;;
    esac
}

check_image() {
    local image id
    image=$(setting SYNC_IMAGE "$DEFAULT_IMAGE")
    if id=$(docker image inspect --format '{{.Id}}' "$image" 2>/dev/null); then
        reports+=("SYNC_IMAGE $image: image $id")
    else
        refuse "This host has no image $image; build the runtime image, or name one with SYNC_IMAGE."
    fi
}

# Refuse an output or lock path NAME is set to that run cannot keep outside
# this checkout.
check_output_path() {
    local name=$1 path=$2
    if ! normalized "$path"; then
        refuse "$name is \"$path\", not an absolute, normalized path."
    elif resolves_inside "$path" "$CHECKOUT"; then
        refuse "$name $path lies inside the checkout $CHECKOUT; keep the sync's output outside it."
    elif [[ ! -d "${path%/*}" ]]; then
        refuse "$name $path is in no existing directory."
    elif [[ -e "$path" && ! -f "$path" ]]; then
        refuse "$name $path is not a regular file."
    fi
}

output_path() {
    setting SYNC_OUTPUT "$DEFAULT_OUTPUT"
}

lock_path() {
    setting SYNC_LOCK "$(output_path).lock"
}

check_outputs() {
    check_output_path SYNC_OUTPUT "$(output_path)"
    check_output_path SYNC_LOCK "$(lock_path)"
}

check() {
    local line
    check_render
    check_logs
    check_password_file
    check_url_parts
    check_secret_names
    check_network
    check_image
    check_outputs
    for line in "${reports[@]}"; do
        printf 'analytics-sync: %s\n' "$line"
    done
    if ((${#problems[@]})); then
        printf 'analytics-sync: %s\n' "${problems[@]}" >&2
        return 1
    fi
    printf 'analytics-sync: %s passes the check.\n' "$SETTINGS"
}

stamp() {
    printf '%s analytics-sync: %s' "$(date -u '+%Y-%m-%d %H:%M:%S UTC')" "$1"
}

# Append LINE to the output, and to standard error where STATUS is not 0;
# then exit with STATUS.
finish() {
    local status=$1 line
    line=$(stamp "$2")
    printf '%s\n' "$line" >> "$OUTPUT"
    if ((status)); then
        printf '%s\n' "$line" >&2
    fi
    exit "$status"
}

run() {
    local lock status=0
    (($# == 0)) || usage
    command -v flock > /dev/null || die "flock is required to keep two runs apart."
    check_settings_file
    read_settings
    check_outputs
    if ((${#problems[@]})); then
        die "${problems[0]}"
    fi
    OUTPUT=$(output_path)
    readonly OUTPUT
    lock=$(lock_path)
    exec {lock_fd}>> "$lock"
    if ! flock --nonblock "$lock_fd"; then
        finish "$BUSY" "skipped: another run holds $lock"
    fi
    printf '%s\n' "$(stamp "start, settings $SETTINGS")" >> "$OUTPUT"
    if ! check >> "$OUTPUT" 2>&1; then
        finish 1 "exit 1: the check refused the settings"
    fi
    compose run --rm --no-deps -T "$SERVICE" >> "$OUTPUT" 2>&1 || status=$?
    finish "$status" "exit $status"
}

(($# > 0)) || usage
command=$1
shift
case $command in
    check)
        (($# == 0)) || usage
        check_settings_file
        read_settings
        check
        ;;
    render)
        check_settings_file
        compose config "$@"
        ;;
    run) run "$@" ;;
    *) usage ;;
esac
