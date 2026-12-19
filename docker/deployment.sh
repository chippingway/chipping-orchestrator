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
#                Docker refuses to mount it. Then refuse polling settings the
#                container cannot use as the host does: a REPOS clone or the
#                WORKTREES_DIR that is not an existing directory below
#                PROJECT_DIR; a worktree root overlapping a clone as the
#                settings spell both, no link resolved; an enabled sink
#                outside LOG_DIR, links followed, or whose directory, as
#                written or as its links resolve, does not exist; and a
#                VERIFY_TIMEOUT that is not a positive number of seconds.
#                Refuse GitHub credentials missing for a repository, which is
#                named; for the deployment as a whole, a token given both
#                ways; before Compose reads any setting with the value of a
#                credential the shell exports in it, a GitHub token under any
#                of its names, an ANALYTICS_DB_URL, off or not, or a
#                POSTGRES_PASSWORD or PGPASSWORD the settings file gives, and
#                a setting Compose fills in from a token, a database URL that
#                is not off, or a database password the shell exports,
#                `$GITHUB_TOKEN` written outside single quotes, Compose's
#                diagnostic for a line it cannot parse quoting that line,
#                whatever it holds; a token file that is the
#                settings file or is not an existing file outside every
#                directory the container mounts; and an AGENT_IMAGE this host
#                does not have. A directory every repository needs that is
#                unset or missing names the repositories polled. Report the
#                space on each directory, and on the home volume's storage,
#                which bounds what the container can write there, and the
#                image's ID and source revision. Whether a token file is
#                readable and holds a token is left to the container's start
#                checks
#   render [OPTION ...]
#                print the service as `up` creates it, token-file binds
#                included: `docker compose config OPTION ...`, refusing only a
#                credential the settings file gives, a setting it fills in
#                from a token or a database URL or password, a token given
#                both ways, and a GITHUB_TOKEN_FILES entry that is not
#                owner/name=/absolute/path or repeats a repository; nothing
#                else is checked, the token files themselves included, which
#                check and up examine
#   up [OPTION ...]
#                check; in token-file mode, make the directory each token file
#                is bound in, in the home volume, as the image's account, since
#                Docker makes a missing one as root; then start the service,
#                or recreate it where its image, settings, or binds changed:
#                `docker compose up --detach OPTION ...`, such as
#                --force-recreate
#   probe PLAN   run docker/reachability.py on PLAN in a one-off container of
#                the service, removed on exit, on the service's network and as
#                its account, and exit with its status; refused where the
#                settings file gives a credential or fills a setting in from
#                a token or a database URL or password, or a token is given
#                both ways, since the service passes an exported GITHUB_TOKEN
#                by name. A placeholder stands in for REPOS, which it does not
#                read, so that a deployment left with none is probed too, its
#                settings checked as the probe reads them
#   transfer-records FROM TO REPOSITORY_ID BACKUP
#                move one repository's host records, the files named for its
#                numeric GitHub id in .issue-writer-claims/, quota retirements
#                included, from the worktree root FROM, which the operator
#                names as the one the repository leaves and whose records are
#                therefore the current ones, to the root TO, so that TO holds
#                exactly those and FROM none; TO's older records of it are
#                replaced by FROM's of the same name, or else removed, each
#                quota retirement removed that did not read {} named, while one
#                replaced is not, its copy kept in the backup like every
#                other, and other repositories' records stay. It reads no
#                deployment settings and needs neither Docker nor Compose.
#                Refused, every record left as it was, though taking the
#                roots' locks may create the lock file in either: while any
#                process holds either root's artifact lock, which a poller
#                holds while it runs where it can open and lock it, polling
#                without it where it cannot, so the lock guards only against
#                the processes holding it, beside stopping every poller of
#                either root; while any process holds one of the repository's
#                records in either root locked, as a poller holds an issue's
#                writer claim while it writes the issue, artifact lock or not;
#                when FROM holds none of the records while TO holds some, or
#                the newest of TO's was modified in a later whole second than
#                the newest of FROM's, an equal second passing; when an
#                argument is not what it should be, one cannot be resolved
#                to the directory it names, the roots overlap, or BACKUP lies
#                in either; when a root's lock is a link or not a
#                regular file; when a namespace is a link or not a directory
#                this account can list and change, or a record is not a
#                regular file, is named as no claim or quota retirement, such
#                as repo-ID-issue-N.lock.bak, or its modification time cannot
#                be read; and
#                while either root holds the journal of a transfer of the
#                repository that did not finish, or anything but a regular
#                file at its name, which it never reads. Both roots' records
#                are copied under the directory BACKUP first, its filesystem
#                synced, and the journal, naming that copy, stays in both
#                roots' namespaces until both hold what the transfer moved;
#                the journals, TO, its namespace, and each record copied
#                there, under a fresh temporary name, are synced before TO's
#                older records and then FROM's are removed, so a failure
#                before FROM's removal leaves every one of FROM's records in
#                place, TO's older ones perhaps removed, and any failure after
#                the journals are written and before they are deleted leaves
#                them for its recovery. The journals are deleted before the
#                last sync of both namespaces, so that sync failing leaves the
#                records moved and no journal
#
# Settings come from the environment:
#
#   DEPLOYMENT_ENV  the deployment's settings file, which every Compose command
#                   here is given with --env-file (default
#                   ~/.config/chipping-orchestrator/deployment.env)
#   GITHUB_TOKEN    where the settings list no token files: the token check
#                   requires, and the one up hands the container by name
#
# Compose takes a setting exported in the shell over the file's, and so does
# every check here. Every command that reads the settings refuses a value
# quoted over lines a further line of which reads NAME=, which the settings
# Compose lists cannot tell from a setting. Nothing here changes a file, a volume, or a container but
# the one-off probe's; what up starts, and the token files' directories it
# makes in the home volume; and, for transfer-records, the records it moves,
# their backup, its journals, and the roots' lock files. The runbook is in
# docs/configuration/operations.md.
set -euo pipefail

