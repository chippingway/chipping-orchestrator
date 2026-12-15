#!/usr/bin/env bash
# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
#
# Operator steps for moving the analytics database and the orchestrator's logs
# out of a checkout, in the order docs/configuration/external-storage.md runs
# them. Only the operator runs this against live services.
#
# Every database step runs PostgreSQL's own clients inside a container through
# `docker exec`, so nothing here reads a raw data directory: the source cluster
# is only queried and dumped, never written, and start-cluster only serves an
# old directory again for a rollback's replay. Nothing prints a password, a
# container's environment, or a log's contents. Backups, evidence, and new data
# directories are refused inside this checkout.
set -euo pipefail
umask 077

readonly DATA_TARGET=/var/lib/postgresql/data
readonly INIT_TARGET=/docker-entrypoint-initdb.d
readonly READY_SECONDS=120
# True only in a database holding the relations the schema scripts create.
readonly ANALYTICS_SCHEMA="SELECT to_regclass('public.analytics_events') IS NOT NULL
    AND to_regclass('public.analytics_agent_runs') IS NOT NULL
    AND to_regclass('public.analytics_daily_rollup') IS NOT NULL;"
# The schemas and extensions every database of a new cluster holds. A
# schema-only dump shows one that was added or changed, but nothing for one
# that was dropped.
readonly NEW_CLUSTER_SCHEMAS='information_schema pg_catalog pg_toast public'
readonly NEW_CLUSTER_EXTENSIONS='plpgsql'
# A session that renders every value the same way on both clusters, so row
# text and its digests compare.
readonly SESSION_OPTIONS='-c TimeZone=UTC -c DateStyle=ISO,YMD -c IntervalStyle=postgres -c extra_float_digits=3'

repo_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
readonly repo_root

usage() {
    cat >&2 <<'EOF'
usage: storage-migration.sh COMMAND ARGUMENTS

  inventory CONTAINER
  backup CONTAINER BACKUP_DIR
  restore IMAGE DATA_DIR BACKUP_DIR CONTAINER PORT
  start-cluster IMAGE DATA_DIR BACKUP_DIR CONTAINER PORT
  compare SOURCE_CONTAINER DESTINATION_CONTAINER EVIDENCE_DIR
  check-service CONTAINER DATA_DIR
  copy-logs SOURCE_DIR DESTINATION_DIR MANIFEST
EOF
    exit 2
}

die() {
    printf 'storage-migration: %s\n' "$*" >&2
    exit 1
}

