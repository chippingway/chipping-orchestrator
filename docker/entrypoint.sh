#!/usr/bin/env bash
# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
#
# The agent image's entry point. Its first argument picks what it does:
#
#   setup [COMMAND ...]  start the session services and run COMMAND, an
#                        interactive bash by default, as the image's account,
#                        in the home and working directory the container was
#                        given. Nothing is checked for a login and nothing
#                        polls: this is where the operator signs the CLIs in.
#   run [ARGUMENTS ...]  start the session services, run start_checks.py,
#                        which loads the orchestrator's settings as the daemon
#                        will, refuses any that would hand its agents an API
#                        or cloud account's billing, and asks every CLI
#                        AGENT_LOGINS names, as the executable the settings
#                        launch and in the agents' environment, whether it is
#                        signed in; then become `chipping-orchestrator run
#                        ARGUMENTS`.
#   anything else        become `chipping-orchestrator` with those arguments,
#                        such as `--version`, starting nothing.
#
# Both modes first refuse a home the account cannot own and write, and every
# setting in the container's environment that would make a CLI bill an API
# account instead of the signed-in one. The session services are a D-Bus
# session bus of the container's own and GNOME Keyring's Secret Service on it,
# which Antigravity keeps its sign-in in. The keyring lives in the home with
# the password that unlocks it, so it is created on the first start and
# unlocked on every later one, in any container given the same home. A
# keyring GNOME Keyring cannot read, and so replaces with a new one, is
# refused rather than signed in to again. A refusal exits with REFUSED and
# deletes nothing from the home. docs/configuration/operations.md has the
# runbook.
set -euo pipefail

readonly REFUSED=78
readonly KEYRINGS="$HOME/.local/share/keyrings"
readonly KEYRING="$KEYRINGS/login.keyring"
readonly UNLOCK="$KEYRINGS/login.password"
readonly SECRET_SERVICE=org.freedesktop.secrets
readonly LOGIN_COLLECTION=/org/freedesktop/secrets/collection/login
# How many tenths of a second the keyring may take to claim its name on the bus.
readonly SERVICE_TENTHS=50
# Each would point a CLI at an API account or a cloud provider's billing in
# place of the subscription login kept in the home.
readonly API_BILLING=(
    ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_USE_VERTEX CLAUDE_CODE_USE_FOUNDRY
    OPENAI_API_KEY CODEX_API_KEY GEMINI_API_KEY AGY_ADC_AUTH
)
readonly LOGIN_NAMES='it takes codex, claude, and agy, separated by commas or spaces.'
# The checks the orchestrator's settings need run on its own interpreter, so
# that they load them as the daemon will; ORCHESTRATOR_PYTHON names it where
# the image's is elsewhere.
readonly ORCHESTRATOR_PYTHON=${ORCHESTRATOR_PYTHON:-/opt/chipping-orchestrator/bin/python}
START_CHECKS="$(dirname "${BASH_SOURCE[0]}")/start_checks.py"
readonly START_CHECKS

