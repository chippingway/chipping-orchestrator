# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent image's start checks, which its entry point runs on the orchestrator's own interpreter.

The orchestrator reads settings from the `.env` in the home as well as from
the environment, so these checks load them the way the daemon will and then
look at what its agents would receive. Settings that do not load are refused,
since what the agents would receive is then unknown -- a configured clone the
container does not have among them, which the settings' own diagnostic names
-- and so is any setting the first argument names that the agents would
receive, each of which would bill an API or cloud account.

Then what polling needs before its first tick. Each configured repository has
to have a token, named with the file it would be read from where it has none:
a `GITHUB_TOKEN` for every repository, or with none set, the repository's own
file under `~/.config/<owner>/<name>/token`, which no `ORCHESTRATOR_TOKEN_FILE`
may replace for all of them; a `GITHUB_TOKEN` set empty is refused. A token
file that does not decode as UTF-8 stops the settings from loading instead,
refused as such, naming neither the repository nor the file. The analytics
database's `ANALYTICS_DB_URL`, which polling never reads and the agents would
receive, is refused, and so is its password, as libpq's `PGPASSWORD`, which
the agents would receive too, or as the server's `POSTGRES_PASSWORD`, which
their environment filter strips. `WORKTREES_DIR` has to be set and, like
`LOG_DIR` and the directory each enabled sink lands in, links followed, an
existing directory the account writes, every directory the sink passes through
on the way, `..` steps included, existing as well, and the sink itself no
directory, nor named by a link that only a directory satisfies, one ending in
`/`, `.`, or `..`, and each sink has to land below LOG_DIR as it resolves here,
the runtime log, `orchestrator.log` in LOG_DIR, checked as an enabled sink is,
so a mistyped root is never started on empty, without the worktrees and host
records kept in the real one, and no audit event is lost to a missing directory
or the container's private storage; a refusal of one names every repository
polled, since each needs it. A configured repository's directory below the
root, its clone's git directory, and the `worktrees` directory in that, each
where it is there, have to be directories the account writes, since the
poller makes each issue's worktree in them, the repository's no link. The
root and every directory in it have to be ones the account lists, and each
directory in those one it searches, since a checkout in one it cannot list
or search would go unchecked; a refusal of the root names every repository
polled, and one of a configured repository's directory, or of one in it,
that repository. Every checkout two levels below it that is a
linked worktree has to reach the clone metadata its `.git` names, registered
back at its own path, and, in a configured repository's directory,
to be a worktree of that repository's configured clone, its `.git` no link,
which would read another checkout's registration and branch, and naming a git
directory, as an empty one does not, where nothing at
an issue's path, `issue-N` or `decompose-N`, may be a link, dangling or not,
and nothing at an `issue-N` path may hold no `.git`, each of which the poller
would refuse to work in, reuse, remove, or make a checkout through;
every worktree a configured clone
registers, in the git directory it shares with its worktrees where the clone
is a linked worktree itself, has to have a readable `gitdir` file naming it,
to be there, one the account searches, wherever the clone registers it, to
name that registration back,
and to open in git as a worktree sharing the clone's git directory; and an
issue's checkout, the worktree standing on the issue's branch, or else one
named `issue-N`, or its detached decomposer checkout `decompose-N`, in the
repository's directory, has to be where `WORKTREES_DIR` puts it, reached
through no link below the root, since git checks a branch out in one worktree
only, the poller follows no such link, and a checkout it does not find is
one it makes afresh, leaving the old one's changes behind; and one at
`issue-N` has to stand on the issue's branch, or be rebasing it, as an
interrupted rebase leaves it, since the poller refuses any other there.
One moved without `git worktree repair`, left behind by a clone that moved,
missing what git keeps for it, or left under a previous root is named, with
its repository, and nothing is changed.

Each CLI the other arguments name is then asked, as the executable the
orchestrator is configured to launch and in the environment its agents get,
whether it is signed in to its account. A refusal prints its lines and exits
with REFUSED; passing prints nothing.

