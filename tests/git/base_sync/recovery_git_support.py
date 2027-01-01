# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A real repository left mid-rebase for the crash-recovery owners to finish.

The recovery reads its facts through hardened git argv -- a fetch refspec, a
`rev-parse` of a remote-tracking ref, an ahead/behind count, a porcelain dirty
scan -- and a subprocess double would let a wrong ref or a wrong refspec pass
unnoticed. These fixtures therefore build an actual bare remote and clone and
stub only the two network hops, so the branch state each scenario asserts on
is the one git itself computed.

Two shapes. The plain one leaves a commit on top of the anchor -- the
ahead-only shape the divergence counts alone would reissue a push on. The
other is the shape a real `git rebase` leaves, which those counts read as
divergence, so the builder here can replay the branch onto an advanced base
instead, and ``vouched_replay_git_support`` recovers over it on the record
the attempt left.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest import mock

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport
from tests.git.base_sync import recovery_entry_support as _recovery_entry
from tests.support.checkout_identity import stated_identity
from tests.support.fakes import (
    FakeGitHubClient,
    FakePR,
    FakePRRef,
    make_issue,
)
from tests.support.git import run_git
from tests.support.git_sandbox import LocalTransport, seeded_remote
from tests.workflow.auto_rebase import gate_reads_support as _gate_reads_support

ISSUE = 7

PR_NUMBER = 42

SLUG = "acme/widget"

BASE_BRANCH = "main"

BRANCH = "orchestrator/acme__widget/issue-7"

REMOTE_NAME = "origin"

LABEL = "in_review"

VALIDATING = "workflow:validating"

PUSH = "push"

CHECKOUT = "checkout"

REV_PARSE = "rev-parse"

HEAD_REF = "HEAD"

BRANCH_REF = f"refs/heads/{BRANCH}"

AUTHED_FETCH = "_authed_fetch"

PUSH_BRANCH = "_push_branch"

FEATURE_FILE = "feature.py"

# The path the base advance the branch is replayed over writes, chosen so the
# replay is clean and the contribution it leaves is unchanged.
SIBLING_FILE = "sibling.py"

SCRATCH_FILE = "scratch.txt"

PARK_PUSH_FAILED = "auto_base_rebase_push_failed"

PARK_DIRTY = "auto_base_rebase_dirty"

KEY_AWAITING_HUMAN = "awaiting_human"

KEY_PARK_REASON = "park_reason"

KEY_PENDING_PUSH_SHA = "pending_auto_base_rebase_push_sha"

EVENT_FIELD = "event"

METHOD_FIELD = "method"

REBASED_EVENT = "base_rebased"

# The owner that resolves an issue's checkout path, which every reading the
# workflow takes of the checkout by path goes through.
_WORKTREE_PATH = "orchestrator.git.worktrees.paths._worktree_path"


def commit(worktree: Path, filename: str, body: str, message: str) -> str:
    """Commit `body` into `filename` and return the resulting HEAD SHA."""
    (worktree / filename).write_text(body)
    run_git("add", ".", cwd=worktree)
    run_git("commit", "-m", message, cwd=worktree)
    return head_sha(worktree)


def head_sha(cwd: Path, ref: str = HEAD_REF) -> str:
    """Resolve `ref` in `cwd` -- a worktree or the bare remote itself."""
    return run_git(REV_PARSE, ref, cwd=cwd).strip()


class _RecoveryRepositoryBuilder:
    """Seed the remote, the clone, and the head an interrupted rebase left."""

    def __init__(self, fixture, *, replays: bool) -> None:
        self._fixture = fixture
        self._replays = replays

    def prepare(self) -> None:
        fixture = self._fixture
        remote, work = seeded_remote(fixture.tmpdir)
        fixture.remote = remote
        fixture.work = work
        self._seed_branch()
        self._rewrite_head()
        self._seed_issue()

    def _seed_branch(self) -> None:
        fixture = self._fixture
        # The base the anchor's own contribution is read over, which is what
        # an adjudication of that commit would have been measured against.
        fixture.accepted_base = head_sha(fixture.work)
        run_git(CHECKOUT, "-b", BRANCH, cwd=fixture.work)
        fixture.anchor = commit(
            fixture.work, FEATURE_FILE, "feature\n", "feat: add feature",
        )
        run_git(PUSH, REMOTE_NAME, BRANCH, cwd=fixture.work)

    def _rewrite_head(self) -> None:
        """Leave HEAD where an interrupted rebase left it.

        Where the fixture REPLAYS, a real `git rebase`, because the shape it
        produces is the one the vouched route has to classify and no shorthand
        has it: replaying the branch onto the advanced base makes the commit
        the remote still carries an object no local history contains, so git
        counts this branch as BEHIND its own pull request as well as ahead of
        it. Otherwise a commit on top of the anchor, which leaves the remote
        an ancestor -- the ahead-only shape the running route pushes on.
        """
        fixture = self._fixture
        if not self._replays:
            fixture.recovered = commit(
                fixture.work,
                FEATURE_FILE,
                "feature rebased\n",
                "feat: rebased onto the advanced base",
            )
            return
        self._advance_base()
        run_git("rebase", f"{REMOTE_NAME}/{BASE_BRANCH}", cwd=fixture.work)
        fixture.recovered = head_sha(fixture.work)

    def _advance_base(self) -> None:
        """Land a commit on the base branch, the way a sibling PR merge does."""
        fixture = self._fixture
        run_git(CHECKOUT, BASE_BRANCH, cwd=fixture.work)
        fixture.replayed_base = commit(
            fixture.work, SIBLING_FILE, "sibling\n", "feat: sibling landed",
        )
        run_git(PUSH, REMOTE_NAME, BASE_BRANCH, cwd=fixture.work)
        run_git(CHECKOUT, BRANCH, cwd=fixture.work)

    def _seed_issue(self) -> None:
        fixture = self._fixture
        fixture.spec = _config_models.RepoSpec(
            slug=SLUG,
            target_root=fixture.work,
            base_branch=BASE_BRANCH,
        )
        fixture.gh = FakeGitHubClient()
        fixture.issue = make_issue(ISSUE, label=LABEL)
        fixture.gh.add_issue(fixture.issue)
        # The whole record an interrupted attempt leaves: the head its
        # force-push is leased against, the replay it produced, and the
        # publication it produced that replay for. The last two are what prove
        # the divergent checkout in front of the vouched route is that
        # attempt's own work, made against the pull request it still names.
        fixture.gh.seed_state(
            ISSUE,
            pr_number=PR_NUMBER,
            branch=BRANCH,
            pending_auto_base_rebase_push_sha=fixture.anchor,
            pending_auto_base_rebase_rewrite_sha=fixture.recovered,
            pending_auto_base_rebase_rewrite_pr=PR_NUMBER,
            pending_auto_base_rebase_rewrite_stage=LABEL,
        )
        # Standing on the head this recovery leases its push against, which
        # is the commit the interrupted rebase left the remote on: the size
        # gate compares the two readings of that one fact and refuses a call
        # whose publication moved out from under it.
        fixture.gh.add_pr(FakePR(
            number=PR_NUMBER,
            head_branch=BRANCH,
            head=FakePRRef(sha=fixture.anchor),
        ))
        # The recovered head is measured before it is pushed, and this
        # fixture has no token to read a remote base with -- the reading gets
        # its ordinary answers so the test stays about the git side of the
        # recovery.
        _gate_reads_support._gate_base_reads(fixture)


