# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The operations runbook's save of an interrupted agent's work, and its worktree moves, run as written on a worktree.

The runbook's check tells a checkout holding work from one holding none, an
edit an assume-unchanged entry hides, an executable bit core.fileMode hides,
and the repository a deinitialized submodule keeps in the git directory
included, and a directory status warns it cannot open counting as work, which
the restore refuses too, as it does the changed bit, an edit keeping a file's
size and times, which the times and sizes git keeps would hide, and which both
compare by content, and a repository nested in a tracked directory, which the
check counts as work too, changing nothing, and bytes a clean filter would
store as the commit does, which both compare byte for byte,
and fails, naming neither,
where the checkout's own settings point git at another directory's files.
A linked worktree's index lives in its clone's git directory, so the save keeps
the staged versions as a patch beside a copy of the checkout. Saved, the
checkout force-removed and added again at the same commit, as the next
developer run does with one that carries no commit past its base, and the work
put back, the checkout stages and holds exactly what it did, a staged and an
unstaged deletion included, while the save itself leaves the checkout as it
was, and a path intended to add comes back intended to add, not staged empty.
A save the check cannot vouch for ends without naming it, a deleted path
intended to add included, whether or not the commit tracks it, which the restore
could not mark again, one whose directory cannot be made copies nothing and
fails, and the save refuses, copying nothing, a checkout holding a submodule,
staged or not, whose staged work lives in the git directory the checkout's
removal deletes, and one git does not read itself. The restore refuses a
checkout holding work of its own, an edit an assume-unchanged or skip-worktree
entry hides from status included, in an index too large for one pipe's buffer
under pipefail too, and a file named like a tracked one but for
case, which core.ignoreCase hides, one holding a submodule, whose untracked
files its settings can hide, one whose own settings point git at another
directory's files, and one its clone does not register where it stands,
changing nothing, while the work comes back in a checkout added again under
another root beside a clone moved and repaired, whose .git alone may differ
from the save's: a restore whose copy leaves a saved file out fails. Each move
of the checkout
to another root refuses a path something already stands at, or a repository
directory under the root that is a link, which the poller would not admit,
moving nothing, and otherwise leaves the clone registering the checkout there,
holding all it held. Each refuses a checkout whose own settings name its work
tree, which would keep git reading the old path, moving nothing.
"""
from __future__ import annotations

import os
import re
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.repository import agent_bootstrap_test_support as support

_SH_BLOCK = re.compile(r"^```sh\n(.*?)^```", re.MULTILINE | re.DOTALL)
# What marks each block, and what the check says of a checkout holding none: the check of a checkout's work, the save
# and its check, the restore, and the two moves to another root.
_NO_WORK = "holds no work to save"
_SAVE = 'diff -r --no-dereference -- "$checkout" "$kept"'
_RESTORE = "--exclude=./.git"
_MOVE = 'worktree move "$old" "$new"'
_COPY = 'worktree repair -- "$new"'
# The example paths the blocks assign, which each run here replaces.
_EXAMPLE_PATHS = re.compile(r"^(?:checkout|saved|clone|old|new)=.*\n", re.MULTILINE)
_BRANCH = "orchestrator/acme__api/issue-1"
_DRAFT = "draft"
_NOTES = "notes"
# Files the base commit tracks, which the interrupted work deletes, one with `git rm`, one from the tree alone.
_STAGED_GONE = "staged-gone"
_UNSTAGED_GONE = "unstaged-gone"
_CONFIG = "-c"
_CONFIGURE = "config"
_IDENTITY = (_CONFIG, "user.name=Runbook", _CONFIG, "user.email=runbook@example.invalid")
_COMMIT = (*_IDENTITY, "commit", "--quiet", "-m")
_SAVED = "saved"
_WORKTREE = "worktree"
_ADD = "add"
_LISTED = (_WORKTREE, "list", "--porcelain")
# A `cp` standing in for the real one, which only says it was asked to copy.
_WATCHED_COPY = 'cp() { echo "cp was asked to copy" >&2; return 1; }\n'
_OCCUPIED = "is already there; settle what stands there by hand first"
# What the restore says of an index entry git was told not to compare, and an edit such an entry hides.
_HIDDEN = "has a submodule, or index entries git does not compare"
_LIBRARY = "lib"
_GITMODULES = ".gitmodules"
_VENDOR = "vendor"
_SUBMODULE_ADD = (_CONFIG, "protocol.file.allow=always", "submodule", "--quiet", _ADD)
_WORK = "holds work; save it"
_ASSUME_UNCHANGED = ("update-index", "--assume-unchanged", _UNSTAGED_GONE)
_NOT_ITSELF = "itself; "
# Enough index entries, all sorting after the ones a test hides, that their listing overflows a pipe's buffer.
_PADDING = "zz-padding"
_PADDED = 4000
_OPEN = 0o700
_UNSTAGE = ("reset", "-q", "HEAD")
_EXECUTABLE = 0o755
# Settings for one worktree alone, and the one of them naming the directory whose files git reads for it.
_PER_WORKTREE = (_CONFIGURE, "extensions.worktreeConfig", "true")
_WORK_TREE_SET = (_CONFIGURE, "--worktree", "core.worktree")
_UNSAVED = "unsaved local work\n"
_HELD_WORK = "holds work of its own"
_UNCHANGED = "the restore changed nothing"
_LINKED = "is a link; the poller admits no checkout through it"
# A modification time, in nanoseconds, long before any test runs, which an edit of the same size keeps.
_LONG_AGO_NS = 1_000_000_000_000_000_000
_EDITED_IN_PLACE = f"{_UNSTAGED_GONE.upper()}\n"
# A `tar` that leaves the untracked notes out of what it copies.
_DROPPING_TAR = f'tar() {{ command tar --exclude=./{_NOTES} "$@"; }}\n'
# A clean filter storing the draft without the output lines a file holds, which the commit then matches.
_FILTERED = f"{_DRAFT} filter=strip\n"
_STRIP = ("filter.strip.clean", "sed '/^output:/d'")
_FILTERED_OUT = "edited\noutput: unsaved results\n"


def _block(marker: str) -> str:
    """The runbook's `sh` block holding `marker`, without the example paths it assigns."""
    text = support.RUNBOOK.read_text(encoding=support.ENCODING)
    block = next(found for found in _SH_BLOCK.findall(text) if marker in found)
    return _EXAMPLE_PATHS.sub("", block)