Codex counts a login file without tokens, even `{}`, as a ChatGPT login, so
its check also looks for the tokens in that file. Run as `start_checks.py
--codex-tokens FILE`, the script makes only that check, on FILE, without the
settings, as the runbook's Codex import does before it replaces a saved login;
it exits with 1 and says why when FILE holds no tokens.
"""
import errno
import json
import os
import shlex
import stat
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from types import MappingProxyType, ModuleType
from typing import Any, NoReturn

REFUSED = 78
CODEX_TOKENS = "--codex-tokens"
# What a ChatGPT login in Codex's auth.json holds to sign in and to stay signed in with.
_CODEX_TOKEN_NAMES = ("access_token", "refresh_token")
_STATUS_SECONDS = 60
_SIGN_IN = "Run each command named above in the setup shell (docker/bootstrap.sh setup), then start again."
# A Claude login that overrides the one kept in the home, so signing in again changes nothing.
_CLAUDE_TOKEN = "CLAUDE_CODE_OAUTH_TOKEN"
# Where a CLI keeps its login when the agents' environment names no directory of its own.
_CODEX_HOME = "CODEX_HOME"
_CLAUDE_CONFIG_DIR = "CLAUDE_CONFIG_DIR"
# Agents run in each issue's worktree, so a relative directory there is a different one for every issue.
_RELATIVE = (
    "{name} is {directory}, a relative path each issue's worktree would resolve to a different directory; "
    "remove {name} from the container's environment and from the orchestrator's settings, or set it to an "
    "absolute directory in {home}"
)
# The token every repository reads when set, the setting naming one token file
# for all of them in place of each one's own, and the analytics database's
# address and password; and each name the database's credentials go by, with
# who would hold them: the agents' environment filter keeps the URL and
# libpq's PGPASSWORD, and strips the server's POSTGRES_PASSWORD.
_GITHUB_TOKEN = "GITHUB_TOKEN"
_TOKEN_FILE = "ORCHESTRATOR_TOKEN_FILE"
_DATABASE_URL = "ANALYTICS_DB_URL"
_DATABASE_SETTINGS = (
    (_DATABASE_URL, "every agent would receive the database's address and password"),
    ("PGPASSWORD", "every agent would receive the database's password, which the agents' environment filter keeps"),
    ("POSTGRES_PASSWORD", "the agents' environment filter strips it, but the orchestrator would hold the password"),
)
_WORKTREES_DIR = "WORKTREES_DIR"
# How the directory of an issue's decomposer checkout starts, below its repository's.
_DECOMPOSE = "decompose-"
# How many links the kernel follows while opening one path before it gives up.
_LINK_HOPS = 40
# The last components of a link target only a directory satisfies: after a trailing `/`, `.`, and `..`.
_DIRECTORY_NAMES = frozenset(("", ".", ".."))
# What a sink or the database setting reads as off.
_OFF = frozenset(("", "off", "disabled", "none"))
_BIND_TOKEN = (
    "list its token file in GITHUB_TOKEN_FILES, which docker/deployment.sh up binds there read-only, "
    "or start the deployment with GITHUB_TOKEN exported"
)
_NOT_POLLING = "not starting: the orchestrator could not poll its repositories as configured."
# What a status command answered: its exit status, its standard output, and
# the first line it printed, for a refusal to quote.
_Answer = tuple[int, str, str]
_Check = Callable[[ModuleType, Mapping[str, str]], str]


def _refuse(*lines: str) -> NoReturn:
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    sys.exit(REFUSED)


def _asked(command: tuple[str, ...], environment: Mapping[str, str]) -> _Answer:
    """What a CLI's status command answered, or why it gave no answer."""
    try:
        ran = subprocess.run(
            command, env=dict(environment), stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=_STATUS_SECONDS, check=False,
        )
    except OSError as error:
        return 127, "", str(error)
    except subprocess.TimeoutExpired:
        return 124, "", f"no answer in {_STATUS_SECONDS} seconds"
    said = (ran.stdout.strip() or ran.stderr.strip()).splitlines()
    first = said[0] if said else f"exit status {ran.returncode}"
    return ran.returncode, ran.stdout, first