readonly HOME_TARGET=/home/agent
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
readonly COMPOSE_FILE="$here/compose.yml"
readonly PROBES="$here/reachability.py"
readonly SETTINGS=${DEPLOYMENT_ENV:-$HOME/.config/chipping-orchestrator/deployment.env}
# The external storage layout's state directory, which holds the analytics
# database and its backups beside the logs leaf.
readonly STATE=$HOME/.local/state/chipping-orchestrator
readonly DEFAULT_IMAGE=chipping-orchestrator:agent
# A repository as GitHub spells owner/name; a token file's path in characters
# neither YAML nor Compose reads as anything but the path; and a positive
# number, such as a numeric GitHub id.
readonly REPOSITORY_NAME='^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$'
readonly PLAIN_PATH='^/[A-Za-z0-9._@+,/-]+$'
readonly POSITIVE='^[1-9][0-9]*$'
# What a sink setting, or the analytics database's URL, reads as off, beside
# an empty value.
readonly SINK_OFF='^(off|disabled|none)$'
# The names a GitHub token goes by, which C-11 keeps out of every settings
# file; the analytics database's URL, which carries its password; and the
# names its password goes by, the server's and libpq's.
readonly TOKEN_NAMES=(GITHUB_TOKEN GH_TOKEN GITHUB_PAT GH_ENTERPRISE_TOKEN GITHUB_ENTERPRISE_TOKEN GIT_TOKEN)
readonly DATABASE_URL=ANALYTICS_DB_URL
readonly DATABASE_NAMES=("$DATABASE_URL" POSTGRES_PASSWORD PGPASSWORD)
# What check refuses, and render and probe too, where both credential modes are given.
readonly BOTH_MODES='this shell exports GITHUB_TOKEN and GITHUB_TOKEN_FILES lists token files; unset it to use them.'
# What each credential carrying a secret is exported as while the check asks
# which settings Compose fills in from one, so that none is read into them.
readonly STANDIN=deployment-check-credential-stand-in
# A link target only a directory satisfies: one ending in `/`, `.`, or `..`.
readonly NAMES_DIRECTORY='(^|/)\.{0,2}$'
# The host records' namespace in a worktree root, and the lock a poller holds
# shared, where it can open and lock it, and a maintenance pass exclusive,
# while it runs over the root.
readonly CLAIMS=.issue-writer-claims
readonly ARTIFACT_LOCK=.artifact-maintenance.lock
# The file a transfer leaves in both roots' namespaces, beside the records,
# until both hold what it moved; named with the repository id.
readonly JOURNAL=.transfer-repo-
# Run as the image's account over the home volume: make each directory a
# token file is bound in, the account's own and owner-only.
# shellcheck disable=SC2016
readonly TOKEN_DIRECTORIES='for directory; do
    mkdir -p "$directory" && chmod 0700 "$directory" && continue
    echo "cannot make $directory as $(id -un)" >&2
    exit 1
done'
# The settings the check reads, as Compose interpolates them; the directories
# among them that exist, resolved; the repositories REPOS lists, with their
# clones; the token file listed for each repository, in the order listed; and
# what the check refuses. And the credentials Compose holds, read apart.
declare -A settings=() resolved=() clones=() token_paths=() credentials=()
repositories=()
token_order=()
problems=()