class _CheckoutCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.clone = self.root / "api"
        self.checkout = self.root / "wt" / "acme__api" / "issue-1"
        self.environment = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.root),
            "TMPDIR": str(self.root),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.git(self.root, "init", "-b", "main", str(self.clone))
        for tracked in (_STAGED_GONE, _UNSTAGED_GONE):
            (self.clone / tracked).write_text(f"{tracked}\n", encoding=support.ENCODING)
        self.git(self.clone, _ADD, _STAGED_GONE, _UNSTAGED_GONE)
        self.git(self.clone, *_COMMIT, "base")
        added = (_WORKTREE, _ADD, "-b", _BRANCH, str(self.checkout), "main")
        self.git(self.clone, *added)
        self.interrupt()
        self.before = self.held(self.checkout)

    def interrupt(self) -> None:
        """Leave the checkout as an agent stopped mid-run can: staged, unstaged, deleted, and untracked work."""
        draft = self.checkout / _DRAFT
        draft.write_text("staged\n", encoding=support.ENCODING)
        self.git(self.checkout, _ADD, _DRAFT)
        self.git(self.checkout, "rm", "-q", _STAGED_GONE)
        draft.write_text("edited\n", encoding=support.ENCODING)
        (self.checkout / _UNSTAGED_GONE).unlink()
        (self.checkout / _NOTES).write_text("untracked\n", encoding=support.ENCODING)

    def git(self, where: Path, *arguments: str) -> str:
        """Run git in `where` with `arguments`, returning what it prints."""
        ran = subprocess.run(
            ("git", "-C", str(where), *arguments),
            capture_output=True, text=True, check=True, timeout=support.TIMEOUT, env=self.environment,
        )
        return ran.stdout

    def run_block(self, marker: str, prelude: str = "", **paths: Path) -> subprocess.CompletedProcess[str]:
        """Run the block holding `marker` after `prelude`, with `paths` set, as the operator sets them before it."""
        settings = {name: str(path) for name, path in paths.items()}
        return subprocess.run(
            ("bash", "-c", f"{prelude}{_block(marker)}"),
            capture_output=True, text=True, check=False, timeout=support.TIMEOUT, env=self.environment | settings,
        )

    def held(self, checkout: Path) -> tuple[str, str, str, str, str]:
        """What `checkout` reports changed, the tree its next commit would record, what it stages of the draft, the
        draft it holds, and its untracked notes."""
        changed = self.git(checkout, "status", "--porcelain=v1", "--untracked-files=all")
        committed = self.git(checkout, "write-tree")
        staged = self.git(checkout, "show", f":{_DRAFT}")
        draft = (checkout / _DRAFT).read_text(encoding=support.ENCODING)
        return changed, committed, staged, draft, (checkout / _NOTES).read_text(encoding=support.ENCODING)

    def save(self) -> Path:
        """Save the checkout's work, as the runbook does, and return the copy the save names."""
        saved = self.root / _SAVED
        saving = self.run_block(_SAVE, checkout=self.checkout, saved=saved)
        self.assertEqual(saving.returncode, 0, saving.stderr)
        self.assertIn(f"saved {self.checkout} in ", saving.stdout)
        return next(found for found in saved.iterdir() if found.is_dir())

    def save_and_recreate(self) -> Path:
        """Save the checkout's work, then remove the checkout and add it again, as the next developer run does."""
        kept = self.save()
        self.assertEqual(self.held(self.checkout), self.before, "the save leaves the checkout as it was")
        self.git(self.clone, _WORKTREE, "remove", "--force", str(self.checkout))
        self.git(self.clone, _WORKTREE, _ADD, str(self.checkout), _BRANCH)
        return kept