def _codex_tokens(auth: Path) -> str:
    """Why the Codex login file `auth` holds no ChatGPT tokens, or nothing when it holds them."""
    try:
        saved = json.loads(auth.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = None
    tokens = saved.get("tokens") if isinstance(saved, dict) else None
    held = tokens if isinstance(tokens, dict) else {}
    kept = [held.get(name) for name in _CODEX_TOKEN_NAMES]
    if all(isinstance(token, str) and token for token in kept):
        return ""
    return f"{auth} holds no ChatGPT tokens"


def _codex(config: ModuleType, environment: Mapping[str, str]) -> str:
    codex_home = Path(environment.get(_CODEX_HOME) or Path.home() / ".codex")
    if not codex_home.is_absolute():
        return _RELATIVE.format(name=_CODEX_HOME, directory=codex_home, home=Path.home())
    answer = _asked((config.CODEX_BIN, "login", "status"), environment)
    reported = answer[2] if answer[0] else _codex_tokens(codex_home / "auth.json")
    if not reported:
        return ""
    sign_in = f"{shlex.quote(config.CODEX_BIN)} login --device-auth"
    if environment.get(_CODEX_HOME):
        # The setup shell never loads the settings, so the command carries the home they give the agents,
        # which Codex refuses until it exists.
        quoted = shlex.quote(str(codex_home))
        sign_in = f"mkdir -p {quoted} && {_CODEX_HOME}={quoted} {sign_in}"
    return f"Codex is not signed in to a ChatGPT account in {codex_home} ({reported}); run: {sign_in}"


def _claude(config: ModuleType, environment: Mapping[str, str]) -> str:
    config_dir = Path(environment.get(_CLAUDE_CONFIG_DIR) or Path.home() / ".claude")
    if not config_dir.is_absolute():
        return _RELATIVE.format(name=_CLAUDE_CONFIG_DIR, directory=config_dir, home=Path.home())
    answer = _asked((config.CLAUDE_BIN, "auth", "status", "--json"), environment)
    try:
        status = dict(json.loads(answer[1]))
    except (TypeError, ValueError):
        status = {}
    method = status.get("authMethod", "none")
    if status.get("loggedIn") is not True:
        method = "none"
    if method == "claude.ai":
        return ""
    if method == "oauth_token" and environment.get(_CLAUDE_TOKEN):
        from orchestrator.service import paths

        return (
            f"Claude Code would use {_CLAUDE_TOKEN}, set in the agents' environment, instead of the subscription "
            f"login in the home, and signing in again does not change that; remove {_CLAUDE_TOKEN} from the "
            f"container's environment and from {paths.settings_file()}"
        )
    sign_in = f"{shlex.quote(config.CLAUDE_BIN)} auth login"
    if environment.get(_CLAUDE_CONFIG_DIR):
        # The setup shell never loads the settings, so the command carries the directory they give the agents.
        sign_in = f"{_CLAUDE_CONFIG_DIR}={shlex.quote(str(config_dir))} {sign_in}"
    return (
        f"Claude Code is not using a Claude subscription login in {config_dir} (auth method: {method}); "
        f"run: {sign_in}"
    )


def _agy(config: ModuleType, environment: Mapping[str, str]) -> str:
    answer = _asked((config.AGY_BIN, "login", "--status"), environment)
    if not answer[0]:
        return ""
    sign_in = f"{shlex.quote(config.AGY_BIN)} login"
    return f"Antigravity is not signed in ({answer[2]}); run: {sign_in}"


_CHECKS: Mapping[str, _Check] = MappingProxyType({"codex": _codex, "claude": _claude, "agy": _agy})


def _token_file_problem(config: ModuleType, slug: str) -> str:
    """Why the repository `slug` has no token in its own token file, or nothing when it has one."""
    path = config.credentials.token_file(slug)
    try:
        token = path.read_text().strip()
    except FileNotFoundError:
        reason = "does not exist"
    except (OSError, ValueError) as error:
        reason = f"cannot be read ({error})"
    else:
        if token:
            return ""
        reason = "is empty"
    return f"{slug}: no GitHub token: {path} {reason}; {_BIND_TOKEN}"


def _credential_problems(config: ModuleType) -> list[str]:
    """What keeps a configured repository from the token the daemon would read for it."""
    from orchestrator.service import paths

    if _GITHUB_TOKEN in os.environ:
        if os.environ[_GITHUB_TOKEN].strip():
            return []
        return [(
            f"{_GITHUB_TOKEN} is set in the container's environment but empty; export the token in the shell "
            "that starts the deployment, or unset it there to read each repository's token file"
        )]
    if _TOKEN_FILE in os.environ:
        return [(
            f"{_TOKEN_FILE} names one token file for every repository in place of each one's own; "
            f"remove it from the container's environment and from {paths.settings_file()}"
        )]
    found = [_token_file_problem(config, spec.slug) for spec in config.default_repo_specs()]
    return [problem for problem in found if problem]


def _database_problems() -> list[str]:
    """The analytics database's address or password, each where the settings set it."""
    from orchestrator.service import paths

    found = []
    for name, holder in _DATABASE_SETTINGS:
        value = os.environ.get(name, "").strip()
        if value and (name != _DATABASE_URL or value.lower() not in _OFF):
            found.append(
                f"{name} is set: polling never reads it, and {holder}; remove it from the container's environment "
                f"and from {paths.settings_file()}",
            )
    return found


def _directory_problem(name: str, directory: Path) -> str:
    """Why `directory`, which `name` names, is no existing absolute directory the account writes, if it is not."""
    if not directory.is_absolute():
        return f"{name} is {directory}, a relative path; give an absolute one"
    # False, not raising, where a directory above it cannot be searched, as pathlib's own test is from Python 3.13 on.
    if not os.path.isdir(directory):
        return (
            f"{name} {directory} is not an existing directory in the container, or this account, UID {os.getuid()}, "
            "cannot reach it"
        )
    if not os.access(directory, os.W_OK | os.X_OK):
        return f"{name} {directory} is not writable by this account, UID {os.getuid()}"
    return ""


def _root_problem(config: ModuleType) -> str:
    """Why the worktree root is not set, or is no directory the account writes, if it is not."""
    if _WORKTREES_DIR not in os.environ:
        return (
            f"{_WORKTREES_DIR} is not set; name the root every poller of these repositories keeps their worktrees "
            "and host records under"
        )
    problem = _directory_problem(_WORKTREES_DIR, config.WORKTREES_DIR)
    if not problem:
        return ""
    return f"{problem}; create it, or correct it: a new root holds none of the worktrees or host records"


def _path_problems(config: ModuleType) -> list[str]:
    """The worktree root, the log directory, and each enabled sink's directory the daemon could not write.

    The runtime log in LOG_DIR is checked as a sink is, since the daemon
    would otherwise fall back to stderr alone. Each is shared, so each refusal
    names every repository polled.
    """
    from orchestrator.observability.analytics import settings
    from orchestrator.runtime import logs as runtime_logs

    found = [_root_problem(config), _directory_problem("LOG_DIR", config.LOG_DIR)]
    sinks = (
        ("ANALYTICS_LOG_PATH", settings.ANALYTICS_LOG_PATH),
        ("EVENT_LOG_PATH", config.EVENT_LOG_PATH),
        ("TRAJECTORY_LOG_PATH", settings.TRAJECTORY_LOG_PATH),
        ("the runtime log", config.LOG_DIR / runtime_logs._LOG_FILE_NAME),
    )
    logs = Path(os.path.realpath(config.LOG_DIR))
    found.extend(_sink_problem(name, sink, logs) for name, sink in sinks if sink is not None)
    polled = ", ".join(spec.slug for spec in config.default_repo_specs())
    return [f"{problem}; every repository polled here needs it: {polled}" for problem in found if problem]


def _sink_problem(name: str, sink: Path, logs: Path) -> str:
    """Why the enabled sink `name` at `sink` would not land on a file the account can append to below `logs`, if not.

    `logs` is LOG_DIR as it resolves here: the one log directory the
    container mounts, so a file anywhere else, such as its private /tmp, is
    gone with the container. The file may be missing, in a directory the
    account writes; one already there has to be a regular file, not a socket
    or a FIFO, say, that the account writes, and is only asked.
    """
    if not sink.is_absolute():
        return _directory_problem(f"the directory of {name} {sink},", sink.parent)
    try:
        landing = _landing(sink)
    except OSError as error:
        return (
            f"{name} {sink} does not land on a file in an existing directory in the container, its links followed: "
            f"{error.filename}: {error.strerror or error}; point it at a file in an existing directory below LOG_DIR"
        )
    if landing == logs or not landing.is_relative_to(logs):
        return (
            f"{name} {sink} resolves to {landing} in the container, outside LOG_DIR, which resolves to {logs}, "
            "so what it writes would not outlive the container; point it at a file below LOG_DIR"
        )
    problem = _directory_problem(f"the directory of {name} {sink},", landing.parent)
    if problem or not landing.exists():
        return problem
    if not landing.is_file():
        return (
            f"{name} {sink} lands on {landing}, which is no regular file the daemon could append to, such as a socket "
            "or a FIFO; set what is there aside, or point the setting at another file below LOG_DIR"
        )
    if os.access(landing, os.W_OK):
        return ""
    return (
        f"{name} {sink} lands on {landing}, which this account, UID {os.getuid()}, cannot write; give the account "
        "write access to it, or point the setting at another file below LOG_DIR"
    )


def _landing(sink: Path) -> Path:
    """Where `sink` lands as the filesystem opens it, every link followed; only the file itself may be missing.

    Each directory on the way is resolved strictly, so one a `..` step passes
    through has to exist, as it does when the daemon opens the file. Raises
    OSError where one does not, where the links loop, and where the file is a
    directory or a link names one, ending in `/`, `.`, or `..`, so that the
    daemon could not open it to append.
    """
    for _ in range(_LINK_HOPS):
        if not sink.is_symlink():
            landing = Path(os.path.realpath(sink.parent, strict=True)) / sink.name
            if landing.is_dir():
                raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), str(landing))
            return landing
        # Kept as the link spells it: Path drops the trailing slash that makes it name a directory.
        target = os.readlink(sink)
        if os.path.basename(target) in _DIRECTORY_NAMES:
            raise IsADirectoryError(errno.EISDIR, f"it links to {target}, which names a directory", str(sink))
        sink = sink.parent / target
    raise OSError(errno.ELOOP, os.strerror(errno.ELOOP), str(sink))


