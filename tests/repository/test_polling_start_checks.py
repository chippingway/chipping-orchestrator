# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the agent image's daemon mode requires of its repositories before it polls, run on the host against fakes.

The settings name two repositories under different owners, each a clone, with
a worktree root and a log directory; every CLI is signed in. Each repository
reading its own token file starts the orchestrator, and so does one
`GITHUB_TOKEN` for both with no file at all. A token file that is missing,
empty, or unreadable by the account stops the start naming its repository and
the file, and only that repository; an `ORCHESTRATOR_TOKEN_FILE` in place of
the files and a `GITHUB_TOKEN` set empty stop it for the container as a whole.
The analytics database's URL stops it unless it reads as off. A worktree root
that is not set or does not exist, a missing log directory or sink directory,
a sink linked out of the log directory, and a clone that is not there stop
it, each named, the shared paths with every repository and the clone with its
own. A linked worktree moved away from where its clone registers it, or naming
clone metadata that is not there, stops it naming the worktree and `git
worktree repair`, every file kept; repaired, an issue's worktree that is then
not at its issue's path stops it naming `git worktree move`, and put back, it
starts. So does one a clone registers that the container does not reach, a
dirty one moved out of the worktree root, named with its repository until it
is back, the registrations of a target that is itself a linked worktree
included; a registration whose gitdir file is gone, its checkout outside the
root, until `git worktree repair` restores it and the root is set back; one left
under a previous worktree root until it is moved, a retained decomposer checkout
included, its changes moving with it, or reached through a link below the new
root until the link is gone; one of another clone than `REPOS` lists until the
list names its own; and one git cannot open, naming the clone's registration to
restore, until it is restored. A refused start never starts the orchestrator.

