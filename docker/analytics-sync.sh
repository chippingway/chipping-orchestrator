#!/usr/bin/env bash
# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
#
# The operator's host-side steps for the analytics sync
# docker/analytics-sync.yml defines, run from any directory with the Docker
# CLI, Compose, and flock:
#
#   check    refuse settings the sync cannot run on: settings Compose cannot
#            render the service from; a LOG_DIR, ANALYTICS_DB_PASSFILE,
#            ANALYTICS_DB_HOST, ANALYTICS_DB_NAME, ANALYTICS_DB_USER,
#            ANALYTICS_DB_NETWORK, SYNC_IMAGE, SYNC_OUTPUT, or SYNC_LOCK holding
#            a character Compose's JSON rendering escapes: a line break, another
#            control character below U+0020, a quote, a backslash, or a byte
#            that is not UTF-8; a LOG_DIR that is not an absolute, normalized,
#            existing directory; an ANALYTICS_LOG_PATH that is not an absolute
#            path inside it, as written and with links resolved, in an existing
#            directory, unless it is empty, off, disabled, or none, which turns
#            the replay off; an ANALYTICS_DB_PASSFILE that is not an absolute
#            path to an existing regular file this account reads, that its group
#            or others may access, which libpq ignores, or that lies inside
#            LOG_DIR, which the container mounts; an ANALYTICS_DB_HOST,
#            ANALYTICS_DB_NAME, or ANALYTICS_DB_USER holding a character the URL
#            built from them would read as more than itself; an
#            ANALYTICS_DB_URL, POSTGRES_PASSWORD, or PGPASSWORD the settings
#            file sets, whose values it never prints, unless the shell exports
#            the same name, whose value Compose reads in the file's place and so
#            hides the file's from this check; an ANALYTICS_DB_NETWORK Docker
#            has not got; containers on that network Docker cannot all inspect;
#            an ANALYTICS_DB_HOST ending in a dot, which Docker's DNS answers as
#            the name without it, naming one of the fixed names Docker's
#            /etc/hosts gives every container (localhost, ip6-localhost,
#            ip6-loopback, ip6-localnet, ip6-mcastprefix, ip6-allnodes, or
#            ip6-allrouters, in any case), which the sync container resolves
#            from that file, written as an IPv4 address in any form the resolver
#            reads as one, which the sync container connects to without asking
#            Docker's DNS, or that no running container there answers to, more
#            than one answers to, or whose one container does not expose port
#            5432, names compared without regard to case, as Docker's DNS
#            answers them; a SYNC_IMAGE this host has not got; a SYNC_OUTPUT or
#            SYNC_LOCK that is not an absolute path outside this checkout in an
#            existing directory, or that is the JSONL file the replay reads, its
#            path trimmed of the spaces around it, or the database's password
#            file, whether named as written, through a link, or by a hard link;
#            and an ANALYTICS_LOG_PATH the importer may read as another file:
#            one holding such a character, or one beginning or ending with a
#            character other than printable ASCII, which Python's strip() may
#            trim. A character the rendering leaves as itself, such as DEL,
#            passes this escape check; the checks above that a setting meets
#            besides, such as the URL's characters and the JSONL path's
#            printable ends, still apply. Report the container answering the
#            alias, a replay turned off, and the image's ID
#   render [OPTION ...]
#            print the service as run starts it: `docker compose config OPTION
#            ...`. Rendered as a service, as with no OPTION or with --format,
#            it holds no password; an OPTION that prints Compose's
#            interpolation environment instead, such as --environment, prints
#            every variable the shell exports, a credential included
#   run      take SYNC_LOCK without waiting, check, and replay once in a one-off
#            container removed on exit: append a start line, the check's report
#            or refusals, the sync's own output, and an exit line to
#            SYNC_OUTPUT, and exit with the sync's status, 1 for a refusal.
#            While another run holds the lock, run nothing, append a line saying
#            so, and exit 75. A line for a status other than 0 goes to standard
#            error too, which cron mails and systemd keeps. A refusal before
#            SYNC_LOCK and SYNC_OUTPUT are opened -- no flock, no readable
#            settings file, settings Compose cannot read, a setting holding an
#            escaped character as above, an ANALYTICS_LOG_PATH the importer may
#            read as another file, or a SYNC_OUTPUT or SYNC_LOCK the check
#            refuses -- goes to standard error alone. The check's other
#            refusals, such as a JSONL path outside LOG_DIR or an alias no
#            container answers to, come after the lock is taken and the start
#            line written: they go to SYNC_OUTPUT, and standard error gets only
#            the exit line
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
# The values the sync reads as the sink turned off, lowercased: empty, or a
# word that disables it, with any surrounding whitespace.
readonly DISABLED_PATH='^[[:space:]]*(off|disabled|none)?[[:space:]]*$'
# The settings the check reads a value of, besides ANALYTICS_LOG_PATH, which
# it reads off a JSON rendering where a line break, another control character
# below U+0020, a quote, a backslash, and a byte that is not UTF-8 each show
# as an escape.
readonly CHECKED_SETTINGS=(
    LOG_DIR ANALYTICS_DB_PASSFILE ANALYTICS_DB_HOST ANALYTICS_DB_NAME ANALYTICS_DB_USER ANALYTICS_DB_NETWORK
    SYNC_IMAGE SYNC_OUTPUT SYNC_LOCK
)
# A JSON string, its contents captured.
readonly JSON_STRING='"(([^"\\]|\\.)*)"'
# The fixed names Docker's /etc/hosts gives every container, which the sync
# container resolves from that file rather than through Docker's DNS.
readonly HOSTS_FILE_NAMES=(
    localhost ip6-localhost ip6-loopback ip6-localnet ip6-mcastprefix ip6-allnodes ip6-allrouters
)
# A host the resolver reads as an IPv4 address, in any form inet_aton takes:
# one to four parts, each decimal, octal, or hexadecimal. The sync container
# connects to it without asking Docker's DNS.
readonly NUMERIC_HOST='^(0[xX][[:xdigit:]]*|[0-9]+)([.](0[xX][[:xdigit:]]*|[0-9]+)){0,3}$'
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
# ANALYTICS_LOG_PATH as the service reads it, and why the importer could read
# another file from it than the check does, if it could.
log_path=
log_path_problem=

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
    read_rendered_settings
}