def _repair(checkout: Path | str) -> str:
    return (
        "keep the clone and its worktrees at the paths git recorded, or after a deliberate move run "
        f"`git worktree repair {checkout}` from the clone; nothing was changed"
    )


def _named_gitdir(marker: Path) -> Path | None:
    """The git directory the `.git` file `marker` names, relative to it where git wrote it so; None where none."""
    named = marker.read_text(encoding="utf-8", errors="replace").strip()
    if not named.startswith("gitdir:"):
        return None
    return marker.parent / named.removeprefix("gitdir:").strip()


def _separate_primary(marker: Path) -> bool:
    """Whether the `.git` file `marker` names a git directory of its own, as `git clone --separate-git-dir` makes.

    A linked worktree's names its registration, which keeps a `commondir`
    file naming the git directory it shares; a missing one is neither.
    """
    try:
        gitdir = _named_gitdir(marker)
    except OSError:
        return False
    return gitdir is not None and gitdir.is_dir() and not (gitdir / "commondir").exists()


def _link_problem(marker: Path) -> str:
    """Why the linked worktree whose `.git` file is `marker` does not reach its clone here, if it does not."""
    checkout = marker.parent
    repair = _repair(checkout)
    try:
        gitdir = _named_gitdir(marker)
    except OSError as error:
        return f"{checkout}: its .git cannot be read ({error})"
    if gitdir is None:
        return ""
    try:
        registered = gitdir / (gitdir / "gitdir").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return f"{checkout}: its .git names {gitdir}, which this container does not reach; {repair}"
    if os.path.realpath(registered) != os.path.realpath(marker):
        return f"{checkout}: its clone registers it at {registered.parent}; {repair}"
    return ""


def _worktree_problems(config: ModuleType) -> list[str]:
    """Each linked worktree under the worktree root whose clone it does not reach, with its repository's name.

    A configured repository's worktrees sit in the directory named for it
    below the root, and each has to be a worktree of that repository's
    configured clone, as the poller checks every checkout it takes; one in
    any other directory is named by its path alone, and so is a directory
    there the account cannot list, or one in it the account cannot search.
    """
    from orchestrator.git.worktrees import naming

    root = config.WORKTREES_DIR
    if not os.path.isdir(root):
        return []
    owners = {naming._sanitize_slug(spec.slug): spec for spec in config.default_repo_specs()}
    found = [problem for name, spec in owners.items() for problem in _linked_entry_problems(spec, root / name)]
    markers, unlisted = _checkout_markers(root, owners)
    found.extend(unlisted)
    for marker in markers:
        spec = owners.get(marker.parent.parent.name)
        problem = _checkout_problem(spec, marker)
        if problem:
            found.append(f"{spec.slug}: {problem}" if spec is not None else problem)
    return found


def _checkout_markers(root: Path, owners: Mapping[str, Any]) -> tuple[list[Path], list[str]]:
    """The `.git` of every checkout two levels below `root`, and each directory there the account cannot reach.

    Listed one directory at a time, since a glob passes over a directory it
    cannot read without a word, and every checkout in it with it; and a
    directory two levels below whose `.git` the account cannot look up, as
    one it cannot search, is refused rather than taken for no checkout.
    `owners` maps each configured repository's directory name to its spec,
    so a refusal of its directory, or of one in it, names it, and one of the
    root every repository.
    """
    try:
        directories = sorted(root.iterdir())
    except OSError as error:
        polled = ", ".join(spec.slug for spec in owners.values())
        return [], [f"{_unlisted(f'{_WORKTREES_DIR} {root}', error)}; every repository polled here needs it: {polled}"]
    markers, found = [], []
    for directory in directories:
        if not os.path.isdir(directory):
            continue
        spec = owners.get(directory.name)
        try:
            checkouts = sorted(directory.iterdir())
        except OSError as error:
            if spec is None:
                found.append(_unlisted(f"{directory}, below {root},", error))
            else:
                found.append(f"{spec.slug}: {_unlisted(f'{directory}, where the poller keeps its checkouts,', error)}")
            continue
        for checkout in checkouts:
            marker = checkout / ".git"
            try:
                os.lstat(marker)
            except PermissionError as error:
                # Where the directory itself cannot be searched, none of its checkouts can be, and it is named once.
                searched = os.access(directory, os.X_OK)
                problem = _unsearched(checkout if searched else directory, error)
                found.append(problem if spec is None else f"{spec.slug}: {problem}")
                if not searched:
                    break
            except OSError:
                problem = _bare_issue_path_problem(spec, checkout) if spec is not None else ""
                if problem:
                    found.append(f"{spec.slug}: {problem}")
            else:
                markers.append(marker)
    return markers, found