`test_agent_bootstrap.py` covers the sign-ins and billing settings, and
`test_deployment_lifecycle.py` the same requirements in the image.
"""
from __future__ import annotations

import operator
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.repository import agent_bootstrap_test_support as support

_RUN = "run"
_SECOND = "other/app"
_GIT = ("git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.com")
_BRANCH = "orchestrator/acme__api/issue-1"
_UNREADABLE = 0
_READABLE = 0o600
_DATABASE_URL = "ANALYTICS_DB_URL"
_TOKEN_FILE = "ORCHESTRATOR_TOKEN_FILE"
# What a token file is made, and what the refusal then says of it.
_BROKEN_TOKENS = (("", "is empty"), (None, "does not exist"))
_REPAIR = "git worktree repair"
_AT = "-C"
_WORKTREE = "worktree"
_DOT_GIT = ".git"
_KEPT = "the work is kept"
_NEW_ROOT = "new"
# Moving a worktree from its clone, as a refusal says to, and repairing one.
_MOVE = (_WORKTREE, "move")
_REPAIRING = (_WORKTREE, "repair")
_DRAFT = "draft"
_UNFINISHED = "unfinished"
_NEEDED = f"; every repository polled here needs it: {support.REPOSITORY}, {_SECOND}"
# A sink linked below the log directory, where the link leads, and what the refusal says.
_UNRESOLVED = "does not land on a file in an existing directory in the container, its links followed:"
_LINKED_SINKS = (
    ("missing/events.jsonl", f"EVENT_LOG_PATH {{linked}} {_UNRESOLVED} {{root}}/logs/missing: No such file"),
    ("missing/../current.jsonl", f"EVENT_LOG_PATH {{linked}} {_UNRESOLVED} {{root}}/logs/missing: No such file"),
    ("missing/", f"EVENT_LOG_PATH {{linked}} {_UNRESOLVED} {{linked}}: it links to missing/, which names a directory"),
    ("../logs", f"EVENT_LOG_PATH {{linked}} {_UNRESOLVED} {{root}}/logs: Is a directory"),
    ("../elsewhere.jsonl", "EVENT_LOG_PATH {linked} resolves to {root}/elsewhere.jsonl in the container, outside"),
)
# Settings naming a missing directory, what the refusal says, and what the same line adds.
_PathCase = tuple[dict[str, str | None], str, str]


def _settings_text(settings: dict[str, str | None]) -> str:
    """`settings` as the lines of a `.env`, leaving out each one that is None or empty."""
    kept = filter(operator.itemgetter(1), settings.items())
    return "".join(f"{name}={setting}\n" for name, setting in kept)


def _missing_paths(missing: Path) -> tuple[_PathCase, ...]:
    """Settings naming the missing directory `missing`, what the refusal says, and what the same line adds."""
    events = missing.parent / support.LOGS / missing.name / "events.jsonl"
    return (
        ({"WORKTREES_DIR": None}, "WORKTREES_DIR is not set", _NEEDED),
        ({"WORKTREES_DIR": str(missing)}, f"WORKTREES_DIR {missing} is not an existing directory", _NEEDED),
        ({"LOG_DIR": str(missing)}, f"LOG_DIR {missing} is not an existing directory", _NEEDED),
        ({"EVENT_LOG_PATH": str(events)}, f"EVENT_LOG_PATH {events} {_UNRESOLVED}", _NEEDED),
        ({"REPOS": f"{_SECOND}|{missing}|main"}, f"target {missing} for '{_SECOND}'", _SECOND),
    )


def _git(*arguments: str) -> None:
    command = (*_GIT, *arguments)
    subprocess.run(command, check=True, capture_output=True, timeout=support.TIMEOUT)


class _PollingCase(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(self.enterContext(TemporaryDirectory()))
        self.session = support.HostSession.create(root)
        self.second = root / "app"
        self.worktrees = root / support.WORKTREES
        project = self.session.project
        first = f"{support.REPOSITORY}|{project}|main"
        self.repos = f"{first};{_SECOND}|{self.second}|main"
        _git("init", "-q", "-b", "main", str(self.second))
        home = self.session.home
        self.tokens = {
            support.REPOSITORY: support.store_token(home, support.REPOSITORY, "synthetic-first"),
            _SECOND: support.store_token(home, _SECOND, "synthetic-second"),
        }
        self.write_settings()
        signed = self.session.entrypoint("setup", "sh", "-c", support.SIGN_IN)
        self.assertEqual(signed.returncode, 0, signed.stderr)

    def write_settings(self, **overrides: str | None) -> None:
        """Write both repositories, the worktree root, and the log directory, `overrides` over them, None dropping."""
        settings = {
            "REPOS": self.repos,
            "WORKTREES_DIR": str(self.worktrees),
            "LOG_DIR": str(self.session.root / support.LOGS),
            **overrides,
        }
        written = self.session.home / support.SETTINGS
        written.write_text(_settings_text(settings), encoding=support.ENCODING)

    def assert_refused(self, *phrases: str, settings: dict[str, str] | None = None) -> str:
        """A run is refused naming every phrase, and starts no orchestrator; returns what it said."""
        before = self.session.calls()
        ran = self.session.entrypoint(_RUN, settings=settings)
        self.assertEqual(ran.returncode, support.REFUSED, ran.stderr)
        unsaid = [phrase for phrase in phrases if phrase not in ran.stderr]
        self.assertEqual(unsaid, [], ran.stderr)
        self.assertEqual(self.session.calls(), before, "the orchestrator never started")
        return ran.stderr

    def assert_refused_alongside(self, phrase: str, added: str) -> None:
        """A run is refused saying `phrase`, with `added` on the same line."""
        said = self.assert_refused(phrase)
        named = [line for line in said.splitlines() if phrase in line]
        self.assertIn(added, named[0])

    def assert_started(self, settings: dict[str, str] | None = None) -> None:
        """A run starts the orchestrator, once more than before."""
        before = len(self.session.calls())
        ran = self.session.entrypoint(_RUN, settings=settings)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(len(self.session.calls()), before + 1)

    def linked_worktree(self) -> Path:
        """A worktree of the first clone under the worktree root, which starts; returns it."""
        clone = str(self.session.project)
        _git(_AT, clone, "commit", "-q", "--allow-empty", "-m", "base")
        registered = self.worktrees / "acme__api" / "issue-1"
        self.add_worktree(_BRANCH, registered)
        self.assert_started()
        return registered

    def add_worktree(self, branch: str, checkout: Path) -> None:
        """Add a worktree of the first clone at `checkout`, on the new branch `branch`."""
        clone = str(self.session.project)
        _git(_AT, clone, _WORKTREE, "add", "-q", "-b", branch, str(checkout))


class SettingsStartTest(_PollingCase):
    def test_both_credential_modes_start(self) -> None:
        self.assert_started()
        for token in self.tokens.values():
            token.unlink()
        self.assert_started({"GITHUB_TOKEN": "synthetic-for-both"})

    def test_repository_without_its_token_is_named(self) -> None:
        stored = self.tokens[_SECOND]
        named = f"{_SECOND}: no GitHub token: {stored}"
        for written, reason in _BROKEN_TOKENS:
            with self.subTest(token=written):
                stored.unlink(missing_ok=True)
                if written is not None:
                    stored.write_text(written, encoding=support.ENCODING)
                said = self.assert_refused(f"{named} {reason}", "GITHUB_TOKEN_FILES")
                self.assertNotIn(f"{support.REPOSITORY}:", said, "the repository with a token is not named")
        if os.getuid():
            stored.write_text("synthetic-second", encoding=support.ENCODING)
            stored.chmod(_UNREADABLE)
            self.addCleanup(stored.chmod, _READABLE)
            self.assert_refused(f"{named} cannot be read")

    def test_overrides_are_refused_in_file_mode(self) -> None:
        blank = {"GITHUB_TOKEN": " "}
        self.assert_refused("GITHUB_TOKEN is set in the container's environment but empty", settings=blank)
        self.write_settings(**{_TOKEN_FILE: str(self.tokens[support.REPOSITORY])})
        self.assert_refused(f"{_TOKEN_FILE} names one token file for every repository")
        self.assert_started({"GITHUB_TOKEN": "synthetic-for-both"})

    def test_database_credentials_are_refused(self) -> None:
        self.write_settings(**{_DATABASE_URL: "postgresql://analytics:secret@db:5432/analytics"})
        self.assert_refused(f"{_DATABASE_URL} is set", "remove it")
        self.write_settings(**{_DATABASE_URL: "off"})
        self.assert_started()

    def test_missing_paths_are_named(self) -> None:
        missing = self.session.root / "missing"
        for overrides, phrase, needed in _missing_paths(missing):
            with self.subTest(settings=overrides):
                self.write_settings(**overrides)
                self.assert_refused_alongside(phrase, needed)
        self.assertFalse(missing.exists(), "the start made none of them")

    def test_linked_sinks_are_named(self) -> None:
        root = self.session.root
        for number, (target, said) in enumerate(_LINKED_SINKS):
            with self.subTest(target=target):
                linked = root / support.LOGS / f"linked-{number}.jsonl"
                linked.symlink_to(target)
                self.write_settings(EVENT_LOG_PATH=str(linked))
                self.assert_refused(said.format(linked=linked, root=root), _NEEDED)

    def test_linked_runtime_log_is_named(self) -> None:
        root = self.session.root
        runtime_log = root / support.LOGS / "orchestrator.log"
        runtime_log.symlink_to("missing/current.log")
        said = f"the runtime log {runtime_log} {_UNRESOLVED} {root}/logs/missing: No such file"
        self.assert_refused(said, _NEEDED)
        runtime_log.unlink()
        self.assert_started()


class PathStartTest(_PollingCase):
    def test_moved_worktree_is_named_until_put_back(self) -> None:
        registered = self.linked_worktree()
        moved = registered.with_name("issue-2")
        shutil.move(registered, moved)
        self.assert_refused(f"{moved}: its clone registers it at {registered}", _REPAIR)
        self.assertTrue((moved / _DOT_GIT).is_file(), "the moved worktree is kept")
        _git(_AT, str(self.session.project), *_REPAIRING, str(moved))
        self.assert_refused(f"{moved}, issue #1's, which the poller looks for at {registered}", "git worktree move")
        moving = (*_MOVE, str(moved), str(registered))
        _git(_AT, str(self.session.project), *moving)
        self.assert_started()

    def test_worktree_of_another_clone_is_named(self) -> None:
        registered = self.linked_worktree()
        self.write_settings(REPOS=f"{support.REPOSITORY}|{self.second}|main")
        said = f"{support.REPOSITORY}: {registered}: its .git names"
        self.assert_refused(said, f"a worktree of another clone than {self.second}, the one REPOS lists")
        self.assertTrue(registered.is_dir(), "the worktree is kept")
        self.write_settings()
        self.assert_started()

    def test_worktree_out_of_reach_is_named(self) -> None:
        registered = self.linked_worktree()
        (registered / _DRAFT).write_text(_UNFINISHED, encoding=support.ENCODING)
        saved = self.session.root / "saved"
        registered.rename(saved)
        clone = self.session.project
        named = f"{support.REPOSITORY}: its clone {clone} registers a worktree at {registered}, which this container"
        self.assert_refused(named, _REPAIR)
        self.assertEqual((saved / _DRAFT).read_text(encoding=support.ENCODING), _UNFINISHED, _KEPT)
        saved.rename(registered)
        self.assert_started()

    def test_linked_target_registrations_are_checked(self) -> None:
        registered = self.linked_worktree()
        target = self.session.root / "target"
        self.add_worktree("target", target)
        listed = f"{support.REPOSITORY}|{target}|main;{_SECOND}|{self.second}|main"
        self.write_settings(REPOS=listed)
        self.assert_started()
        saved = self.session.root / "saved"
        registered.rename(saved)
        named = f"{support.REPOSITORY}: its clone {target} registers a worktree at {registered}"
        self.assert_refused(named, _REPAIR)
        saved.rename(registered)
        self.assert_started()

    def test_unreachable_clone_metadata_is_named(self) -> None:
        marker = self.linked_worktree() / _DOT_GIT
        linked = marker.read_text(encoding=support.ENCODING)
        gone = self.session.root / "gone"
        unreachable = f"gitdir: {gone}\n"
        marker.write_text(unreachable, encoding=support.ENCODING)
        self.assert_refused(f"{marker.parent}: its .git names {gone}, which this container does not reach", _REPAIR)
        self.assertEqual(marker.read_text(encoding=support.ENCODING), unreachable, "the link is kept")
        marker.write_text(linked, encoding=support.ENCODING)
        self.assert_started()


    def test_registration_without_gitdir_is_named(self) -> None:
        registered = self.linked_worktree()
        (registered / _DRAFT).write_text(_UNFINISHED, encoding=support.ENCODING)
        fresh = self.session.root / _NEW_ROOT
        fresh.mkdir()
        self.write_settings(WORKTREES_DIR=str(fresh))
        clone = self.session.project
        entry = clone / _DOT_GIT / "worktrees" / registered.name
        (entry / "gitdir").unlink()
        said = f"{support.REPOSITORY}: its clone {clone} holds the worktree registration {entry}, whose"
        self.assert_refused(said, "`git worktree repair CHECKOUT`")
        self.assertEqual((registered / _DRAFT).read_text(encoding=support.ENCODING), _UNFINISHED, _KEPT)
        _git(_AT, str(clone), *_REPAIRING, str(registered))
        self.write_settings()
        self.assert_started()

    def test_decomposer_left_under_old_root_is_named(self) -> None:
        clone = str(self.session.project)
        issue = self.linked_worktree()
        left = issue.with_name("decompose-1")
        _git(_AT, clone, _WORKTREE, "remove", str(issue))
        _git(_AT, clone, _WORKTREE, "add", "--detach", str(left))
        (left / _DRAFT).write_text(_UNFINISHED, encoding=support.ENCODING)
        expected = self.session.root / _NEW_ROOT / left.parent.name / left.name
        expected.parent.mkdir(parents=True)
        self.write_settings(WORKTREES_DIR=str(expected.parent.parent))
        said = f"at {left}, issue #1's decomposer checkout, which the poller looks for at {expected}"
        self.assert_refused(f"{support.REPOSITORY}: its clone {clone} registers a worktree", said)
        _git(_AT, clone, *_MOVE, str(left), str(expected))
        self.assert_started()
        self.assertEqual((expected / _DRAFT).read_text(encoding=support.ENCODING), _UNFINISHED, "the work moved")


class MovedPathStartTest(_PollingCase):
    def test_left_worktree_is_named_beside_a_new_root(self) -> None:
        registered = self.linked_worktree()
        (registered / _DRAFT).write_text(_UNFINISHED, encoding=support.ENCODING)
        relocated = self.relocate_clone()
        fresh = self.session.root / _NEW_ROOT
        fresh.mkdir()
        self.write_settings(REPOS=self.listed_at(relocated), WORKTREES_DIR=str(fresh))
        named = f"{support.REPOSITORY}: its clone {relocated} registers a worktree at {registered}, whose .git names"
        self.assert_refused(named, _REPAIR)
        self.assertEqual((registered / _DRAFT).read_text(encoding=support.ENCODING), _UNFINISHED, _KEPT)

    def test_left_worktree_under_its_root_is_named(self) -> None:
        registered = self.linked_worktree()
        relocated = self.relocate_clone()
        self.write_settings(REPOS=self.listed_at(relocated))
        self.assert_refused(f"{support.REPOSITORY}: {registered}: its .git names", _REPAIR)

    def test_root_linked_to_the_old_one_is_named(self) -> None:
        registered = self.linked_worktree()
        fresh = self.session.root / _NEW_ROOT
        fresh.mkdir()
        link = fresh / registered.parent.name
        link.symlink_to(registered.parent)
        self.write_settings(WORKTREES_DIR=str(fresh))
        expected = link / registered.name
        said = f"{registered}, issue #1's, which the poller looks for at {expected}, under WORKTREES_DIR"
        self.assert_refused(said, f"remove the link {link}, which keeps")
        link.unlink()
        self.write_settings()
        self.assert_started()

    def test_worktree_under_the_old_root_is_named(self) -> None:
        registered = self.linked_worktree()
        (registered / _DRAFT).write_text(_UNFINISHED, encoding=support.ENCODING)
        expected = self.session.root / _NEW_ROOT / "acme__api" / "issue-1"
        expected.parent.parent.mkdir()
        self.write_settings(WORKTREES_DIR=str(expected.parent.parent))
        clone = self.session.project
        named = f"{support.REPOSITORY}: its clone {clone} registers a worktree at {registered}, issue #1's, which"
        self.assert_refused(named, f"looks for at {expected}", f"git worktree move {registered} {expected}`")
        self.assertEqual((registered / _DRAFT).read_text(encoding=support.ENCODING), _UNFINISHED, _KEPT)
        expected.parent.mkdir()
        moving = (*_MOVE, str(registered), str(expected))
        _git(_AT, str(clone), *moving)
        self.assert_started()
        self.assertEqual((expected / _DRAFT).read_text(encoding=support.ENCODING), _UNFINISHED, "the work moved")

    def test_worktree_git_cannot_open_is_named(self) -> None:
        registered = self.linked_worktree()
        clone = self.session.project
        common = clone / _DOT_GIT / "worktrees" / "issue-1" / "commondir"
        common.unlink()
        named = f"{support.REPOSITORY}: its clone {clone} registers a worktree at {registered}, which"
        self.assert_refused(named, "git cannot open", f"in {common.parent}, keeping the checkout")
        common.write_text("../..\n", encoding=support.ENCODING)
        self.assert_started()

    def relocate_clone(self) -> Path:
        """Move the first clone away, leaving an empty directory where it was; returns where it went."""
        relocated = self.session.root / "relocated"
        self.session.project.rename(relocated)
        self.session.project.mkdir()
        return relocated

    def listed_at(self, clone: Path) -> str:
        """Both repositories, the first cloned at `clone`."""
        return f"{support.REPOSITORY}|{clone}|main;{_SECOND}|{self.second}|main"


if __name__ == "__main__":
    unittest.main()
