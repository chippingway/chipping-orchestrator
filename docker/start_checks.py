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
may replace for all of them; a `GITHUB_TOKEN` set empty is refused. The
analytics database's `ANALYTICS_DB_URL`, which polling never reads and the
agents would receive, is refused. `WORKTREES_DIR` has to be set and, like
`LOG_DIR` and the directory each enabled sink lands in, links followed, an
existing directory the account writes, every directory the sink passes through
on the way, `..` steps included, existing as well, and the sink itself no
directory, nor named by a link that only a directory satisfies, one ending in
`/`, `.`, or `..`, and each sink has to land below LOG_DIR as it resolves here,
the runtime log, `orchestrator.log` in LOG_DIR, checked as an enabled sink is,
so a mistyped root is never started on empty, without the worktrees and host
records kept in the real one, and no audit event is lost to a missing directory
or the container's private storage; a refusal of one names every repository
polled, since each needs it. Every checkout two levels below it that is a
linked worktree has to reach the clone metadata its `.git` names, registered
back at its own path, and, in a configured repository's directory,
to be a worktree of that repository's configured clone; every worktree a configured clone
registers, in the git directory it shares with its worktrees where the clone
is a linked worktree itself, has to have a readable `gitdir` file naming it,
to be there, wherever the clone registers it, to name that registration back,
and to open in git as a worktree sharing the clone's git directory; and an
issue's checkout, the worktree standing on the issue's branch, or else one
named `issue-N`, or its detached decomposer checkout `decompose-N`, in the
repository's directory, has to be where `WORKTREES_DIR` puts it, reached
through no link below the root, since git checks a branch out in one worktree
only, the poller follows no such link, and a checkout it does not find is
one it makes afresh, leaving the old one's changes behind.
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
# address and password.
_GITHUB_TOKEN = "GITHUB_TOKEN"
_TOKEN_FILE = "ORCHESTRATOR_TOKEN_FILE"
_DATABASE_URL = "ANALYTICS_DB_URL"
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
    """The analytics database's address and password, where the settings set them."""
    from orchestrator.service import paths

    if os.environ.get(_DATABASE_URL, "").strip().lower() in _OFF:
        return []
    return [(
        f"{_DATABASE_URL} is set: polling never reads it, and every agent would receive the database's address "
        f"and password; remove it from the container's environment and from {paths.settings_file()}"
    )]


def _directory_problem(name: str, directory: Path) -> str:
    """Why `directory`, which `name` names, is no existing absolute directory the account writes, if it is not."""
    if not directory.is_absolute():
        return f"{name} is {directory}, a relative path; give an absolute one"
    if not directory.is_dir():
        return f"{name} {directory} is not an existing directory in the container"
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
    """Why the enabled sink `name` at `sink` would not land in a writable directory below `logs`, if it would not.

    `logs` is LOG_DIR as it resolves here: the one log directory the
    container mounts, so a file anywhere else, such as its private /tmp, is
    gone with the container.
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
    return _directory_problem(f"the directory of {name} {sink},", landing.parent)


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
    any other directory is named by its path alone.
    """
    from orchestrator.git.worktrees import naming

    root = config.WORKTREES_DIR
    if not root.is_dir():
        return []
    owners = {naming._sanitize_slug(spec.slug): spec for spec in config.default_repo_specs()}
    found = []
    for marker in sorted(root.glob("*/*/.git")):
        spec = owners.get(marker.parent.parent.name)
        problem = _link_problem(marker) if marker.is_file() else ""
        if marker.is_file() and spec is not None:
            problem = problem or _clone_problem(spec, marker)
        if problem:
            found.append(f"{spec.slug}: {problem}" if spec is not None else problem)
    return found


def _clone_problem(spec: Any, marker: Path) -> str:
    """Why the linked worktree whose `.git` file is `marker` is not one of the configured clone of `spec`, if not.

    A worktree's registration lives in the `worktrees` directory of the git
    directory its clone shares with every worktree of it.
    """
    clone = Path(spec.target_root)
    try:
        gitdir = _named_gitdir(marker)
        registrations = Path(os.path.realpath(_common_directory(clone))) / "worktrees"
    except OSError:
        return ""
    if gitdir is None or Path(os.path.realpath(gitdir)).parent == registrations:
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
    """Each worktree the clone of the repository `spec` registers that the poller could not use where it stands."""
    slug, clone = spec.slug, Path(spec.target_root)
    try:
        common = _common_directory(clone)
    except OSError as error:
        return [f"{slug}: the git directory of its clone {clone} cannot be read ({error})"]
    registrations = common / "worktrees"
    try:
        entries = sorted(registrations.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError as error:
        return [f"{slug}: its clone's worktree registrations {registrations} cannot be read ({error})"]
    found = []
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
        )
        if problem:
            found.append(f"{slug}: its clone {clone} registers a worktree at {problem}")
    return found


def _backlink_problem(entry: Path, marker: Path) -> str:
    """Why the worktree a clone's registration `entry` records at the `.git` file `marker` is not that one here."""
    checkout = marker.parent
    if not marker.is_file():
        return f"{checkout}, which this container does not reach; {_repair('NEW_PATH')}"
    try:
        gitdir = _named_gitdir(marker)
    except OSError as error:
        return f"{checkout}, whose .git cannot be read ({error})"
    if gitdir is None or os.path.realpath(gitdir) != os.path.realpath(entry):
        return f"{checkout}, whose .git names {gitdir} instead; {_repair(checkout)}"
    return ""


def _opened_problem(entry: Path, checkout: Path, common: Path) -> str:
    """Why git cannot open `checkout`, which the registration `entry` records, as a worktree sharing `common`."""
    command = ("git", "-C", str(checkout), "rev-parse", "--git-common-dir")
    try:
        ran = subprocess.run(
            command, capture_output=True, text=True, timeout=_STATUS_SECONDS, check=False, stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError) as error:
        said = str(error)
    else:
        # Git prints the directory relative to the checkout where it is below it.
        opened = checkout / ran.stdout.strip()
        if ran.returncode == 0 and os.path.realpath(opened) == os.path.realpath(common):
            return ""
        said = (ran.stderr.strip().splitlines() or [f"it shares {opened} instead"])[-1]
    return (
        f"{checkout}, which git cannot open as a worktree sharing {common} ({said}); restore what git keeps for it "
        f"in {entry}, keeping the checkout and its changes; nothing was changed"
    )


def _checked_out(entry: Path) -> str:
    """The branch the worktree the registration `entry` records stands on, or is being rebased; empty where none."""
    for name in ("HEAD", "rebase-merge/head-name", "rebase-apply/head-name"):
        try:
            head = (entry / name).read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        head = head.removeprefix("ref:").strip()
        if head.startswith("refs/heads/"):
            return head.removeprefix("refs/heads/")
    return ""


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