def _bare_issue_path_problem(spec: Any, checkout: Path) -> str:
    """Why `checkout`, holding no `.git`, at an `issue-N` path of `spec`'s directory, keeps that issue from the poller.

    The poller takes what stands at an issue's path as its checkout only
    once it proves it a worktree of the configured clone on the issue's
    branch, and refuses to work in, reuse, or remove anything else there,
    such as a copy of a worktree that left its `.git` behind. A link there is
    left to `_linked_entry_problems`; a decomposer's path is not asked: the
    poller proves nothing there, force-removing a worktree registered there
    and failing to make its checkout where anything else stands.
    """
    from orchestrator.git.worktrees import paths

    number = paths._issue_segment_number(checkout.name)
    if number is None or os.path.islink(checkout):
        return ""
    return (
        f"{checkout}, issue #{number}'s checkout by its path, holds no .git, so it is no worktree of "
        f"{spec.target_root}, the clone REPOS lists, and the poller would refuse to work in, reuse, or remove it; set "
        "it aside outside WORKTREES_DIR with its contents; nothing was changed"
    )


def _unsearched(directory: Path, error: OSError) -> str:
    """Why what `directory` holds cannot be checked: the account cannot search it, a `.git` lookup raising `error`."""
    return (
        f"{directory} cannot be searched by this account, UID {os.getuid()} ({error.strerror or error}), so no "
        "checkout there can be checked before polling starts; give the account access to it, keeping what it holds; "
        "nothing was changed"
    )


def _unlisted(named: str, error: OSError) -> str:
    """Why the checkouts in the directory `named` describes cannot be checked, the listing having raised `error`."""
    return (
        f"{named} cannot be listed by this account, UID {os.getuid()} ({error.strerror or error}), so no checkout in "
        "it can be checked before polling starts; give the account read access to it; nothing was changed"
    )


def _linked_entry_problems(spec: Any, directory: Path) -> list[str]:
    """Each link in `directory`, the repository `spec`'s below the root, where the poller keeps an issue's checkout.

    Dangling or not: the poller follows no link below the root, so it would
    refuse to work in, reuse, remove, or make the checkout there. A directory
    that is itself a link is left to `_store_problem`, and so is one the
    account cannot search: each test here reads as false where the lookup
    fails, as pathlib's own do from Python 3.13 on, rather than raising.
    """
    if os.path.islink(directory) or not os.path.isdir(directory):
        return []
    try:
        entries = sorted(directory.iterdir())
    except OSError:
        return []
    return [
        (
            f"{spec.slug}: {entry} is a link to {os.readlink(entry)}, and the poller follows no link below "
            "WORKTREES_DIR, so it would refuse to work in, reuse, remove, or make the issue's checkout there; remove "
            "the link, which keeps what it names; nothing was changed"
        )
        for entry in entries
        if os.path.islink(entry) and _issue_number(entry.name) is not None
    ]


def _issue_number(name: str) -> int | None:
    """The issue whose checkout, `issue-N`, or decomposer checkout, `decompose-N`, the poller keeps at `name`."""
    from orchestrator.git.worktrees import paths

    # A decomposer checkout's number, parsed as strictly as an issue directory's.
    issue = f"issue-{name.removeprefix(_DECOMPOSE)}" if name.startswith(_DECOMPOSE) else name
    return paths._issue_segment_number(issue)


def _checkout_problem(spec: Any, marker: Path) -> str:
    """Why the checkout whose `.git` is `marker` is not one the poller could use, if not; `spec` is its repository's.

    `spec` is None for a directory below the root named for no configured
    repository, whose linked worktrees are only asked to reach their clone.
    A link at an issue's path in a configured repository's directory is left
    to `_linked_entry_problems`; a `.git` that is a link, which would pass
    as the checkout it leads to, is refused in such a directory.
    """
    if spec is not None and marker.parent.is_symlink() and _issue_number(marker.parent.name) is not None:
        return ""
    if spec is not None and os.path.islink(marker):
        # Git reads the registration and HEAD the link leads to, another checkout's, which the poller refuses here.
        return (
            f"{marker.parent}: its .git is a link to {os.readlink(marker)}, so git reads another checkout's "
            "registration and branch there, and the poller would refuse to work in, reuse, or remove it; set it "
            "aside outside WORKTREES_DIR with its contents; nothing was changed"
        )
    if not marker.is_file():
        return _own_repository_problem(spec, marker) if spec is not None else ""
    problem = _link_problem(marker)
    if spec is None:
        return problem
    return problem or _clone_problem(spec, marker)


def _own_repository_problem(spec: Any, marker: Path) -> str:
    """Why the checkout whose `.git` directory is `marker`, a repository of its own, is not the clone of `spec`.

    Such a repository shares no store with the configured clone, so the
    poller takes it for no checkout of the repository, whatever branch it
    stands on; the primary checkout of a clone REPOS names by a linked
    worktree of it does, but at an issue's path only on the issue's branch.
    """
    clone = Path(spec.target_root)
    try:
        if os.path.realpath(marker) == os.path.realpath(_common_directory(clone)):
            return _branch_problem(spec, marker, marker.parent)
    except OSError:
        return ""
    return (
        f"{marker.parent}: a repository of its own, its .git a directory, not a worktree of {clone}, the clone REPOS "
        "lists, which the poller checks every checkout against; set it aside outside WORKTREES_DIR with its "
        "changes; nothing was changed"
    )