# The absolute, normalized form of a path argument.
absolute() {
    case "$2" in
        /*) realpath -m -- "$2" ;;
        *) die "$1 must be an absolute path: $2" ;;
    esac
}

# An absolute path that lies outside this checkout.
outside_checkout() {
    local resolved
    resolved=$(absolute "$1" "$2")
    case "$resolved/" in
        "$repo_root/"*) die "$1 lies inside the checkout $repo_root: $2" ;;
    esac
    printf '%s\n' "$resolved"
}

# Whether $2 is $1 or lies beneath it.
within() {
    case "$2/" in
        "$1/"*) return 0 ;;
    esac
    return 1
}

# A directory that exists and lists empty; one that cannot be listed is
# refused, since it may hold anything. Each entry prints with the directory's
# path ahead of it, so no file name, not even a newline, reads as nothing.
empty_directory() {
    local entries
    [ -d "$2" ] || die "$1 does not exist; create it first: $2"
    entries=$(find "$2" -mindepth 1 -maxdepth 1 -print -quit) || die "$1 cannot be listed, so it may not be empty: $2"
    [ -z "$entries" ] || die "$1 is not empty: $2"
}

# psql in a container, as the role its POSTGRES_USER names, over the local
# socket the image trusts; extra arguments go to psql, SQL comes on stdin.
psql_in() {
    local container=$1 database=$2
    shift 2
    docker exec -i -e PGOPTIONS="$SESSION_OPTIONS" "$container" sh -c \
        'database=$1; shift; exec psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$database" "$@"' \
        psql "$database" "$@"
}

# Every database a client can connect to, templates aside.
databases() {
    psql_in "$1" postgres -At <<'SQL'
SELECT datname FROM pg_database WHERE datallowconn AND NOT datistemplate ORDER BY datname;
SQL
}

# Plain dump output carries a random \restrict key per run; drop it so two
# dumps of the same schema compare.
stable_dump() {
    grep -vE '^\\(un)?restrict '
}

inventory() {
    local container=$1 names database
    docker inspect --format '{{printf "container\t%s\n" .Name}}{{printf "image\t%s\n" .Config.Image}}
{{- printf "image_id\t%s\n" .Image}}{{printf "state\t%s\n" .State.Status}}
{{- printf "restart_policy\t%s\n" .HostConfig.RestartPolicy.Name}}
{{- range $key, $value := .Config.Labels}}{{if or (eq $key "com.docker.compose.project")
 (eq $key "com.docker.compose.project.working_dir") (eq $key "com.docker.compose.project.config_files")
 (eq $key "com.docker.compose.service")}}{{printf "label\t%s=%s\n" $key $value}}{{end}}{{end}}
{{- range $name, $network := .NetworkSettings.Networks}}{{printf "network\t%s\n" $name}}{{end}}
{{- range $port, $bindings := .HostConfig.PortBindings}}{{range $bindings}}
{{- printf "port\t%s %s:%s\n" $port .HostIp .HostPort}}{{end}}{{end}}
{{- range .Mounts}}{{printf "mount\t%s %s -> %s rw=%t\n" .Type .Source .Destination .RW}}{{end}}' "$container"
    psql_in "$container" postgres -At -F $'\t' <<'SQL'
SELECT 'server_version', current_setting('server_version');
SELECT 'bootstrap_role', rolname FROM pg_roles WHERE oid = 10;
SELECT 'role', rolname, rolsuper, rolcreaterole, rolcreatedb, rolcanlogin, rolreplication, rolbypassrls
FROM pg_roles WHERE rolname !~ '^pg_' ORDER BY rolname;
SELECT 'database', datname, pg_get_userbyid(datdba), pg_size_pretty(pg_database_size(oid)), datistemplate
FROM pg_database ORDER BY datname;
SELECT 'tablespace', spcname, pg_get_userbyid(spcowner) FROM pg_tablespace ORDER BY spcname;
SQL
    names=$(databases "$container")
    while IFS= read -r database; do
        [ -n "$database" ] || continue
        printf 'in_database\t%s\n' "$database"
        psql_in "$container" "$database" -At -F $'\t' <<'SQL'
SELECT 'extension', extname, extversion FROM pg_extension ORDER BY extname;
SELECT format('SELECT %L, %L, count(*) FROM %I.%I', 'rows', n.nspname || '.' || c.relname, n.nspname, c.relname)
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p', 'm') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname !~ '^pg_toast'
ORDER BY n.nspname, c.relname \gexec
SQL
    done <<<"$names"
}

# The statements a schema-only dump of a database carries past its session
# settings, which is nothing for a database as initialization left it. The
# backup carries neither postgres nor template1, so whatever this prints
# would be lost.
own_statements() {
    local dump
    dump=$(docker exec "$1" sh -c 'exec pg_dump -U "$POSTGRES_USER" --schema-only -d "$1"' pg_dump "$2") \
        || die "could not dump the schema of database $2"
    stable_dump <<<"$dump" | grep -vE '^(--|SET |SELECT pg_catalog\.set_config\(|$)' || true
}

backup() {
    local container=$1 backup_dir names database statements uncarried
    backup_dir=$(outside_checkout BACKUP_DIR "$2")
    if [ -e "$backup_dir" ]; then
        empty_directory BACKUP_DIR "$backup_dir"
    fi
    mkdir -p -- "$backup_dir"

    [ "$(psql_in "$container" postgres -At <<<"SELECT count(*) FROM pg_tablespace
        WHERE spcname NOT IN ('pg_default', 'pg_global');")" = 0 ] \
        || die "the cluster has tablespaces beyond pg_default; extend the procedure for them first"
    # The globals carry neither the owner of nor a grant on the built-in
    # tablespaces, and a new cluster gives both to its bootstrap role.
    uncarried=$(psql_in "$container" postgres -At <<<"SELECT string_agg(spcname, ' ' ORDER BY spcname)
        FROM pg_tablespace WHERE spcowner <> 10;")
    [ -z "$uncarried" ] \
        || die "tablespaces $uncarried belong to a role other than the bootstrap role;" \
            "extend the procedure for them first"
    uncarried=$(psql_in "$container" postgres -At <<<"SELECT string_agg(spcname, ' ' ORDER BY spcname)
        FROM pg_tablespace WHERE spcacl IS NOT NULL AND spcacl <> acldefault('t', spcowner);")
    [ -z "$uncarried" ] \
        || die "tablespaces $uncarried carry grants a new cluster lacks; extend the procedure for them first"
    # Only connectable databases that are not templates are dumped; postgres,
    # template0, and template1 come with every new cluster.
    uncarried=$(psql_in "$container" postgres -At <<<"SELECT string_agg(datname, ' ' ORDER BY datname)
        FROM pg_database WHERE (datistemplate OR NOT datallowconn) AND datname NOT IN ('template0', 'template1');")
    [ -z "$uncarried" ] \
        || die "databases $uncarried are templates or refuse connections; extend the procedure for them first"
    for database in postgres template1; do
        statements=$(own_statements "$container" "$database") || exit 1
        [ -z "$statements" ] || die "database $database holds objects of its own; extend the procedure for them first"
        [ "$(psql_in "$container" "$database" -At <<<"SELECT count(*) FROM pg_largeobject_metadata;")" = 0 ] \
            || die "database $database holds large objects; extend the procedure for them first"
        [ "$(psql_in "$container" "$database" -At <<<"SELECT string_agg(nspname, ' ' ORDER BY nspname)
            FROM pg_namespace WHERE nspname !~ '^pg_(toast_)?temp_';")" = "$NEW_CLUSTER_SCHEMAS" ] \
            || die "database $database lacks schemas a new cluster has; extend the procedure for it first"
        [ "$(psql_in "$container" "$database" -At <<<"SELECT string_agg(extname, ' ' ORDER BY extname)
            FROM pg_extension;")" = "$NEW_CLUSTER_EXTENSIONS" ] \
            || die "database $database lacks extensions a new cluster has; extend the procedure for it first"
    done
    psql_in "$container" postgres -At > "$backup_dir/bootstrap-role" <<<"SELECT rolname FROM pg_roles WHERE oid = 10;"
    psql_in "$container" postgres -At > "$backup_dir/server-version-num" <<<"SHOW server_version_num;"
    names=$(databases "$container")
    grep -vx postgres <<<"$names" | grep -v '^$' > "$backup_dir/databases" || true
    while IFS= read -r database; do
        [[ "$database" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*$ ]] \
            || die "database name $database needs a file name of its own; extend the procedure for it first"
    done < "$backup_dir/databases"

    docker exec "$container" sh -c 'exec pg_dumpall -U "$POSTGRES_USER" --globals-only' > "$backup_dir/globals.sql"
    while IFS= read -r database; do
        docker exec "$container" sh -c 'exec pg_dump -U "$POSTGRES_USER" --format=custom -d "$1"' \
            pg_dump "$database" > "$backup_dir/$database.dump"
        docker exec -i "$container" pg_restore --list < "$backup_dir/$database.dump" > /dev/null
    done < "$backup_dir/databases"
    (cd -- "$backup_dir" && sha256sum -- * > SHA256SUMS)
    printf 'storage-migration: backed up %s database(s) and the globals to %s\n' \
        "$(wc -l < "$backup_dir/databases")" "$backup_dir"
}

wait_ready() {
    local container=$1 waited=0
    until docker exec "$container" sh -c 'pg_isready -q -h 127.0.0.1 -U "$POSTGRES_USER" -d postgres'; do
        [ "$(docker inspect --format '{{.State.Running}}' "$container")" = true ] \
            || die "$container stopped before it accepted connections; see: docker logs $container"
        waited=$((waited + 1))
        [ "$waited" -lt "$READY_SECONDS" ] || die "$container did not accept connections in ${READY_SECONDS}s"
        sleep 1
    done
}

restore() {
    local image=$1 data_dir backup_dir container=$4 port=$5 role role_line major database
    data_dir=$(outside_checkout DATA_DIR "$2")
    backup_dir=$(outside_checkout BACKUP_DIR "$3")
    case "$port" in
        '' | *[!0-9]*) die "PORT must be a port number: $port" ;;
    esac
    empty_directory DATA_DIR "$data_dir"
    (cd -- "$backup_dir" && sha256sum --check --strict --quiet SHA256SUMS) \
        || die "the backup in $backup_dir does not match its SHA256SUMS"
    if docker container inspect "$container" > /dev/null 2>&1; then
        die "a container named $container already exists"
    fi
    role=$(cat -- "$backup_dir/bootstrap-role")

    # The bootstrap role is created at initialization under a throwaway
    # password; the globals then set the source's own password verifier.
    POSTGRES_PASSWORD=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n') docker run --detach --pull never \
        --name "$container" \
        --env POSTGRES_USER="$role" --env POSTGRES_PASSWORD --env POSTGRES_DB=postgres \
        --publish "127.0.0.1:$port:5432" \
        --mount "type=bind,source=$data_dir,target=$DATA_TARGET" \
        --mount "type=bind,source=$backup_dir,target=/backup,readonly" \
        "$image" > /dev/null
    wait_ready "$container"

    major=$(psql_in "$container" postgres -At <<<"SHOW server_version_num;")
    [ $((major / 10000)) -eq $(($(cat -- "$backup_dir/server-version-num") / 10000)) ] \
        || die "$image runs PostgreSQL $((major / 10000)), not the source's major version"

    # pg_dumpall writes CREATE ROLE for every role, the bootstrap role
    # included, which initialization already made. Drop exactly that line
    # and apply the rest, its ALTER ROLE among them, so any other error stops.
    role_line="CREATE ROLE $(psql_in "$container" postgres -At -v role="$role" <<<"SELECT quote_ident(:'role');");"
    [ "$(grep -cFx -- "$role_line" "$backup_dir/globals.sql")" = 1 ] \
        || die "the globals do not create the bootstrap role $role exactly once"
    grep -vFx -- "$role_line" "$backup_dir/globals.sql" | psql_in "$container" postgres --single-transaction
    while IFS= read -r database; do
        docker exec "$container" sh -c \
            'exec pg_restore --exit-on-error --create -U "$POSTGRES_USER" -d postgres "/backup/$1.dump"' \
            pg_restore "$database"
    done < "$backup_dir/databases"
    printf 'storage-migration: restored into %s on 127.0.0.1:%s with its data in %s\n' "$container" "$port" "$data_dir"
}

# Start an existing cluster, such as the one a rollback returns to, in a
# throwaway container on a loopback port, with the bootstrap role the backup
# of it names, and refuse before starting anything when the backup names
# none. The container runs as the image's postgres user from the start, so
# its entrypoint can take ownership of nothing, and a check ahead of that
# entrypoint stops the container, before it changes any mode, on a directory
# without a cluster's version and control files. The wait ends when the
# container does.
start_cluster() {
    local image=$1 data_dir backup_dir container=$4 port=$5 role
    data_dir=$(absolute DATA_DIR "$2")
    backup_dir=$(outside_checkout BACKUP_DIR "$3")
    case "$port" in
        '' | *[!0-9]*) die "PORT must be a port number: $port" ;;
    esac
    [ -d "$data_dir" ] || die "DATA_DIR is not a directory: $data_dir"
    if ! role=$(cat -- "$backup_dir/bootstrap-role") || [ -z "$role" ]; then
        die "BACKUP_DIR names no bootstrap role in $backup_dir/bootstrap-role"
    fi
    if docker container inspect "$container" > /dev/null 2>&1; then
        die "a container named $container already exists"
    fi
    docker run --detach --pull never --name "$container" --user postgres \
        --env POSTGRES_USER="$role" \
        --publish "127.0.0.1:$port:5432" \
        --mount "type=bind,source=$data_dir,target=$DATA_TARGET" \
        --entrypoint /bin/sh "$image" -c '
            if [ ! -s "$PGDATA/PG_VERSION" ] || [ ! -s "$PGDATA/global/pg_control" ]; then
                echo "storage-migration: the data directory holds no whole database cluster" >&2
                exit 78
            fi
            exec docker-entrypoint.sh postgres' > /dev/null
    wait_ready "$container"
    printf 'storage-migration: %s serves %s on 127.0.0.1:%s\n' "$container" "$data_dir" "$port"
}

# Everything the comparison holds the two clusters to: roles and their
# memberships and role-wide settings, password verifiers by digest, databases
# with their owners, locales, and privileges -- each grant with its grantor and
# grant options, in a fixed order, since a restore may list them in another,
# and a list emptied by revoking every grant, which grants nothing, apart from
# the default privileges a new database stores as no list at all --
# client authentication rules, the settings changed from their defaults as a
# session in `postgres` reads them -- neither a setting one database carries
# with ALTER DATABASE ... SET, nor one a role carries in one database with
# ALTER ROLE ... IN DATABASE ... SET, nor one this session sets itself,
# SESSION_OPTIONS among them, is included -- and per
# database the schemas present with their owners and privileges, since a
# schema-only dump does not show a dropped public schema, the schema with
# owners and grants, extensions with their owners, which a dump does not
# carry, sequences, large objects with their owners, privileges, and content
# digests, and every table's and materialized view's row count and content
# digest.
fingerprint() {
    local container=$1 refresh=$2 names database
    docker exec "$container" sh -c 'exec pg_dumpall -U "$POSTGRES_USER" --globals-only --no-role-passwords' \
        | stable_dump
    psql_in "$container" postgres -At -F '|' <<'SQL'
SELECT 'server_major', current_setting('server_version_num')::int / 10000;
SELECT 'password', rolname, md5(coalesce(rolpassword, '')) FROM pg_authid WHERE rolname !~ '^pg_' ORDER BY rolname;
SELECT 'database', datname, pg_get_userbyid(datdba), pg_encoding_to_char(encoding), datlocprovider, datcollate,
       datctype, datistemplate, datallowconn, datconnlimit,
       CASE WHEN datacl IS NOT NULL THEN
         ARRAY(SELECT grant_item::text FROM unnest(datacl) grant_item ORDER BY grant_item::text COLLATE "C")
       END
FROM pg_database ORDER BY datname;
SELECT 'hba', type, database, user_name, address, netmask, auth_method, options, error
FROM pg_hba_file_rules ORDER BY line_number;
SELECT 'setting', name, setting FROM pg_settings
WHERE source NOT IN ('default', 'override', 'client', 'session') ORDER BY name;
SQL
    names=$(databases "$container")
    while IFS= read -r database; do
        [ -n "$database" ] || continue
        printf '== database %s\n' "$database"
        docker exec "$container" sh -c 'exec pg_dump -U "$POSTGRES_USER" --schema-only -d "$1"' pg_dump "$database" \
            | stable_dump
        {
            if [ "$refresh" = refresh ]; then
                printf '%s\n' "SELECT format('REFRESH MATERIALIZED VIEW %I.%I', schemaname, matviewname)
FROM pg_matviews ORDER BY 1 \\gexec"
            fi
            cat <<'SQL'
SELECT 'schema', nspname, pg_get_userbyid(nspowner), nspacl FROM pg_namespace
WHERE nspname !~ '^pg_(toast_)?temp_' ORDER BY nspname;
SELECT 'extension', extname, extversion, pg_get_userbyid(extowner) FROM pg_extension ORDER BY extname;
SELECT 'sequence', schemaname || '.' || sequencename, last_value FROM pg_sequences ORDER BY 2;
SELECT 'large_object', oid, pg_get_userbyid(lomowner), lomacl, md5(lo_get(oid))
FROM pg_largeobject_metadata ORDER BY oid;
SELECT format(
  'SELECT %L, %L, count(*), '
  'coalesce(md5(string_agg(md5(ROW(t.*)::text), %L ORDER BY md5(ROW(t.*)::text) COLLATE "C")), %L) '
  'FROM %I.%I t',
  'rows', n.nspname || '.' || c.relname, '', '', n.nspname, c.relname)
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p', 'm') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname !~ '^pg_toast'
ORDER BY n.nspname, c.relname \gexec
SQL
        } | psql_in "$container" "$database" -At -F '|'
    done <<<"$names"
}

compare() {
    local source=$1 destination=$2 evidence_dir
    evidence_dir=$(outside_checkout EVIDENCE_DIR "$3")
    mkdir -p -- "$evidence_dir"
    # The source is read as it stands; only the destination's materialized
    # views are refreshed, which also proves its rollup refreshes.
    fingerprint "$source" as-is > "$evidence_dir/source.fingerprint"
    fingerprint "$destination" refresh > "$evidence_dir/destination.fingerprint"
    if ! diff -u -- "$evidence_dir/source.fingerprint" "$evidence_dir/destination.fingerprint" \
        > "$evidence_dir/fingerprint.diff"; then
        die "the destination differs from the source; see $evidence_dir/fingerprint.diff"
    fi
    printf 'storage-migration: %s matches %s; evidence in %s\n' "$destination" "$source" "$evidence_dir"
}

# The bind a container holds at a target, as `type<TAB>source<TAB>writable`.
mount_at() {
    docker inspect --format '{{range .Mounts}}{{printf "%s\t%s\t%s\t%t\n" .Destination .Type .Source .RW}}{{end}}' \
        "$1" | awk -F '\t' -v target="$2" '$1 == target { print $2 "\t" $3 "\t" $4 }'
}

check_service() {
    local container=$1 data_dir kind source writable host_ips host_ip database
    data_dir=$(outside_checkout DATA_DIR "$2")
    IFS=$'\t' read -r kind source writable <<<"$(mount_at "$container" "$DATA_TARGET")"
    if [ "$kind" != bind ] || [ "$writable" != true ]; then
        die "$container does not bind $DATA_TARGET writable"
    fi
    [ "$(realpath -m -- "$source")" = "$data_dir" ] || die "$container keeps its data in $source, not $data_dir"
    IFS=$'\t' read -r kind source writable <<<"$(mount_at "$container" "$INIT_TARGET")"
    if [ "$kind" != bind ] || [ "$writable" != false ]; then
        die "$container does not bind $INIT_TARGET read-only"
    fi
    host_ips=$(docker inspect --format '{{range $port, $bindings := .HostConfig.PortBindings}}{{range $bindings}}
{{- printf "address=%s\n" .HostIp}}{{end}}{{end}}' "$container")
    while IFS= read -r host_ip; do
        [ -n "$host_ip" ] || continue
        [ "$host_ip" = address=127.0.0.1 ] \
            || die "$container publishes a port on '${host_ip#address=}', not on 127.0.0.1 alone"
    done <<<"$host_ips"
    [ "$(docker inspect --format '{{.State.Running}}' "$container")" = true ] || die "$container is not running"
    database=$(docker exec "$container" printenv POSTGRES_DB) || die "$container names no POSTGRES_DB"
    [ "$(psql_in "$container" "$database" -At <<<"$ANALYTICS_SCHEMA")" = t ] \
        || die "$container does not serve the analytics schema in database $database"
    printf 'storage-migration: %s runs on %s, publishes only on 127.0.0.1, and serves %s\n' \
        "$container" "$data_dir" "$database"
}

copy_logs() {
    local source_dir destination_dir manifest files
    source_dir=$(absolute SOURCE_DIR "$1")
    destination_dir=$(outside_checkout DESTINATION_DIR "$2")
    manifest=$(outside_checkout MANIFEST "$3")
    [ -d "$source_dir" ] || die "SOURCE_DIR is not a directory: $source_dir"
    if within "$repo_root/analytics-db" "$source_dir" || within "$source_dir" "$repo_root/analytics-db"; then
        die "SOURCE_DIR overlaps analytics-db, which holds the database's settings and data; copy the logs alone"
    fi
    ! within "$source_dir" "$destination_dir" || die "DESTINATION_DIR lies inside SOURCE_DIR"
    if within "$source_dir" "$manifest" || within "$destination_dir" "$manifest"; then
        die "MANIFEST lies inside a directory being copied"
    fi
    [ ! -e "$manifest" ] || die "MANIFEST already exists: $manifest"
    empty_directory DESTINATION_DIR "$destination_dir"
    [ -z "$(find "$source_dir" ! -type f ! -type d -print -quit)" ] \
        || die "SOURCE_DIR holds something other than files and directories; copy it by hand"

    (cd -- "$source_dir" && find . -type f -print0 | sort -z | xargs -0 -r sha256sum --) > "$manifest"
    cp -a -- "$source_dir/." "$destination_dir/"
    # sha256sum refuses a manifest with no lines, so a directory that held no
    # files is checked by finding none in the copy either.
    if [ -s "$manifest" ]; then
        (cd -- "$destination_dir" && sha256sum --check --strict --quiet -- "$manifest") \
            || die "the copy in $destination_dir does not match $manifest"
    else
        [ -z "$(find "$destination_dir" -type f -print -quit)" ] \
            || die "the copy in $destination_dir does not match $manifest"
    fi
    files=$(wc -l < "$manifest")
    printf 'storage-migration: copied %s file(s) to %s; checksums match %s\n' "$files" "$destination_dir" "$manifest"
}

[ $# -ge 1 ] || usage
command=$1
shift
case "$command:$#" in
    inventory:1) inventory "$@" ;;
    backup:2) backup "$@" ;;
    restore:5) restore "$@" ;;
    start-cluster:5) start_cluster "$@" ;;
    compare:3) compare "$@" ;;
    check-service:2) check_service "$@" ;;
    copy-logs:3) copy_logs "$@" ;;
    *) usage ;;
esac