class RecoveryGitFixtureMixin:
    """An issue whose rebase finished locally but never reached the remote."""

    # Whether the interrupted rebase really replayed the branch onto an
    # advanced base, rather than leaving a commit on top of the anchor.
    replays = False

    def setUp(self) -> None:
        self.tmpdir = Path(
            self.enterContext(
                tempfile.TemporaryDirectory(
                    prefix="orch-base-sync-recovery-",
                    ignore_cleanup_errors=True,
                ),
            ),
        )
        _RecoveryRepositoryBuilder(self, replays=self.replays).prepare()
        self.push = LocalTransport()
        self.enterContext(
            mock.patch.object(branch_transport, AUTHED_FETCH, self.push.fetch_refspec),
        )
        self.enterContext(
            mock.patch.object(branch_transport, PUSH_BRANCH, self.push.push),
        )
        # A retry publishes the candidate read against the remote's own answer
        # for its branch, so that reading goes to the bare remote as well.
        _gate_reads_support._remote_on_disk(self, SLUG, self.remote)
        # The checkout the recovery is handed is the one the issue's path
        # resolves to, as the refresh that walks it would have found it, so a
        # reading the workflow takes of it by that path reads this clone.
        resolved = mock.patch(_WORKTREE_PATH, lambda _spec, _issue: self.work)
        self.enterContext(resolved)
        stated_identity(self)

    def recover(self, label: str = LABEL) -> bool:
        """Run the recovery the way the workflow's coordinator enters it; whether it owned the tick.

        The attempt record is read off the comment, since a landed head is
        finished only where that record vouches for it.
        """
        return not _recovery_entry.resumed(self, label).should_continue

    def publish_recovered_head(self) -> None:
        """Land the rewritten head the way the interrupted push would have.

        Forced, because that is what the push it stands in for is: a replay is
        not a fast-forward of the commit it replaced, so the branch the rebase
        rewrote can only reach the remote over the top of it.
        """
        run_git(
            PUSH, "--force", REMOTE_NAME, f"{HEAD_REF}:{BRANCH_REF}",
            cwd=self.work,
        )
        self._rewind_tracking_ref()

    def advance_remote_out_of_band(self) -> str:
        """Land a commit on the PR branch from outside this worktree."""
        other = self.tmpdir / "other"
        run_git(
            "clone", "--branch", BRANCH, str(self.remote), str(other),
            cwd=self.tmpdir,
        )
        pushed = commit(other, "hotfix.py", "hotfix\n", "fix: out of band")
        run_git(PUSH, REMOTE_NAME, BRANCH, cwd=other)
        self._rewind_tracking_ref()
        return pushed

    def is_clean(self) -> bool:
        """Whether git sees no modified or untracked paths in the worktree."""
        return not run_git("status", "--porcelain", cwd=self.work).strip()

    def rebase_events(self) -> list[dict]:
        """The `base_rebased` audit records the recovery emitted."""
        return [
            event
            for event in self.gh.recorded_events
            if event.get(EVENT_FIELD) == REBASED_EVENT
        ]

    def _rewind_tracking_ref(self) -> None:
        """Point the tracking ref back at the anchor the crash pinned.

        A push from another clone leaves this worktree's
        `refs/remotes/origin/<branch>` untouched in production; rewinding it
        here is what makes the recovery's own fetch the only thing that can
        discover the current remote head.
        """
        run_git(
            "update-ref",
            f"refs/remotes/{REMOTE_NAME}/{BRANCH}",
            self.anchor,
            cwd=self.work,
        )