class InterruptedWorkTest(_CheckoutCase):
    def test_saved_work_comes_back_after_recreation(self) -> None:
        kept = self.save_and_recreate()
        restoring = self.run_block(_RESTORE, checkout=self.checkout, kept=kept)
        self.assertEqual(restoring.returncode, 0, restoring.stderr)
        self.assertIn(f"restored {self.checkout} from {kept}", restoring.stdout)
        self.assertEqual(self.held(self.checkout), self.before)

    def test_intent_to_add_comes_back(self) -> None:
        self.git(self.checkout, _ADD, "-N", _NOTES)
        self.before = self.held(self.checkout)
        self.assertIn(f" A {_NOTES}\n", self.before[0])
        kept = self.save_and_recreate()
        restoring = self.run_block(_RESTORE, checkout=self.checkout, kept=kept)
        self.assertEqual(restoring.returncode, 0, restoring.stderr)
        self.assertEqual(self.held(self.checkout), self.before, "the path is intended to add, not staged empty")

    def test_work_comes_back_beside_a_moved_clone(self) -> None:
        kept = self.save()
        self.clone = self.clone.rename(self.root / "moved-api")
        self.git(self.clone, _WORKTREE, "repair", str(self.checkout))
        self.git(self.clone, _WORKTREE, "remove", "--force", str(self.checkout))
        added = self.root / "new-root" / "acme__api" / "issue-1"
        self.git(self.clone, _WORKTREE, _ADD, str(added), _BRANCH)
        restoring = self.run_block(_RESTORE, checkout=added, kept=kept)
        self.assertEqual(restoring.returncode, 0, restoring.stderr)
        self.assertEqual(self.held(added), self.before, "the saved .git alone names the old registration")

    def test_restore_that_drops_a_saved_file_fails(self) -> None:
        kept = self.save_and_recreate()
        restoring = self.run_block(_RESTORE, _DROPPING_TAR, checkout=self.checkout, kept=kept)
        self.assertNotEqual(restoring.returncode, 0)
        self.assertIn(f"Only in {kept}: {_NOTES}", restoring.stderr)
        self.assertNotIn("restored ", restoring.stdout)

    def test_unregistered_checkout_is_refused(self) -> None:
        kept = self.save_and_recreate()
        unregistered = self.root / "unregistered"
        self.checkout.rename(unregistered)
        restoring = self.run_block(_RESTORE, checkout=unregistered, kept=kept)
        self.assertNotEqual(restoring.returncode, 0)
        self.assertIn(f"the clone does not register {unregistered} where it stands", restoring.stderr)
        self.assertTrue((unregistered / _UNSTAGED_GONE).exists(), _UNCHANGED)

    def test_bytes_a_clean_filter_drops_are_work(self) -> None:
        (self.checkout / ".gitattributes").write_text(_FILTERED, encoding=support.ENCODING)
        self.git(self.checkout, _CONFIGURE, *_STRIP)
        self.git(self.checkout, _ADD, ".gitattributes", _DRAFT)
        self.git(self.checkout, *_COMMIT, "store the draft without its output")
        self.before = self.held(self.checkout)
        kept = self.save_and_recreate()
        draft = self.checkout / _DRAFT
        draft.write_text(_FILTERED_OUT, encoding=support.ENCODING)
        self.git(self.checkout, _ADD, _DRAFT)
        checking = self.run_block(_NO_WORK, checkout=self.checkout)
        self.assertIn(_WORK, checking.stdout, "the filter stores the draft as committed, but its bytes differ")
        restoring = self.run_block(_RESTORE, checkout=self.checkout, kept=kept)
        self.assertIn(f"{self.checkout} differs from its commit by content", restoring.stderr)
        self.assertEqual(draft.read_text(encoding=support.ENCODING), _FILTERED_OUT, "the restore leaves the output")