# The rendering the values the check reads come from: the checked settings,
# each empty where it is unset, and ANALYTICS_LOG_PATH as the service is handed
# it, LOG_DIR/analytics.jsonl where it is unset alone.
# shellcheck disable=SC2016
rendered_settings_spec() {
    local name
    printf 'services: {}\nx-log-path: ${ANALYTICS_LOG_PATH-${LOG_DIR-}/analytics.jsonl}\nx-settings:\n'
    for name in "${CHECKED_SETTINGS[@]}"; do
        printf '  %s: ${%s-}\n' "$name" "$name"
    done
}

# The value a JSON string Compose rendered stands for. Compose doubles every
# dollar sign so the rendering would interpolate back to the value, and
# escapes three characters for HTML: each stands for the character itself.
# Any other escape is left in.
rendered_value() {
    local value=${1//'$$'/'$'}
    value=${value//'\u0026'/'&'}
    value=${value//'\u003c'/'<'}
    printf '%s' "${value//'\u003e'/'>'}"
}

# Read the checked settings and ANALYTICS_LOG_PATH off their JSON rendering
# rather than off the list above, which a value spanning lines would leave cut
# short, and refuse one whose rendering is left holding an escape: what the
# check would read of it is not what Compose hands the service.
read_rendered_settings() {
    local rendered name pattern encoded
    rendered=$(docker compose --env-file "$SETTINGS" -f - config --format json <<< "$(rendered_settings_spec)") ||
        die "Compose cannot read $SETTINGS."
    for name in "${CHECKED_SETTINGS[@]}"; do
        pattern="\"$name\": $JSON_STRING"
        [[ "$rendered" =~ $pattern ]] || die "Compose renders no $name from $SETTINGS."
        encoded=${BASH_REMATCH[1]}
        settings[$name]=$(rendered_value "$encoded")
        if [[ "${settings[$name]}" == *\\* ]]; then
            refuse "$name, rendered \"$encoded\", holds a line break, a control character, a quote, a backslash," \
                "or a byte that is not UTF-8; write it on one line, as itself."
        fi
    done
    pattern="\"x-log-path\": $JSON_STRING"
    [[ "$rendered" =~ $pattern ]] || die "Compose renders no ANALYTICS_LOG_PATH from $SETTINGS."
    read_log_path "${BASH_REMATCH[1]}"
}

# Read ANALYTICS_LOG_PATH off its rendering, RENDERED. Trimmed of the spaces
# around it, it is the file the importer opens only while no escape is left in
# it and it begins and ends with printable ASCII: Python's strip() also trims
# control characters and blanks beyond ASCII, which this does not.
read_log_path() {
    local LC_ALL=C rendered=$1 value
    value=$(rendered_value "$rendered")
    value=${value#"${value%%[![:space:]]*}"}
    log_path=${value%"${value##*[![:space:]]}"}
    if [[ "$log_path" == *\\* ]]; then
        log_path_problem="ANALYTICS_LOG_PATH, rendered \"$rendered\", holds a line break, a control character, a quote,"
        log_path_problem+=" a backslash, or a byte that is not UTF-8"
    elif [[ -n "$log_path" && ("$log_path" != [[:graph:]]* || "$log_path" != *[[:graph:]]) ]]; then
        log_path_problem="ANALYTICS_LOG_PATH \"$log_path\" begins or ends with a character other than printable ASCII"
    fi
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

# Whether PATH and OTHER name one file: the same inode where both exist, hard
# links included, or the same path with every link resolved.
same_file() {
    [[ "$1" -ef "$2" || "$(realpath -m -- "$1")" == "$(realpath -m -- "$2")" ]]
}

# The JSONL file a run replays, or nothing where the settings turn the replay
# off.
replayed_path() {
    if [[ ! "${log_path,,}" =~ $DISABLED_PATH ]]; then
        printf '%s' "$log_path"
    fi
}

check_logs() {
    local log_dir
    log_dir=$(setting LOG_DIR)
    if ! normalized "$log_dir"; then
        refuse "LOG_DIR is \"$log_dir\", not an absolute, normalized path."
        return
    fi
    if [[ ! -d "$log_dir" ]]; then
        refuse "LOG_DIR $log_dir is not an existing directory; Compose does not create it."
        return
    fi
    if [[ -n "$log_path_problem" ]]; then
        return
    fi
    if [[ "${log_path,,}" =~ $DISABLED_PATH ]]; then
        reports+=("ANALYTICS_LOG_PATH \"$log_path\" turns the replay off: a run imports nothing.")
    elif ! normalized "$log_path" || ! inside "$log_path" "$log_dir" ||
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
# DNS names, and the ports it exposes: NAME|NAMES|PORTS. Docker's DNS answers
# a name whatever its case, so the check compares them lowercased.
answers_template() {
    # shellcheck disable=SC2016
    printf '{{.Name}}|{{with index .NetworkSettings.Networks "%s"}}%s%s{{end}}|%s' "$1" \
        '{{range .Aliases}}{{.}} {{end}}' '{{range .DNSNames}}{{.}} {{end}}' \
        '{{range $port, $value := .Config.ExposedPorts}}{{$port}} {{end}}'
}

check_network() {
    local network host listed answers name names ports
    local -a ids=() answering=() exposing=()
    network=$(setting ANALYTICS_DB_NETWORK)
    host=$(setting ANALYTICS_DB_HOST analytics-db)
    if [[ ! "$network" =~ $PLAIN_NAME ]]; then
        refuse "ANALYTICS_DB_NETWORK is \"$network\", not a Docker network's name."
        return
    fi
    # Docker's DNS answers a name ending in a dot as the name without it, so no
    # alias compared as written below is the container such a name reaches.
    if [[ "$host" == *. ]]; then
        refuse "ANALYTICS_DB_HOST is \"$host\"; Docker's DNS answers it as ${host%.}, not as written," \
            "so name the database without the final dot."
        return
    fi
    if [[ " ${HOSTS_FILE_NAMES[*]} " == *" ${host,,} "* ]]; then
        refuse "ANALYTICS_DB_HOST is \"$host\"; the sync container's /etc/hosts answers it, whatever container" \
            "on $network answers to it, so name the database by its Compose service name."
        return
    fi
    if [[ "$host" =~ $NUMERIC_HOST ]]; then
        refuse "ANALYTICS_DB_HOST is \"$host\", an address the sync container connects to without asking" \
            "Docker's DNS, whatever container on $network answers to it, so name the database by its" \
            "Compose service name."
        return
    fi
    if ! listed=$(docker network inspect --format "$NETWORK_CONTAINERS" "$network" 2>/dev/null); then
        refuse "Docker has no network $network;" \
            "the analytics database's Compose project creates it when it starts."
        return
    fi
    mapfile -t ids < <(grep -v '^$' <<< "$listed" || true)
    if ((${#ids[@]})); then
        if ! answers=$(docker container inspect --format "$(answers_template "$network")" "${ids[@]}"); then
            refuse "Docker could not inspect every container on $network, so whether one alone answers to" \
                "$host is unknown."
            return
        fi
        while IFS='|' read -r name names ports; do
            name=${name#/}
            if [[ " ${name,,} ${names,,} " == *" ${host,,} "* ]]; then
                answering+=("$name")
                if [[ " $ports " == *" 5432/tcp "* ]]; then
                    exposing+=("$name")
                fi
            fi
        done <<< "$answers"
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
# this checkout and apart from the JSONL file it replays and the database's
# password file, either of which run would otherwise append to before the
# container starts.
check_output_path() {
    local name=$1 path=$2 replayed passfile
    replayed=$(replayed_path)
    passfile=$(setting ANALYTICS_DB_PASSFILE)
    if ! normalized "$path"; then
        refuse "$name is \"$path\", not an absolute, normalized path."
    elif resolves_inside "$path" "$CHECKOUT"; then
        refuse "$name $path lies inside the checkout $CHECKOUT; keep the sync's output outside it."
    elif [[ -n "$replayed" ]] && same_file "$path" "$replayed"; then
        refuse "$name $path is the JSONL file the sync replays, ANALYTICS_LOG_PATH $replayed;" \
            "keep the sync's output apart from it."
    elif [[ -n "$passfile" ]] && same_file "$path" "$passfile"; then
        refuse "$name $path is the database's password file, ANALYTICS_DB_PASSFILE $passfile;" \
            "keep the sync's output apart from it."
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
    if [[ -n "$log_path_problem" ]]; then
        refuse "$log_path_problem, so the importer may read another file than the one this check keeps" \
            "SYNC_OUTPUT and SYNC_LOCK apart from; write the path alone."
        return
    fi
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