refuse() {
    printf 'entrypoint: %s\n' "$1" >&2
    if (($# > 1)); then
        printf '  %s\n' "${@:2}" >&2
    fi
    exit "$REFUSED"
}

check_home() {
    if [[ ! -d "$HOME" || ! -O "$HOME" || ! -w "$HOME" ]]; then
        refuse "$HOME is not a directory that this account, $(id -un) (UID $(id -u)), owns and can write." \
            "Mount the agent home volume docker/bootstrap.sh volume provisions for this image's account."
    fi
}

refuse_api_billing() {
    local name set=()
    for name in "${API_BILLING[@]}"; do
        if [[ -n "${!name:-}" ]]; then
            set+=("$name")
        fi
    done
    if ((${#set[@]})); then
        refuse "refusing to start with ${set[*]} set: the CLIs here run on the accounts signed in to in the home." \
            "Remove those variables from the container's environment."
    fi
}

secret_service_owned() {
    dbus-send --session --print-reply --dest=org.freedesktop.DBus /org/freedesktop/DBus \
        org.freedesktop.DBus.NameHasOwner "string:$SECRET_SERVICE" 2> /dev/null | grep -q 'boolean true'
}

# GNOME Keyring that cannot read login.keyring starts a new login keyring
# beside it, login_1.keyring and on, on every start, so a sign-in kept there is
# gone in the next container.
replaced_keyrings() {
    local found=("$KEYRINGS"/login_*.keyring)
    if [[ -e "${found[0]}" ]]; then
        printf '%s\n' "${found[@]##*/}"
    fi
}

refuse_replaced_keyring() {
    local replaced
    replaced=$(replaced_keyrings)
    if [[ -n "$replaced" ]]; then
        refuse "GNOME Keyring could not read $KEYRING and keeps sign-ins in ${replaced//$'\n'/, } instead," \
            "which no later container finds. Restore $KEYRINGS from a backup of the agent home, or move it" \
            "aside, which signs Antigravity out, and sign in again in the setup shell."
    fi
}

login_collection_locked() {
    dbus-send --session --print-reply --dest="$SECRET_SERVICE" "$LOGIN_COLLECTION" \
        org.freedesktop.DBus.Properties.Get string:org.freedesktop.Secret.Collection string:Locked 2> /dev/null \
        | awk '/boolean/ { print $NF }'
}

unlock_keyring() {
    if [[ -e "$KEYRING" && ! -e "$UNLOCK" ]]; then
        refuse "$KEYRING exists, but $UNLOCK, the password that unlocks it, does not." \
            "Restore both files from the same backup of the agent home, or move $KEYRINGS aside," \
            "which signs Antigravity out, and sign in again in the setup shell."
    fi
    if [[ ! -e "$UNLOCK" ]]; then
        mkdir -p "$KEYRINGS"
        chmod 0700 "$KEYRINGS"
        (umask 077 && od -An -tx1 -N32 /dev/urandom | tr -d ' \n' > "$UNLOCK.new" && mv "$UNLOCK.new" "$UNLOCK")
    fi
    refuse_replaced_keyring
    # With --unlock the daemon creates the login keyring under this password
    # when there is none, and unlocks it otherwise.
    gnome-keyring-daemon --unlock --components=secrets --daemonize < "$UNLOCK" > /dev/null \
        || refuse "GNOME Keyring did not start."
    local tenth=0
    until secret_service_owned; do
        if ((++tenth > SERVICE_TENTHS)); then
            refuse "GNOME Keyring did not take its name on the container's session bus."
        fi
        sleep 0.1
    done
    if [[ "$(login_collection_locked)" != false ]]; then
        refuse "the login keyring in $KEYRINGS did not unlock with $UNLOCK." \
            "Restore login.keyring and login.password from the same backup of the agent home, or move $KEYRINGS" \
            "aside, which signs Antigravity out, and sign in again in the setup shell."
    fi
    refuse_replaced_keyring
}

start_session_services() {
    XDG_RUNTIME_DIR=$(mktemp -d "${TMPDIR:-/tmp}/agent-session.XXXXXX")
    DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
    export XDG_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS
    dbus-daemon --session --address="$DBUS_SESSION_BUS_ADDRESS" --fork --nopidfile --nosyslog > /dev/null \
        || refuse "the container's D-Bus session bus did not start."
    unlock_keyring
}

# The CLIs AGENT_LOGINS names, all three by default, into `logins`.
read_logins() {
    local cli
    IFS=', ' read -r -a logins <<< "${AGENT_LOGINS-codex claude agy}"
    if ((${#logins[@]} == 0)); then
        refuse "AGENT_LOGINS names no CLI; $LOGIN_NAMES"
    fi
    for cli in "${logins[@]}"; do
        case "$cli" in
            codex | claude | agy) ;;
            *) refuse "AGENT_LOGINS names \"$cli\"; $LOGIN_NAMES" ;;
        esac
    done
}

# Refuses with the lines the start checks print when they refuse, and with
# what went wrong when they do not finish.
run_start_checks() {
    local said reported status=0 errors="$XDG_RUNTIME_DIR/start-checks.err"
    said=$("$ORCHESTRATOR_PYTHON" -I "$START_CHECKS" "${API_BILLING[*]}" "${logins[@]}" 2> "$errors") || status=$?
    reported=$(tail -n 5 "$errors")
    rm -f "$errors"
    if ((status == REFUSED)); then
        local lines
        mapfile -t lines <<< "$said"
        refuse "${lines[@]}"
    fi
    if ((status)); then
        refuse "the start checks did not finish on $ORCHESTRATOR_PYTHON:" \
            "${reported:-they reported nothing, exiting with $status.}"
    fi
}

case "${1-}" in
    setup)
        shift
        check_home
        refuse_api_billing
        start_session_services
        if (($# == 0)); then
            printf '%s\n' \
                "Setup shell: $(id -un) (UID $(id -u)) in $HOME, working in $PWD. The orchestrator is not running." \
                "Sign in with: codex login --device-auth; claude auth login; agy login" \
                "Exiting removes this container; the home volume keeps everything." >&2
            set -- bash
        fi
        exec "$@"
        ;;
    run)
        shift
        check_home
        refuse_api_billing
        read_logins
        start_session_services
        run_start_checks
        exec chipping-orchestrator run "$@"
        ;;
    *)
        exec chipping-orchestrator "$@"
        ;;
esac