class WorkCheckTest(_CheckoutCase):
    def test_check_tells_work_from_none(self) -> None:
        checking = self.run_block(_NO_WORK, checkout=self.checkout)
        self.assertEqual(checking.returncode, 0, checking.stderr)
        self.assertIn(f"{self.checkout} {_WORK}", checking.stdout)
        self.save_and_recreate()
        checking = self.run_block(_NO_WORK, checkout=self.checkout)
        self.assertIn(f"{self.checkout} {_NO_WORK}", checking.stdout, "a checkout made afresh holds none")
        self.git(self.checkout, *_ASSUME_UNCHANGED)
        (self.checkout / _UNSTAGED_GONE).write_text(_UNSAVED, encoding=support.ENCODING)
        checking = self.run_block(_NO_WORK, checkout=self.checkout)
        self.assertIn(_WORK, checking.stdout, "an edit hidden from status is work")

    def test_check_finds_a_deinitialized_submodule(self) -> None:
        self.save_and_recreate()
        self.git(self.checkout, *_SUBMODULE_ADD, str(self.clone), _LIBRARY)
        (self.checkout / _LIBRARY / _DRAFT).write_text(_UNSAVED, encoding=support.ENCODING)
        self.git(self.checkout / _LIBRARY, _ADD, _DRAFT)
        self.git(self.checkout, "submodule", "deinit", "-f", _LIBRARY)
        self.git(self.checkout, *_UNSTAGE, _LIBRARY, _GITMODULES)
        (self.checkout / _GITMODULES).unlink()
        checking = self.run_block(_NO_WORK, checkout=self.checkout)
        self.assertIn(_WORK, checking.stdout, "its staged draft lives in the git directory the removal deletes")

    def test_hidden_mode_change_is_work(self) -> None:
        kept = self.save_and_recreate()
        self.git(self.checkout, _CONFIGURE, "core.fileMode", "false")
        changed = self.checkout / _UNSTAGED_GONE
        changed.chmod(_EXECUTABLE)
        checking = self.run_block(_NO_WORK, checkout=self.checkout)
        self.assertIn(_WORK, checking.stdout, "the executable bit changed")
        restoring = self.run_block(_RESTORE, checkout=self.checkout, kept=kept)
        self.assertIn(_HELD_WORK, restoring.stderr)
        self.assertTrue(changed.exists(), _UNCHANGED)

    def test_edit_keeping_size_and_time_is_work(self) -> None:
        kept = self.save_and_recreate()
        self.git(self.checkout, _CONFIGURE, "core.trustctime", "false")
        edited = self.checkout / _UNSTAGED_GONE
        os.utime(edited, ns=(_LONG_AGO_NS, _LONG_AGO_NS))
        self.git(self.checkout, "status")
        edited.write_text(_EDITED_IN_PLACE, encoding=support.ENCODING)
        os.utime(edited, ns=(_LONG_AGO_NS, _LONG_AGO_NS))
        checking = self.run_block(_NO_WORK, checkout=self.checkout)
        self.assertIn(_WORK, checking.stdout, "only the file's content tells the edit")
        restoring = self.run_block(_RESTORE, checkout=self.checkout, kept=kept)
        self.assertIn(f"{self.checkout} differs from its commit by content", restoring.stderr)
        self.assertEqual(edited.read_text(encoding=support.ENCODING), _EDITED_IN_PLACE, "the restore leaves the edit")

    @unittest.skipIf(os.geteuid() == 0, "root reads a directory its mode closes")
    def test_unreadable_directory_is_not_clean(self) -> None:
        kept = self.save_and_recreate()
        drafts = self.checkout / "drafts"
        drafts.mkdir()
        (drafts / "important").write_text(_UNSAVED, encoding=support.ENCODING)
        drafts.chmod(0)
        self.addCleanup(drafts.chmod, _OPEN)
        checking = self.run_block(_NO_WORK, checkout=self.checkout)
        self.assertIn(_WORK, checking.stdout, "status warned of a directory it could not open")
        restoring = self.run_block(_RESTORE, checkout=self.checkout, kept=kept)
        self.assertIn("or git could not look at all of it", restoring.stderr)
        self.assertTrue((self.checkout / _STAGED_GONE).exists(), _UNCHANGED)

    def test_redirected_checkout_is_refused(self) -> None:
        self.save_and_recreate()
        self.git(self.checkout, *_PER_WORKTREE)
        self.git(self.checkout, *_WORK_TREE_SET, str(self.clone))
        (self.checkout / "unsaved").write_text(_UNSAVED, encoding=support.ENCODING)
        again = self.root / "again"
        for marker, paths in ((_NO_WORK, {}), (_SAVE, {_SAVED: again})):
            with self.subTest(marker=marker):
                refused = self.run_block(marker, checkout=self.checkout, **paths)
                self.assertNotEqual(refused.returncode, 0)
                self.assertEqual(refused.stdout, "", "neither finds the checkout free of work nor saves it")
                self.assertIn(f"{self.checkout} {_NOT_ITSELF}", refused.stderr)
        self.assertFalse(again.exists(), "the save copies nothing")

    def test_nested_repository_is_work(self) -> None:
        vendor = self.checkout / _VENDOR
        vendor.mkdir()
        (vendor / _DRAFT).write_text(_UNSAVED, encoding=support.ENCODING)
        self.git(self.checkout, _ADD, _VENDOR)
        self.git(self.checkout, *_COMMIT, _VENDOR, "--only", _VENDOR)
        self.before = self.held(self.checkout)
        kept = self.save_and_recreate()
        self.git(vendor, "init", "-q")
        self.git(vendor, _ADD, _DRAFT)
        checking = self.run_block(_NO_WORK, checkout=self.checkout)
        self.assertIn(_WORK, checking.stdout, "a repository nested in a tracked directory, its index included")
        restoring = self.run_block(_RESTORE, checkout=self.checkout, kept=kept)
        self.assertIn(f"{self.checkout} holds a repository of its own", restoring.stderr)
        self.assertTrue((vendor / ".git" / "index").exists(), "the restore leaves the nested index")