def _clone_problem(spec: Any, marker: Path) -> str:
    """Why the linked worktree whose `.git` file is `marker` is not one of the configured clone of `spec`, if not.

    A worktree's registration lives in the `worktrees` directory of the git
    directory its clone shares with every worktree of it. A `.git` file
    naming no git directory, such as an empty one, which git refuses to open,
    proves no registration at all.
    """
    clone = Path(spec.target_root)
    try:
        gitdir = _named_gitdir(marker)
        registrations = Path(os.path.realpath(_common_directory(clone))) / "worktrees"
    except OSError:
        return ""
    if gitdir is None:
        return (
            f"{marker.parent}: its .git names no git directory, so git cannot open it and it is no worktree of "
            f"{clone}, the clone REPOS lists, and the poller would refuse to work in, reuse, or remove it; set it "
            "aside outside WORKTREES_DIR with its contents; nothing was changed"
        )
    if Path(os.path.realpath(gitdir)).parent == registrations:
        return ""
    return (
        f"{marker.parent}: its .git names {gitdir}, a worktree of another clone than {clone}, the one REPOS lists, "
        "which the poller checks every checkout against; list the clone that made it in REPOS, or set the checkout "
        "aside outside WORKTREES_DIR with its changes; nothing was changed"
    )


def _common_directory(clone: Path) -> Path:
    """The git directory every worktree of the checkout `clone` shares, a linked one's included.

    A linked checkout's `.git` is a file naming its own git directory, whose
    `commondir` names the shared one; either link is relative to the file
    holding it where git wrote it so.
    """
    marker = clone / ".git"
    if not marker.is_file():
        return marker
    named = marker.read_text(encoding="utf-8", errors="replace").strip().removeprefix("gitdir:").strip()
    own = clone / named
    try:
        common = (own / "commondir").read_text(encoding="utf-8", errors="replace").strip()
    except FileNotFoundError:
        return own
    return own / common


