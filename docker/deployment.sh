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
#
# Compose takes a setting exported in the shell over the file's, and so does
# every check here. Nothing here changes a file, a volume, or a container but
# the one-off probe's and, for transfer-records, the records it moves, their
# backup, its journals, and the roots' lock files. The runbook is in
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
# A positive number, such as a numeric GitHub id.
readonly POSITIVE='^[1-9][0-9]*$'
# The host records' namespace in a worktree root, and the lock a poller holds
# shared, where it can open and lock it, and a maintenance pass exclusive,
# while it runs over the root.
readonly CLAIMS=.issue-writer-claims
readonly ARTIFACT_LOCK=.artifact-maintenance.lock
# The file a transfer leaves in both roots' namespaces, beside the records,
# until both hold what it moved; named with the repository id.
readonly JOURNAL=.transfer-repo-
# The settings the check reads, as Compose interpolates them; the directories
# among them that exist, resolved; and what the check refuses.
declare -A settings=() resolved=()
problems=()

usage() {
    cat >&2 <<'EOF'
usage: deployment.sh check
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