class SaveRefusalTest(_CheckoutCase):
    def assert_deleted_intent_not_saved(self, name: str) -> None:
        """The path `name`, intended to add and then deleted, fails the save, which leaves the checkout as it was."""
        intended = self.checkout / name
        intended.touch()
        self.git(self.checkout, _ADD, "-N", name)
        intended.unlink()
        before = self.held(self.checkout)
        saving = self.run_block(_SAVE, checkout=self.checkout, saved=self.root / _SAVED)
        self.assertNotEqual(saving.returncode, 0, "the restore could not mark the path again")
        self.assertNotIn("saved ", saving.stdout)
        self.assertEqual(self.held(self.checkout), before)

    def test_deleted_intent_to_add_is_not_saved(self) -> None:
        self.assert_deleted_intent_not_saved("extra")

    def test_deleted_tracked_intent_is_not_saved(self) -> None:
        self.git(self.checkout, "rm", "--quiet", "--cached", _UNSTAGED_GONE)
        self.assert_deleted_intent_not_saved(_UNSTAGED_GONE)

    def test_unmade_save_directory_copies_nothing(self) -> None:
        saved = self.root / _SAVED
        saved.touch()
        saving = self.run_block(_SAVE, _WATCHED_COPY, checkout=self.checkout, saved=saved)
        self.assertNotEqual(saving.returncode, 0)
        self.assertNotIn("cp was asked to copy", saving.stderr)
        self.assertNotIn("saved ", saving.stdout)

    @unittest.skipIf(os.geteuid() == 0, "root reads a file its mode closes")
    def test_unfaithful_save_is_not_named(self) -> None:
        unreadable = self.checkout / "unreadable"
        unreadable.write_text("synthetic\n", encoding=support.ENCODING)
        unreadable.chmod(0)
        saving = self.run_block(_SAVE, checkout=self.checkout, saved=self.root / _SAVED)
        self.assertNotEqual(saving.returncode, 0)
        self.assertNotIn("saved ", saving.stdout)
        self.assertIn("Permission denied", saving.stderr)

    def test_save_refuses_a_submodule(self) -> None:
        self.git(self.checkout, *_SUBMODULE_ADD, str(self.clone), _LIBRARY)
        (self.checkout / _LIBRARY / _DRAFT).write_text(_UNSAVED, encoding=support.ENCODING)
        self.git(self.checkout / _LIBRARY, _ADD, _DRAFT)
        saved = self.root / _SAVED
        # First with the submodule staged in the checkout, then unstaged, its repository left in the git directory.
        for gitlink in ("staged", "unstaged"):
            with self.subTest(gitlink=gitlink):
                saving = self.run_block(_SAVE, checkout=self.checkout, saved=saved)
                self.assertNotEqual(saving.returncode, 0, "the submodule's staged work goes with the registration")
                self.assertIn(f"{self.checkout} holds a submodule", saving.stderr)
                self.assertFalse(saved.exists(), "the save copies nothing")
                self.git(self.checkout, *_UNSTAGE, _LIBRARY)