def _registration_problems(spec: Any) -> list[str]:
    """Each worktree the clone of the repository `spec` registers that the poller could not use where it stands.

    The clone itself first: where it is a linked worktree, it has to be the
    checkout its registration names, as a copy of one is not, while a primary
    checkout whose `.git` file names a git directory of its own, as `git clone
    --separate-git-dir` makes one, has no registration to name; the account has
    to write the directories where git registers each new worktree and where
    the poller makes it, below the worktree root; and its primary checkout
    has to leave every issue's branch to the poller.
    """
    slug, clone = spec.slug, Path(spec.target_root)
    marker = clone / ".git"
    listed = _link_problem(marker) if marker.is_file() and not _separate_primary(marker) else ""
    if listed:
        return [f"{slug}: the clone REPOS lists, {listed}"]
    try:
        common = _common_directory(clone)
    except OSError as error:
        return [f"{slug}: the git directory of its clone {clone} cannot be read ({error})"]
    found = [problem for problem in (_store_problem(spec, common), _primary_problem(spec, common)) if problem]
    registrations = common / "worktrees"
    try:
        entries = sorted(registrations.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return found
    except OSError as error:
        return [*found, f"{slug}: its clone's worktree registrations {registrations} cannot be read ({error})"]
    for entry in entries:
        if not entry.is_dir():
            continue
        try:
            recorded = (entry / "gitdir").read_text(encoding="utf-8", errors="replace").strip()
        except OSError as error:
            found.append(
                f"{slug}: its clone {clone} holds the worktree registration {entry}, whose gitdir file cannot be "
                f"read ({error.strerror or error}), so nothing names its checkout, which `git worktree prune` would "
                f"drop; run `git worktree repair CHECKOUT` from the clone with the checkout whose .git names {entry}, "
                "keeping it and its changes; nothing was changed",
            )
            continue
        # The path is relative to the registration where git wrote it so.
        checkout = (entry / recorded).parent
        problem = (
            _backlink_problem(entry, entry / recorded)
            or _opened_problem(entry, checkout, common)
            or _placement_problem(spec, entry, checkout)
            or _branch_problem(spec, entry, checkout)
        )
        if problem:
            found.append(f"{slug}: its clone {clone} registers a worktree at {problem}")
    return found


def _store_problem(spec: Any, common: Path) -> str:
    """Why the account could not make a worktree of `spec`'s clone, whose git directory is `common`, if not.

    Git registers each worktree in the git directory's `worktrees` directory,
    and the poller makes its checkout in the repository's directory below the
    worktree root, each made where it is missing; one that is there has to be
    a directory the account writes, the repository's no link, since the
    poller follows none below the root. Only asked, never tried.
    """
    from orchestrator import config
    from orchestrator.git.worktrees import naming

    own = config.WORKTREES_DIR / naming._sanitize_slug(spec.slug)
    # False where the root cannot be searched, which its own refusal names, rather than raising.
    if os.path.islink(own):
        return (
            f"{spec.slug}: {own}, where the poller makes its checkouts, is a link, and the poller follows none "
            "below WORKTREES_DIR, so it would refuse every issue's checkout made through it; remove the link, which "
            "keeps what it names, so that the poller makes the directory; nothing was changed"
        )
    registers = "where git registers each worktree of its clone"
    places = ((common, registers), (common / "worktrees", registers), (own, "where the poller makes its checkouts"))
    for directory, role in places:
        if os.path.lexists(directory) and not (directory.is_dir() and os.access(directory, os.W_OK | os.X_OK)):
            return (
                f"{spec.slug}: {directory}, {role}, is not a directory this account, UID {os.getuid()}, writes, so "
                "the poller could not make an issue's worktree; give the account write access to it, or set aside "
                "what is there, keeping it; nothing was changed"
            )
    return ""


def _primary_problem(spec: Any, common: Path) -> str:
    """Why the primary checkout of the clone of `spec`, whose HEAD git keeps in `common`, holds an issue's branch.

    Git checks a branch out in one worktree only, the primary one included,
    so the poller could not make the issue's worktree; a bare clone, which
    has no primary checkout, holds none. Empty where it holds none.
    """
    from orchestrator.git.worktrees import naming, paths

    branch = _checked_out(common)
    number = paths._issue_segment_number(branch.rpartition("/")[2])
    if number is None or branch != naming._branch_name(spec, number):
        return ""
    command = ("git", "config", "--file", str(common / "config"), "--bool", "core.bare")
    try:
        ran = subprocess.run(
            command, capture_output=True, text=True, timeout=_STATUS_SECONDS, check=False, stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        ran = None
    if ran is not None and ran.stdout.strip() == "true":
        return ""
    return (
        f"{spec.slug}: its clone's primary checkout, whose git directory is {common}, stands on {branch}, issue "
        f"#{number}'s branch, which git checks out in one worktree only, so the poller could not make the issue's "
        f"worktree at {paths._worktree_path(spec, number)}; commit or set aside its changes and switch that checkout "
        "to another branch, such as the base; nothing was changed"
    )


def _backlink_problem(entry: Path, marker: Path) -> str:
    """Why the worktree a clone's registration `entry` records at the `.git` file `marker` is not that one here.

    A checkout the account cannot search is named as such, since whether it
    is that worktree cannot be told, rather than taken for one not there.
    """
    checkout = marker.parent
    try:
        regular = stat.S_ISREG(os.stat(marker).st_mode)
    except PermissionError as error:
        return (
            f"{checkout}, which this account, UID {os.getuid()}, cannot search ({error.strerror or error}), so "
            "whether it is that worktree cannot be checked; give the account access to it, keeping what it holds; "
            "nothing was changed"
        )
    except OSError:
        regular = False
    if not regular:
        return f"{checkout}, which this container does not reach; {_repair('NEW_PATH')}"
    try:
        gitdir = _named_gitdir(marker)
    except OSError as error:
        return f"{checkout}, whose .git cannot be read ({error})"
    if gitdir is None or os.path.realpath(gitdir) != os.path.realpath(entry):
        return f"{checkout}, whose .git names {gitdir} instead; {_repair(checkout)}"
    return ""


def _opened_problem(entry: Path, checkout: Path, common: Path) -> str:
    """Why git cannot open `checkout`, which the registration `entry` records, as a worktree sharing `common`.

    Git has to read the checkout as the root of its own work tree too, as the
    poller requires of every checkout it takes.
    """
    command = ("git", "-C", str(checkout), "rev-parse", "--git-common-dir", "--show-toplevel")
    try:
        ran = subprocess.run(
            command, capture_output=True, text=True, timeout=_STATUS_SECONDS, check=False, stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError) as error:
        said = str(error)
    else:
        answered = [*ran.stdout.splitlines(), "", ""]
        # Git prints the directory relative to the checkout where it is below it.
        opened = checkout / answered[0]
        if ran.returncode == 0 and os.path.realpath(opened) == os.path.realpath(common):
            return _rooted_problem(checkout, answered[1])
        said = (ran.stderr.strip().splitlines() or [f"it shares {opened} instead"])[-1]
    return (
        f"{checkout}, which git cannot open as a worktree sharing {common} ({said}); restore what git keeps for it "
        f"in {entry}, keeping the checkout and its changes; nothing was changed"
    )


def _rooted_problem(checkout: Path, top: str) -> str:
    """Why `checkout` is not the root of the work tree git reads there, `top`, if it is not."""
    if os.path.realpath(top) == os.path.realpath(checkout):
        return ""
    return (
        f"{checkout}, whose work tree git reads at {top} instead, as a `core.worktree` setting makes it, so the "
        "poller would not take it for this checkout; remove that setting from its configuration, keeping the "
        "checkout and its changes; nothing was changed"
    )


def _checked_out(entry: Path) -> str:
    """The branch the worktree whose git directory is `entry` stands on, or is being rebased; empty where none.

    Git resolves HEAD, in whatever ref storage the clone keeps, a reftable's
    included, whose HEAD file holds only a placeholder; an interrupted rebase
    detaches HEAD and keeps the branch it rewrites in a file of its own.
    """
    command = ("git", "--git-dir", str(entry), "symbolic-ref", "--quiet", "HEAD")
    try:
        ran = subprocess.run(
            command, capture_output=True, text=True, timeout=_STATUS_SECONDS, check=False, stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        ran = None
    heads = [ran.stdout.strip()] if ran is not None and ran.returncode == 0 else []
    for name in ("rebase-merge/head-name", "rebase-apply/head-name"):
        try:
            heads.append((entry / name).read_text(encoding="utf-8", errors="replace").strip())
        except OSError:
            continue
    branches = [head.removeprefix("refs/heads/") for head in heads if head.startswith("refs/heads/")]
    return branches[0] if branches else ""


def _owned_path(spec: Any, entry: Path, checkout: Path) -> tuple[str, Path] | None:
    """Whose checkout of the repository `spec` `checkout`, registered as `entry`, is, and where the poller keeps it.

    An issue's where it stands on the issue's branch, which git checks out in
    one worktree only, whatever its directory says; otherwise what its
    directory names in the directory named for the repository, as the poller
    makes them under any root: `issue-N`, the issue's worktree, or
    `decompose-N`, the issue's detached decomposer checkout, which the poller
    keeps where a run left changes in it. None for none of these.
    """
    from orchestrator.git.worktrees import decomposition, naming, paths

    branch = _checked_out(entry)
    number = paths._issue_segment_number(branch.rpartition("/")[2])
    if number is not None and branch == naming._branch_name(spec, number):
        return f"issue #{number}'s", paths._worktree_path(spec, number)
    if checkout.parent.name != naming._sanitize_slug(spec.slug):
        return None
    number = paths._issue_segment_number(checkout.name)
    if number is not None:
        return f"issue #{number}'s", paths._worktree_path(spec, number)
    if not checkout.name.startswith(_DECOMPOSE):
        return None
    # The same number, parsed as strictly as an issue directory's.
    number = paths._issue_segment_number(checkout.name.replace(_DECOMPOSE, "issue-", 1))
    if number is None:
        return None
    return f"issue #{number}'s decomposer checkout", decomposition._decompose_worktree_path(spec, number)


def _branch_problem(spec: Any, entry: Path, checkout: Path) -> str:
    """Why `checkout`, registered as `entry` at an issue's path, does not stand on the issue's branch, if it does not.

    The poller takes the tree at `issue-N` as the issue's only where it is on
    the issue's branch, or rebasing it, as an interrupted rebase leaves it,
    and refuses any other, whatever it holds.
    """
    from orchestrator.git.worktrees import naming, paths

    if checkout.parent.name != naming._sanitize_slug(spec.slug):
        return ""
    number = paths._issue_segment_number(checkout.name)
    if number is None:
        return ""
    branch, expected = _checked_out(entry), naming._branch_name(spec, number)
    if branch == expected:
        return ""
    standing = f"the branch {branch}" if branch else "a detached HEAD, rebasing no branch"
    return (
        f"{checkout}, issue #{number}'s checkout by its path, which stands on {standing}, not on the issue's "
        f"branch {expected}, so the poller would refuse to work in, reuse, or remove it; switch it back to "
        f"{expected}, or set it aside outside WORKTREES_DIR with its changes; nothing was changed"
    )


def _linked_below(root: Path, layout: Path) -> Path | None:
    """The first directory of `layout` below `root` that is a link, which the poller does not follow; None for none."""
    reached = root
    for part in layout.parts:
        reached /= part
        if reached.is_symlink():
            return reached
    return None


def _placement_problem(spec: Any, entry: Path, checkout: Path) -> str:
    """Why `checkout`, an issue's checkout of the repository `spec`, is not where `WORKTREES_DIR` puts it.

    As the poller places one: `WORKTREES_DIR` may be reached through a link,
    but nothing below it, so the checkout has to resolve to its directory
    below the resolved root.
    """
    from orchestrator import config

    owned = _owned_path(spec, entry, checkout)
    if owned is None:
        return ""
    whose, expected = owned
    layout = expected.relative_to(config.WORKTREES_DIR)
    if Path(os.path.realpath(checkout)) == Path(os.path.realpath(config.WORKTREES_DIR)) / layout:
        return ""
    link = _linked_below(config.WORKTREES_DIR, layout)
    unlinked = f"remove the link {link}, which keeps what it names, then " if link is not None else ""
    return (
        f"{checkout}, {whose}, which the poller looks for at {expected}, under WORKTREES_DIR, following no "
        f"link below it, and would not use where it is; {unlinked}keep its work by moving it from the clone, "
        f"`mkdir -p {expected.parent} && "
        f"git worktree move {checkout} {expected}`, or, across filesystems, by copying it whole and running "
        f"`git worktree repair {expected}` from the clone, or set WORKTREES_DIR back; nothing was changed"
    )


def _registered_problems(config: ModuleType) -> list[str]:
    """Each worktree a configured clone registers that the poller could not use, named with its repository."""
    found = []
    for spec in config.default_repo_specs():
        found.extend(_registration_problems(spec))
    return found


def _polling_problems(config: ModuleType) -> list[str]:
    """Everything that keeps the daemon from polling its repositories as configured, a line each."""
    return [
        *_credential_problems(config),
        *_database_problems(),
        *_path_problems(config),
        *_worktree_problems(config),
        *_registered_problems(config),
    ]


def main(billing: str, *logins: str) -> None:
    """Refuse the start unless the settings load, bill nothing, can poll, and every CLI `logins` names is signed in."""
    try:
        from orchestrator import config
    except (Exception, SystemExit) as error:  # noqa: BLE001 - any failure leaves what the agents receive unknown
        _refuse("the orchestrator's settings did not load, so what its agents would receive is unknown:", str(error))
    from orchestrator.agents.environment import agent_env
    from orchestrator.service import paths

    environment = agent_env(None)
    received = [name for name in billing.split() if environment.get(name)]
    billed = " ".join(received)
    if billed:
        _refuse(
            f"refusing to start: the orchestrator's settings give its agents {billed}.",
            "Each would bill an API or cloud account instead of the one signed in to in the home;",
            f"remove them from {paths.settings_file()}.",
        )
    polling = _polling_problems(config)
    if polling:
        _refuse(_NOT_POLLING, *polling)
    answers = [_CHECKS[cli](config, environment) for cli in logins]
    missing = [answer for answer in answers if answer]
    if missing:
        _refuse("not starting: a CLI the orchestrator runs would not use its account's sign-in.", *missing, _SIGN_IN)


if __name__ == "__main__":
    if sys.argv[1:2] == [CODEX_TOKENS]:
        sys.exit(_codex_tokens(Path(sys.argv[2])) or None)
    main(*sys.argv[1:])