usage() {
    cat >&2 <<'EOF'
usage: deployment.sh check
       deployment.sh render [OPTION ...]
       deployment.sh up [OPTION ...]
       deployment.sh probe PLAN
       deployment.sh transfer-records FROM TO REPOSITORY_ID BACKUP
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

# The token-file binds, one per listed repository, as a Compose file of their own.
token_layer() {
    local slug
    printf 'services:\n  agent:\n    volumes:\n'
    for slug in "${token_order[@]}"; do
        printf '      - type: bind\n        source: %s\n        target: %s\n        read_only: true\n' \
            "${token_paths[$slug]}" "$HOME_TARGET/.config/$slug/token"
        printf '        bind:\n          create_host_path: false\n'
    done
}

# Compose on the service with the token-file binds, if any, layered over it.
compose_with_tokens() {
    if ((${#token_order[@]} == 0)); then
        compose "$@"
        return
    fi
    token_layer | docker compose --env-file "$SETTINGS" -f "$COMPOSE_FILE" -f - "$@"
}

check_settings_file() {
    if [[ ! -f "$SETTINGS" || ! -r "$SETTINGS" ]]; then
        die "$SETTINGS is not a readable settings file." \
            "Copy docker/deployment.env.example there, or name another with DEPLOYMENT_ENV."
    fi
}

# The settings as Compose reads them, the shell's over the file's, asked of a
# file with no service, so that a required setting left out stops nothing
# here: NAME=value, and each further line of a value that spans lines, such as
# a REPOS with an entry a line, as it is. Refused where those lines read two
# ways: where a further line of a value reads NAME=, NAME being given twice or
# being no setting Compose holds, which a value quoted over lines can write.
settings_environment() {
    local environment line name held probe=$'services: {}\nx-held:'
    local -A seen=()
    environment=$(docker compose --env-file "$SETTINGS" -f - config --environment <<< 'services: {}') || return
    while IFS= read -r line; do
        if [[ "$line" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]]; then
            name=${line%%=*}
            if [[ -n "${seen[$name]:-}" ]]; then
                ambiguous "$name"
            fi
            seen[$name]=1
            probe+=$'\n'"  \"$name\": \"\${$name+1}\""
        fi
    done <<< "$environment"
    # Which of those names Compose holds, each "1" or "", one a line.
    held=$(docker compose --env-file "$SETTINGS" -f - config --format json <<< "$probe") || return
    while IFS= read -r line; do
        if [[ "$line" =~ ^\ *\"([A-Za-z_][A-Za-z0-9_]*)\":\ \"\",?$ ]]; then
            ambiguous "${BASH_REMATCH[1]}"
        fi
    done <<< "$held"
    printf '%s\n' "$environment"
}

# Stops on a settings file a further line of whose value reads as the setting
# $1, which no reader of the settings Compose lists can tell from one.
ambiguous() {
    die "$SETTINGS gives a value spanning lines, a further line of which reads as a setting, $1=, so the settings" \
        "cannot be read apart; write the value so that no further line of it starts with NAME=, such as on one line."
}

read_settings() {
    local environment line name=''
    environment=$(settings_environment) || die "Compose cannot read the settings in $SETTINGS."
    while IFS= read -r line; do
        if [[ ! "$line" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]]; then
            if [[ -n "$name" ]]; then
                settings[$name]+=$'\n'$line
            fi
            continue
        fi
        name=${line%%=*}
        case "$name" in
            PROJECT_DIR | LOG_DIR | AGENT_HOME_VOLUME | AGENT_IMAGE | REPOS | WORKTREES_DIR | ANALYTICS_LOG_PATH \
                | EVENT_LOG_PATH | TRAJECTORY_LOG_PATH | VERIFY_TIMEOUT | GITHUB_TOKEN_FILES)
                settings[$name]=${line#*=}
                ;;
            *)
                name=''
                ;;
        esac
    done <<< "$environment"
    settings[AGENT_IMAGE]=${settings[AGENT_IMAGE]:-$DEFAULT_IMAGE}
}

# $1 without the whitespace that starts and ends it.
trim() {
    local value=$1
    value=${value#"${value%%[![:space:]]*}"}
    printf '%s' "${value%"${value##*[![:space:]]}"}"
}

# Whether the path $1 is the path $2 or lies below it.
inside() {
    [[ "$1" == "$2" || "$1" == "${2%/}/"* ]]
}

# Whether $1 is an absolute path written without ., .., //, or a trailing /.
normalized() {
    [[ "$1" == /* && "$(realpath -m -s -- "$1")" == "$1" ]]
}

# The note a refusal of a path every polled repository needs ends with.
needed_by() {
    if ((${#repositories[@]})); then
        printf ' Every repository polled here needs it: %s.' "${repositories[*]}"
    fi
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
        problems+=("$name $value is not an existing directory; Compose does not create it.$(needed_by)")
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

# The repositories REPOS lists, into `repositories`, each with its clone in
# `clones`. What the orchestrator's own parser refuses beyond a missing field
# or an owner/name GitHub would not spell is left to it.
read_repositories() {
    local entry slug fields=() listed=${settings[REPOS]:-}
    while IFS= read -r entry; do
        entry=$(trim "$entry")
        if [[ -z "$entry" || "$entry" == '#'* ]]; then
            continue
        fi
        IFS='|' read -r -a fields <<< "$entry"
        slug=$(trim "${fields[0]-}")
        if ((${#fields[@]} < 3)) || [[ ! "$slug" =~ $REPOSITORY_NAME ]]; then
            problems+=("REPOS entry \"$entry\" is not owner/name|clone|base_branch.")
            continue
        fi
        repositories+=("$slug")
        clones[$slug]=$(trim "${fields[1]}")
    done <<< "${listed//;/$'\n'}"
}

# The token files GITHUB_TOKEN_FILES lists, on every line of a value that
# spans lines, into `token_paths` and `token_order`, refusing an entry that is
# not owner/name=/absolute/path.
read_token_files() {
    local entries=() entry slug value
    read -r -d '' -a entries <<< "${settings[GITHUB_TOKEN_FILES]:-}" || true
    for entry in "${entries[@]}"; do
        slug=${entry%%=*}
        value=${entry#*=}
        if [[ "$entry" != *=* || ! "$slug" =~ $REPOSITORY_NAME ]]; then
            problems+=("GITHUB_TOKEN_FILES entry \"$entry\" is not owner/name=/absolute/path.")
        elif [[ -n "${token_paths[$slug]:-}" ]]; then
            problems+=("GITHUB_TOKEN_FILES lists $slug twice.")
        elif [[ ! "$value" =~ $PLAIN_PATH ]] || ! normalized "$value"; then
            problems+=("$slug's token file \"$value\" is not an absolute, normalized path in letters, digits, ._@+,-/")
        else
            token_paths[$slug]=$value
            token_order+=("$slug")
        fi
    done
}

# Refuses the directory $2, which $1 names, unless it is an existing directory
# below PROJECT_DIR, at that path and through no link out of it, so that the
# container reaches it at the same path as the host; a missing one's refusal
# ends with $3.
check_below_project() {
    local name=$1 value=$2 note=${3-} project=${settings[PROJECT_DIR]}
    if ! normalized "$value"; then
        problems+=("$name is \"$value\", not an absolute, normalized path.")
    elif [[ "$value" == "$project" ]] || ! inside "$value" "$project"; then
        problems+=("$name $value is not below PROJECT_DIR $project, so the container does not reach it there.")
    elif [[ ! -d "$value" ]]; then
        problems+=("$name $value is not an existing directory.$note")
    elif ! inside "$(realpath -e -- "$value")" "${resolved[PROJECT_DIR]}"; then
        problems+=("$name $value resolves to $(realpath -e -- "$value"), outside PROJECT_DIR $project.")
    else
        return 0
    fi
    return 1
}

# Prints where the sink $1 lands, its links followed as the daemon's open
# follows them: every directory on the way, `..` steps included, has to exist,
# and the file itself may be missing but may be no directory, nor named by a
# link that only a directory satisfies; fails, saying why, where it would be.
sink_landing() {
    local path=$1 target hops=0
    while [[ -L "$path" ]] && ((hops++ < 40)); do
        target=$(readlink -- "$path")
        if [[ "$target" =~ $NAMES_DIRECTORY ]]; then
            printf '%s links to %s, which names a directory' "$path" "$target"
            return 1
        fi
        if [[ "$target" != /* ]]; then
            target=$(dirname -- "$path")/$target
        fi
        path=$target
    done
    path=$(realpath -- "$path") || return
    if [[ -d "$path" ]]; then
        printf '%s is a directory' "$path"
        return 1
    fi
    printf '%s' "$path"
}

# Refuses the sink $1, set to $2, unless it is off or an absolute, normalized
# path below LOG_DIR whose directory exists, and lands there once every link
# on the way, a link at the file itself included, is followed as the
# filesystem follows it, as sink_landing does. Off is empty, off, disabled,
# or none for every sink, though EVENT_LOG_PATH reads only empty as off, so
# the container's start checks refuse the others there.
check_sink() {
    local name=$1 value logs=${settings[LOG_DIR]} landing
    value=$(trim "$2")
    if [[ -z "$value" || "${value,,}" =~ $SINK_OFF ]]; then
        return
    fi
    if ! normalized "$value"; then
        problems+=("$name is \"$value\", not an absolute, normalized path.")
    elif [[ "$value" == "$logs" ]] || ! inside "$value" "$logs"; then
        problems+=("$name $value is not below LOG_DIR $logs, the one log directory the container mounts.")
    elif [[ ! -d "$(dirname -- "$value")" ]]; then
        problems+=("$name $value is in a directory that does not exist.$(needed_by)")
    elif ! landing=$(sink_landing "$value" 2>&1); then
        problems+=("$name $value does not land on a file in an existing directory: ${landing#realpath: }.$(needed_by)")
    elif [[ "$landing" == "${resolved[LOG_DIR]}" ]] || ! inside "$landing" "${resolved[LOG_DIR]}"; then
        problems+=("$name $value resolves to $landing, outside LOG_DIR $logs.")
    fi
}

# Refuses clones and a worktree root the container would not find where the
# host keeps them, sinks it would write outside the logs leaf, and a
# verification timeout the orchestrator would not read.
check_polling() {
    local slug clone root=${settings[WORKTREES_DIR]:-} timeout=${settings[VERIFY_TIMEOUT]:-600}
    if [[ -n "${resolved[PROJECT_DIR]:-}" ]]; then
        for slug in "${repositories[@]}"; do
            check_below_project "the clone of $slug in REPOS," "${clones[$slug]}" || true
        done
        if check_below_project WORKTREES_DIR "$root" "$(needed_by)"; then
            for slug in "${repositories[@]}"; do
                clone=${clones[$slug]}
                # As the settings spell both; an overlap through a link is the operator's to rule out.
                if inside "$root" "$clone" || inside "$clone" "$root"; then
                    problems+=("WORKTREES_DIR $root overlaps the clone of $slug, $clone.")
                fi
            done
        fi
    fi
    if [[ -n "${resolved[LOG_DIR]:-}" ]]; then
        check_sink ANALYTICS_LOG_PATH "${settings[ANALYTICS_LOG_PATH]-${settings[LOG_DIR]}/analytics.jsonl}"
        check_sink EVENT_LOG_PATH "${settings[EVENT_LOG_PATH]:-}"
        check_sink TRAJECTORY_LOG_PATH "${settings[TRAJECTORY_LOG_PATH]:-}"
    fi
    if [[ ! "$timeout" =~ $POSITIVE ]]; then
        problems+=("VERIFY_TIMEOUT is \"$timeout\", not a positive number of seconds.")
    fi
}

# Refuses the token file $2 of the repository $1 unless REPOS lists the
# repository and the file exists outside every directory the container mounts
# and is not the settings file.
check_token_file() {
    local slug=$1 value=$2 path name
    if [[ -z "${clones[$slug]+listed}" ]]; then
        problems+=("GITHUB_TOKEN_FILES lists a token file for $slug, which REPOS does not list.")
    fi
    if [[ ! -f "$value" ]]; then
        problems+=("$slug's token file $value is not an existing file.")
        return
    fi
    path=$(realpath -e -- "$value")
    if [[ "$path" == "$(realpath -e -- "$SETTINGS")" ]]; then
        problems+=("$slug's token file $value is the settings file $SETTINGS, which up would hand the container.")
    fi
    for name in PROJECT_DIR LOG_DIR "the home volume" "the home volume's storage"; do
        if [[ -n "${resolved[$name]:-}" ]] && inside "$path" "${resolved[$name]}"; then
            problems+=("$slug's token file $value is in $name ${resolved[$name]}, which the container mounts.")
        fi
    done
}

# Each credential the settings environment $1 lists, into `credentials`: each
# GitHub token name set, empty or not, and the database URL and password, a
# value spanning lines read whole.
read_credentials() {
    local line name=''
    credentials=()
    while IFS= read -r line; do
        if [[ "$line" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]]; then
            name=${line%%=*}
            if credential "$name"; then
                credentials[$name]=${line#*=}
            else
                name=''
            fi
        elif [[ -n "$name" ]]; then
            credentials[$name]+=$'\n'$line
        fi
    done <<< "$1"
}

# Whether $1 names a credential: a GitHub token, or the database URL or password.
credential() {
    [[ " ${TOKEN_NAMES[*]} ${DATABASE_NAMES[*]} " == *" $1 "* ]]
}

# Whether the credential $1, as `credentials` holds it, carries a secret: a
# GitHub token or database password that is not empty, or a database URL that
# does not read as off.
secret() {
    local value
    value=$(trim "${credentials[$1]:-}")
    [[ -n "$value" ]] && { [[ "$1" != "$DATABASE_URL" ]] || [[ ! "${value,,}" =~ $SINK_OFF ]]; }
}

# Stops a command where the settings file gives a credential, in any spelling
# Compose's parser takes, whatever its value, the database URL's `off`
# included, since a line may read one before another line changes it: each
# GitHub token name it sets, and the database URL and password. Asked with
# none exported to stand in front of them, and Compose's own diagnostics
# silenced, since they could quote what such a line gives; names them, never
# their values.
refuse_file_credentials() {
    local environment name refusals=() assigns="$SETTINGS assigns" unread
    unread="Compose cannot read the settings in $SETTINGS with no credential exported, so a setting reads one the"
    unread+=" file gives or requires one; the file may give none, and a value reading one belongs in single quotes."
    environment=$(
        unset "${TOKEN_NAMES[@]}" "${DATABASE_NAMES[@]}"
        settings_environment 2> /dev/null
    ) || die "$unread"
    read_credentials "$environment"
    for name in "${TOKEN_NAMES[@]}" "${DATABASE_NAMES[@]}"; do
        if [[ -z "${credentials[$name]+set}" ]]; then
            continue
        fi
        case "$name" in
            GITHUB_TOKEN)
                refusals+=("$assigns GITHUB_TOKEN; export it in the shell that runs up instead, or list token files.")
                ;;
            "$DATABASE_URL")
                refusals+=("$assigns $name, the analytics database's address, which no deployment setting gives.")
                ;;
            POSTGRES_PASSWORD | PGPASSWORD)
                refusals+=("$assigns $name, the analytics database's password, which no deployment setting gives.")
                ;;
            *)
                refusals+=("$assigns $name, a GitHub token no settings file may hold; remove it.")
                ;;
        esac
    done
    if ((${#refusals[@]})); then
        die "$SETTINGS gives a credential, which C-11 keeps out of every settings file:" "${refusals[@]}"
    fi
}

# The names of the settings whose value, as Compose interpolates it, holds a
# credential the shell exports: `$NAME` outside single quotes takes it, and
# the setting would carry it to the container, past the filters that keep it
# from the agents and the verification commands. The settings file giving
# none, asked with a stand-in exported in place of each that carries a
# secret, every other one left set, empty, or unset as it is, so that each
# `${NAME:-...}` or `${NAME:+...}` takes the branch it takes for the service;
# Compose never reads a credential's value here.
credential_references() {
    local environment line name=''
    local -A named=()
    credentials=()
    for name in "${TOKEN_NAMES[@]}" "${DATABASE_NAMES[@]}"; do
        if [[ -v "$name" ]]; then
            credentials[$name]=${!name}
        fi
    done
    environment=$(
        for name in "${!credentials[@]}"; do
            if secret "$name"; then
                export "$name=$STANDIN"
            fi
        done
        settings_environment
    ) || die "Compose cannot read the settings in $SETTINGS."
    while IFS= read -r line; do
        if [[ "$line" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]]; then
            name=${line%%=*}
        fi
        if [[ "$line" == *"$STANDIN"* ]] && ! credential "$name" && [[ -z "${named[$name]:-}" ]]; then
            named[$name]=1
            printf '%s\n' "$name"
        fi
    done <<< "$environment"
}

# Stops a command where the settings fill a credential into a setting,
# naming each such setting alone.
refuse_credential_references() {
    local referenced name head refusals=() takes="takes a GitHub token or the analytics database's URL or password"
    referenced=$(credential_references) || exit 1
    for name in $referenced; do
        refusals+=("$name $takes from the shell or an earlier line.")
    done
    if ((${#refusals[@]})); then
        head="$SETTINGS fills a credential into a setting, which would carry it to the container past the filters"
        head+=" that keep it from the agents and verification commands; put each such value in single quotes, or"
        die "$head write \$\$ for each \$ it keeps:" "${refusals[@]}"
    fi
}

# Refuses each directory every polled repository needs that the settings
# leave unset or empty, naming the repositories, before Compose refuses to
# render the service without it and names none.
check_required() {
    local name missing=()
    for name in PROJECT_DIR LOG_DIR WORKTREES_DIR; do
        if [[ -z "$(trim "${settings[$name]:-}")" ]]; then
            missing+=("$name is not set.$(needed_by)")
        fi
    done
    if ((${#missing[@]})); then
        die "$SETTINGS does not pass the check:" "${problems[@]}" "${missing[@]}"
    fi
}

# Stops a command, before Compose reads the settings with the value of any
# credential the shell exports in them, so that neither what it prints nor
# what it renders can quote one, where the settings file gives a credential
# or fills a setting in from one. Compose is first asked with a stand-in
# exported for every credential, so that a problem it finds in the file is
# shown with none the shell exports in it; a line it cannot parse may be
# quoted, whatever the line holds, a credential the file gives included.
refuse_credentials() {
    local name
    (
        for name in "${TOKEN_NAMES[@]}" "${DATABASE_NAMES[@]}"; do
            export "$name=$STANDIN"
        done
        settings_environment > /dev/null
    ) || die "Compose cannot read the settings in $SETTINGS."
    refuse_file_credentials
    refuse_credential_references
}

# Stops a command where this shell exports a GITHUB_TOKEN, which the service
# passes by name, while the settings list token files.
refuse_both_modes() {
    if [[ -n "$(trim "${settings[GITHUB_TOKEN_FILES]:-}")" && -v GITHUB_TOKEN ]]; then
        die "$BOTH_MODES"
    fi
}

# Refuses repositories left without credentials or given them both ways: the
# token files the settings list, one per repository, or a GITHUB_TOKEN this
# shell exports for all.
check_credentials() {
    local slug unset='GITHUB_TOKEN_FILES lists no token file, and this shell exports no GITHUB_TOKEN.'
    read_token_files
    if [[ -z "$(trim "${settings[GITHUB_TOKEN_FILES]:-}")" ]]; then
        if [[ -z "$(trim "${GITHUB_TOKEN:-}")" ]]; then
            for slug in "${repositories[@]}"; do
                problems+=("$slug has no GitHub token: $unset")
            done
        fi
        return
    fi
    if [[ -v GITHUB_TOKEN ]]; then
        problems+=("$BOTH_MODES")
    fi
    for slug in "${repositories[@]}"; do
        if [[ -z "${token_paths[$slug]:-}" ]]; then
            problems+=("$slug has no GitHub token: GITHUB_TOKEN_FILES lists no token file for it.")
        fi
    done
    for slug in "${token_order[@]}"; do
        check_token_file "$slug" "${token_paths[$slug]}"
    done
}

# Refuses an image this host does not have; otherwise prints its ID and the
# source revision it was built from.
check_image() {
    local image=${settings[AGENT_IMAGE]} described
    if ! described=$(docker image inspect --format \
        '{{.Id}} {{index .Config.Labels "org.opencontainers.image.revision"}}' -- "$image" 2> /dev/null); then
        problems+=("AGENT_IMAGE $image is not on this host; build it, or name the image to run.")
        return
    fi
    image_report="deployment: AGENT_IMAGE $image: image ${described%% *}, source revision ${described#* }"
}

check() {
    check_settings_file
    refuse_credentials
    read_settings
    read_repositories
    check_required
    compose config --quiet || die "Compose cannot render the service from $SETTINGS."
    local root volume mountpoint='' device='' driver='' name path storage='' image_report=''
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
        # A token file kept there reaches the container through the writable home mount, its read-only bind aside.
        resolved["the home volume"]=$(realpath -m -- "$mountpoint")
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
    check_polling
    check_credentials
    check_image
    if ((${#problems[@]})); then
        die "$SETTINGS does not pass the check:" "${problems[@]}"
    fi
    capacity PROJECT_DIR "${settings[PROJECT_DIR]}"
    capacity LOG_DIR "${settings[LOG_DIR]}"
    volume_capacity "$volume" "$driver" "$device" "$root"
    printf '%s\n' "$image_report"
    printf 'deployment: %s passes the check.\n' "$SETTINGS"
}

render() {
    check_settings_file
    refuse_credentials
    read_settings
    read_token_files
    if ((${#problems[@]})); then
        die "$SETTINGS lists token files the service cannot bind:" "${problems[@]}"
    fi
    refuse_both_modes
    compose_with_tokens config "$@"
}

# Makes, in the home volume, the directory each token file is bound in, as
# the image's account: Docker makes a missing mount point's directories as
# root, which would leave the account unable to write ~/.config.
make_token_directories() {
    local directories=() slug volume=${settings[AGENT_HOME_VOLUME]} image=${settings[AGENT_IMAGE]}
    for slug in "${token_order[@]}"; do
        directories+=("$HOME_TARGET/.config/$slug")
    done
    if ! docker run --rm --pull never --network none --read-only --user agent --entrypoint sh \
        --mount "type=volume,source=$volume,target=$HOME_TARGET" \
        "$image" -c "$TOKEN_DIRECTORIES" token-directories "${directories[@]}"; then
        die "the account of $image cannot make the directories its token files are bound in, in the volume $volume." \
            "A directory Docker made as root for an earlier bind can be given to the account, deliberately, with:" \
            "docker run --rm --user 0:0 --entrypoint chown --mount type=volume,source=$volume,target=$HOME_TARGET" \
            "  $image -R agent: $HOME_TARGET/.config"
    fi
}

up() {
    check
    if ((${#token_order[@]})); then
        make_token_directories
    fi
    compose_with_tokens up --detach "$@"
}

probe() {
    local plan=$1
    if [[ ! -f "$plan" || ! -r "$plan" ]]; then
        die "the plan $plan is not a readable file."
    fi
    check_settings_file
    # The probe polls nothing, so a placeholder stands in for REPOS, which the
    # service requires and a deployment that handed its last repository back
    # leaves empty; the settings are checked with it, as the probe runs them.
    export REPOS=probe-polls-nothing
    refuse_credentials
    read_settings
    refuse_both_modes
    local script
    script=$(< "$PROBES")
    exec docker compose --env-file "$SETTINGS" -f "$COMPOSE_FILE" run --rm --no-deps -T \
        --entrypoint python3 agent -I -c "$script" < "$plan"
}

# Refuses $2, which $1 names, unless it is an absolute, normalized, existing
# directory.
existing_directory() {
    if ! normalized "$2" || [[ ! -d "$2" ]]; then
        die "$1 \"$2\" is not an absolute, normalized path of an existing directory."
    fi
}

# Refuses the worktree root $1 unless its namespace is absent or a directory,
# not a link, this account can list and change.
check_namespace() {
    local namespace=$1/$CLAIMS
    if [[ -L "$namespace" ]]; then
        die "$namespace is a link; give the worktree root its own namespace by hand first."
    fi
    if [[ -e "$namespace" ]] && [[ ! -d "$namespace" || ! -r "$namespace" || ! -w "$namespace" \
        || ! -x "$namespace" ]]; then
        die "$namespace is not a directory $(id -un) can list and change; nothing moved."
    fi
}

# Takes the artifact lock of the worktree root $1 exclusively, for as long as
# this script runs, creating the lock file where the root has none: a poller
# holds it shared while it runs over the root, where it can open and lock it,
# and one starting meanwhile waits for it. One that cannot polls without it,
# so the lock refuses only the processes holding it; the operator stops the
# pollers. A link or anything but a regular file at the lock's name is
# refused before it is opened, since opening follows a link and creates
# whatever file it names, another repository's record included.
lock_root() {
    local descriptor lock=$1/$ARTIFACT_LOCK
    if [[ -L "$lock" ]] || [[ -e "$lock" && ! -f "$lock" ]]; then
        die "$lock is a link or not a regular file; stop every poller using $1, and settle it by hand, first."
    fi
    if ! exec {descriptor}>> "$lock"; then
        die "$lock cannot be opened: stop every poller using $1, and make the root writable, first."
    fi
    if ! flock --exclusive --nonblock "$descriptor"; then
        die "$lock is held, or cannot be locked: stop every poller using $1 first."
    fi
}

# Refuses each of the records of the repository $1 given that is named as
# no record a poller writes, such as a claim kept aside under another
# suffix, which would otherwise count as a current record, or that is not a
# regular file of its own, such as a link or a directory standing at a
# record's name.
refuse_irregular() {
    local id=$1 named record
    named="^repo-$id-issue-[1-9][0-9]*[.](lock|quota-retirement)\$"
    shift
    for record; do
        if [[ ! "${record##*/}" =~ $named ]]; then
            die "$record is named as no record of repository $id a poller writes; move it aside by hand first."
        fi
        if [[ -L "$record" || ! -f "$record" ]]; then
            die "$record is not a regular file; move it aside by hand before the transfer."
        fi
    done
}

# Takes each of the records given exclusively, for as long as this script
# runs: a poller holds its issue's writer claim locked while it writes the
# issue, whether or not it holds the root's artifact lock, so a record held
# is a live writer's, which moving would take from under it.
lock_records() {
    local record descriptor
    for record; do
        if ! exec {descriptor}< "$record" || ! flock --exclusive --nonblock "$descriptor"; then
            die "$record is held, or cannot be locked: stop every poller using its worktree root first."
        fi
    done
}

# Refuses a transfer of the repository $1 from the root $2 to the root $3
# while either holds the journal of one that did not finish: an unfinished
# transfer leaves one in each root it named. A link or anything but a
# regular file at the journal's name is refused unread, since reading a FIFO
# would wait for a writer while this script holds both roots' locks.
refuse_unfinished() {
    local id=$1 root journal lines=()
    for root in "$3" "$2"; do
        journal=$root/$CLAIMS/$JOURNAL$id
        if [[ -L "$journal" ]] || [[ -e "$journal" && ! -f "$journal" ]]; then
            die "$journal is a link or not a regular file; stop every poller using $root, and settle it by hand, first."
        fi
        if [[ -e "$journal" ]]; then
            mapfile -t lines < "$journal" || true
            die "a transfer of repository $id did not finish, and $journal records it:" "${lines[@]}" \
                "Each sync below is sync --file-system on a root's namespace, which flushes the records'" \
                "contents with it. Either restore both roots' records of the repository from the backup's" \
                "copies, from's from its from/ and to's from its to/, sync both roots, and only once that" \
                "succeeds remove the journal from both roots, sync both roots again, and run the transfer again;" \
                "or finish the move by hand: check that to holds exactly the backup's from/ copies of them, sync" \
                "to, and only once that succeeds remove from's, sync from, then remove the journal from both" \
                "roots and sync both, and do not run the transfer again: from now holds none."
        fi
    done
}

# The latest modification time among the records given, in whole seconds.
newest() {
    stat -c %Y -- "$@" | sort -n | tail -n 1
}

# Sets the variable named $1 to the path $2 resolves to, exactly: a command
# substitution alone drops the newlines a directory's name can end in.
canonical() {
    local found
    found=$(realpath -e -- "$2" && printf x) || return 1
    printf -v "$1" '%s' "${found%$'\n'x}"
}

transfer_records() {
    local from=$1 to=$2 id=$3 backup=$4 root record name kept stamp journal left temporary newest_source
    local newest_target retirements=0 removed=0 unsettled=() resolved_from resolved_to resolved_backup
    local -A moved=()
    [[ "$id" =~ $POSITIVE ]] || die "REPOSITORY_ID \"$id\" is not a numeric GitHub repository id."
    existing_directory FROM "$from"
    existing_directory TO "$to"
    existing_directory BACKUP "$backup"
    if ! canonical resolved_from "$from" || ! canonical resolved_to "$to" \
        || ! canonical resolved_backup "$backup"; then
        die "FROM, TO, or BACKUP could not be resolved to the directory it names; nothing moved."
    fi
    if inside "$resolved_from" "$resolved_to" || inside "$resolved_to" "$resolved_from"; then
        die "FROM $from and TO $to overlap."
    fi
    if inside "$resolved_backup" "$resolved_from"; then
        die "BACKUP $backup is inside the worktree root $from."
    fi
    if inside "$resolved_backup" "$resolved_to"; then
        die "BACKUP $backup is inside the worktree root $to."
    fi
    for root in "$from" "$to"; do
        check_namespace "$root"
    done
    command -v flock > /dev/null || die "flock, from util-linux, is not on PATH."
    lock_root "$from"
    lock_root "$to"
    refuse_unfinished "$id" "$from" "$to"
    shopt -s nullglob
    local source=("$from/$CLAIMS/repo-$id-"*) target=("$to/$CLAIMS/repo-$id-"*)
    shopt -u nullglob
    refuse_irregular "$id" "${source[@]}" "${target[@]}"
    lock_records "${source[@]}" "${target[@]}"
    if ((${#source[@]} == 0)); then
        if ((${#target[@]})); then
            die "$from holds no record of repository $id and $to holds ${#target[@]}:" \
                "nothing here says those are stale; check FROM and TO, and settle them by hand."
        fi
        printf 'deployment: neither %s nor %s holds a record of repository %s; nothing moved.\n' "$from" "$to" "$id"
        return
    fi
    if ((${#target[@]})); then
        if ! newest_target=$(newest "${target[@]}") || ! newest_source=$(newest "${source[@]}") \
            || [[ ! "$newest_target" =~ ^-?[0-9]+$ || ! "$newest_source" =~ ^-?[0-9]+$ ]]; then
            die "when the records of repository $id were last modified could not be read; nothing moved."
        fi
        if ((newest_target > newest_source)); then
            die "$to holds a record of repository $id newer, by whole seconds, than every one in $from:" \
                "the transfer replaces only older ones; check FROM and TO, and settle them by hand."
        fi
    fi
    stamp=$(date -u +%Y%m%dT%H%M%SZ)
    kept=$(mktemp -d -- "$backup/host-records-repo-$id-$stamp.XXXXXX")
    mkdir -- "$kept/from" "$kept/to"
    printf 'from=%s\nto=%s\n' "$from" "$to" > "$kept/roots"
    cp -p -- "${source[@]}" "$kept/from/"
    if ((${#target[@]})); then
        cp -p -- "${target[@]}" "$kept/to/"
    fi
    if ! sync --file-system -- "$kept"; then
        die "syncing the filesystem holding $kept failed; nothing was copied or removed yet."
    fi
    if [[ ! -d "$to/$CLAIMS" ]]; then
        mkdir -m 0700 -- "$to/$CLAIMS"
    fi
    # One journal in each root, so that a transfer to or from either refuses
    # until this one is settled, FROM's partly emptied namespace included.
    journal=$to/$CLAIMS/$JOURNAL$id
    left=$from/$CLAIMS/$JOURNAL$id
    printf 'from=%s\nto=%s\nbackup=%s\n' "$from" "$to" "$kept" > "$journal"
    printf 'from=%s\nto=%s\nbackup=%s\n' "$from" "$to" "$kept" > "$left"
    # TO itself too, holding the namespace's entry where this transfer made it,
    # so nothing is removed from FROM before the namespace is durable.
    if ! sync -- "$journal" "$left" "$to/$CLAIMS" "$from/$CLAIMS" "$to"; then
        die "syncing the journals, $to, and its namespace failed; nothing was copied or removed yet." \
            "Remove $journal and $left once both roots can be synced, and run the transfer again."
    fi
    for record in "${source[@]}"; do
        name=${record##*/}
        # A name of its own, made here, so the copy lands in no file or link
        # already standing in the namespace.
        temporary=$(mktemp -- "$to/$CLAIMS/.$name.transfer.XXXXXX")
        cp -p -- "$record" "$temporary"
        sync -- "$temporary"
        mv -f -T -- "$temporary" "$to/$CLAIMS/$name"
        moved[$name]=1
        if [[ "$name" == *.quota-retirement ]]; then
            retirements=$((retirements + 1))
        fi
    done
    for record in "${target[@]}"; do
        if [[ -z "${moved[${record##*/}]:-}" ]]; then
            if [[ "$record" == *.quota-retirement && "$(trim "$(< "$record")")" != '{}' ]]; then
                unsettled+=("${record##*/}")
            fi
            rm -f -- "$record"
            removed=$((removed + 1))
        fi
    done
    sync -- "$to/$CLAIMS"
    rm -f -- "${source[@]}"
    sync -- "$from/$CLAIMS"
    rm -f -- "$left"
    rm -f -- "$journal"
    sync -- "$from/$CLAIMS" "$to/$CLAIMS"
    printf 'deployment: moved %d record(s) of repository %s, %d quota retirement(s) among them, from %s to %s.\n' \
        "${#source[@]}" "$id" "$retirements" "$from" "$to"
    printf 'deployment: removed %d older record(s) of it from %s; copies of what both roots held are in %s.\n' \
        "$removed" "$to" "$kept"
    if ((${#unsettled[@]})); then
        printf 'deployment: among them, unsettled quota retirement(s) %s did not read {}: what each owed is in %s.\n' \
            "${unsettled[*]}" "$kept/to"
    fi
}

case "${1-}" in
    check)
        (($# == 1)) || usage
        check
        ;;
    render)
        shift
        render "$@"
        ;;
    up)
        shift
        up "$@"
        ;;
    probe)
        (($# == 2)) || usage
        probe "$2"
        ;;
    transfer-records)
        (($# == 5)) || usage
        transfer_records "$2" "$3" "$4" "$5"
        ;;
    *)
        usage
        ;;
esac