class RestoreRefusalTest(_CheckoutCase):
    def assert_refused(self, kept: Path, said: str, unsaved: Path, prelude: str = "") -> None:
        """The restore from `kept`, after `prelude`, refuses, saying `said`, and leaves `unsaved` holding its work."""
        restoring = self.run_block(_RESTORE, prelude, checkout=self.checkout, kept=kept)
        self.assertNotEqual(restoring.returncode, 0)
        self.assertIn(said, restoring.stderr)
        self.assertEqual(unsaved.read_text(encoding=support.ENCODING), _UNSAVED, "the unsaved work stays")

    def test_restore_refuses_work_of_its_own(self) -> None:
        kept = self.save_and_recreate()
        notes = self.checkout / _NOTES
        notes.write_text(_UNSAVED, encoding=support.ENCODING)
        self.assert_refused(kept, _HELD_WORK, notes)
        self.assertTrue((self.checkout / _UNSTAGED_GONE).exists(), _UNCHANGED)

    def test_restore_refuses_edits_hidden_from_status(self) -> None:
        kept = self.save_and_recreate()
        hidden = self.checkout / _UNSTAGED_GONE
        for flag in ("assume-unchanged", "skip-worktree"):
            with self.subTest(flag=flag):
                self.git(self.checkout, "update-index", f"--{flag}", _UNSTAGED_GONE)
                hidden.write_text(_UNSAVED, encoding=support.ENCODING)
                self.assert_refused(kept, _HIDDEN, hidden)
                self.git(self.checkout, "update-index", f"--no-{flag}", _UNSTAGED_GONE)
                self.git(self.checkout, "checkout", "--", _UNSTAGED_GONE)

    def test_large_index_hides_no_edit_under_pipefail(self) -> None:
        kept = self.save_and_recreate()
        padding = self.checkout / _PADDING
        padding.mkdir()
        for number in range(_PADDED):
            (padding / str(number)).touch()
        self.git(self.checkout, _ADD, _PADDING)
        self.git(self.checkout, *_COMMIT, "pad the index")
        head = self.git(self.checkout, "rev-parse", "HEAD")
        Path(f"{kept}.head").write_text(head, encoding=support.ENCODING)
        self.git(self.checkout, *_ASSUME_UNCHANGED)
        hidden = self.checkout / _UNSTAGED_GONE
        hidden.write_text(_UNSAVED, encoding=support.ENCODING)
        self.assert_refused(kept, _HIDDEN, hidden, "set -o pipefail\n")

    def test_restore_refuses_a_name_differing_in_case(self) -> None:
        kept = self.save_and_recreate()
        folded = self.checkout / _STAGED_GONE.upper()
        if folded.exists():
            self.skipTest("the filesystem folds case, so no two names differ in case alone")
        self.git(self.checkout, _CONFIGURE, "core.ignoreCase", "true")
        folded.write_text(_UNSAVED, encoding=support.ENCODING)
        self.assert_refused(kept, _HELD_WORK, folded)

    def test_restore_refuses_a_submodule(self) -> None:
        kept = self.save_and_recreate()
        self.git(self.checkout, *_SUBMODULE_ADD, str(self.clone), _LIBRARY)
        self.git(self.checkout, *_COMMIT, "add a submodule")
        self.git(self.checkout, _CONFIGURE, f"submodule.{_LIBRARY}.ignore", "dirty")
        head = self.git(self.checkout, "rev-parse", "HEAD")
        Path(f"{kept}.head").write_text(head, encoding=support.ENCODING)
        unsaved = self.checkout / _LIBRARY / "new-work"
        unsaved.write_text(_UNSAVED, encoding=support.ENCODING)
        self.assert_refused(kept, _HIDDEN, unsaved)

    def test_restore_refuses_a_redirected_work_tree(self) -> None:
        kept = self.save_and_recreate()
        self.git(self.checkout, *_PER_WORKTREE)
        self.git(self.checkout, *_WORK_TREE_SET, str(self.clone))
        unsaved = self.checkout / "unsaved"
        unsaved.write_text(_UNSAVED, encoding=support.ENCODING)
        redirected = self.clone.resolve()
        self.assert_refused(kept, f"git takes {redirected} for the files of {self.checkout}", unsaved)


class WorktreeMoveTest(_CheckoutCase):
    def setUp(self) -> None:
        super().setUp()
        self.new = self.root / "other-root" / "acme__api" / "issue-1"
        self.new.mkdir(parents=True)
        self.paths = {"clone": self.clone, "old": self.checkout, "new": self.new}

    def assert_refused_while_occupied(self, marker: str) -> None:
        """The move `marker` marks refuses the occupied path, moving nothing; then the path is cleared."""
        refused = self.run_block(marker, **self.paths)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(f"{self.new} {_OCCUPIED}", refused.stderr)
        self.assertEqual(list(self.new.iterdir()), [], "nothing is moved into the occupied path")
        self.assertEqual(self.held(self.checkout), self.before)
        self.new.rmdir()

    def assert_moved(self, marker: str, said: str) -> None:
        """The move `marker` marks puts the checkout at the cleared path, which the clone registers, with its work."""
        moved = self.run_block(marker, **self.paths)
        self.assertEqual(moved.returncode, 0, moved.stderr)
        told = f"{said} {self.checkout} to {self.new}"
        self.assertIn(told, moved.stdout)
        registered = self.git(self.clone, *_LISTED)
        resolved = self.new.resolve()
        self.assertIn(f"worktree {resolved}\n", registered)
        self.assertEqual(self.held(self.new), self.before)

    def test_move_on_one_filesystem(self) -> None:
        self.assert_refused_while_occupied(_MOVE)
        self.assert_moved(_MOVE, "moved")

    def test_copy_across_filesystems(self) -> None:
        self.assert_refused_while_occupied(_COPY)
        self.assert_moved(_COPY, "copied")

    def test_checkout_naming_its_work_tree_is_refused(self) -> None:
        self.new.rmdir()
        self.git(self.checkout, *_PER_WORKTREE)
        self.git(self.checkout, *_WORK_TREE_SET, str(self.checkout))
        for marker in (_MOVE, _COPY):
            with self.subTest(marker=marker):
                refused = self.run_block(marker, **self.paths)
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn(f"{self.checkout} sets core.worktree", refused.stderr)
                self.assertFalse(self.new.exists(), "nothing is moved")
                self.assertEqual(self.held(self.checkout), self.before)

    def test_linked_repository_directory_is_refused(self) -> None:
        parent = self.new.parent
        self.new.rmdir()
        parent.rmdir()
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        parent.symlink_to(elsewhere, target_is_directory=True)
        for marker in (_MOVE, _COPY):
            with self.subTest(marker=marker):
                refused = self.run_block(marker, **self.paths)
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn(f"{parent} {_LINKED}", refused.stderr)
                self.assertEqual(list(elsewhere.iterdir()), [], "nothing is moved through the link")
                self.assertEqual(self.held(self.checkout), self.before)
