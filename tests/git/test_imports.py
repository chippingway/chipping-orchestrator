# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Owner-identity and retired-module checks for the git package."""

from __future__ import annotations

import unittest
from importlib.util import find_spec

from orchestrator.git import (
    branch_transport,
    commands,
    credentials,
    locks,
    ref_discovery,
    ref_transport,
    streaming,
)

# The module the two transports were split out of, retired rather than left
# behind as a facade over them. The flat spellings beside the package are the
# tree-wide layout check's to refuse; this one sits inside it.
_RETIRED_TRANSPORT = "orchestrator.git.authentication"

# The one remote read both transports answer a lease with, named once because
# the binding assertion below reads it on both sides.
_REF_READ = "_remote_ref_read"

# The hardened runner that assembles nothing, named once because the binding
# assertion below reads it on both sides.
_STREAMED_RUNNER = "_git_hardened_streamed"

# The two names the namespace listing is spelled as: the entry point every
# caller of it takes, and the session-bound read under that entry point.
_REF_LISTING_NAMES = ("_remote_ref_listing", "_remote_ref_names")

# The hardening every hardened call is spawned under: the argv prefix and the
# environment assembler. Both stay definitions of the command owner, since the
# streamed runner beside it reads them rather than restating them.
_HARDENING_POLICY_NAMES = ("_HARDENED_GIT_PREFIX", "_hardened_env")

# The plumbing no caller outside the package reaches for, paired with the owner
# that defines it: the no-prompt environment every git call is spawned with and
# the whole per-target-root lock surface. Naming them keeps each owner's own
# definitions asserted rather than assumed.
_OWNER_DEFINED = (
    ("_GIT_NO_PROMPT_ENV", commands),
    ("_TARGET_ROOT_LOCKS", locks),
    ("_TARGET_ROOT_LOCKS_LOCK", locks),
    ("_target_root_lock", locks),
)

# What the credential owner defines and every token-bearing caller only
# spends: the record such a call is built from, the session that yields one,
# the per-repository lookup behind it, and the admission every such call enters
# with the refusal it yields in place of a session.
_CREDENTIAL_NAMES = (
    "_GitAuthSession",
    "_git_auth_session",
    "_resolved_git_token",
    "_TokenOperation",
    "_TransportRefusal",
)


class PackageSurfaceTest(unittest.TestCase):
    """The unpublished names stay owner-only."""

    def test_unpublished_names_stay_owner_only(self) -> None:
        # The workflow slice is a deliberate surface rather than the whole
        # package: these names have no second import site at all, so the
        # environment every git call is spawned with and the lock the worktree
        # mutations serialize under stay reachable only where they are defined.
        for owner_name, owner in _OWNER_DEFINED:
            with self.subTest(name=owner_name):
                self.assertIn(owner_name, owner.__dict__)


class OwnerImportSiteTest(unittest.TestCase):
    """No surface over these owners sits beside them."""

    def test_credential_names_have_one_binding(self) -> None:
        # Every module that spends a session reaches these through the owner
        # rather than importing them by name. A second binding on any of them
        # would be a patch target that reads as the right one and intercepts
        # nothing, since the session a call actually opens would still be the
        # owner's.
        for credential_name in _CREDENTIAL_NAMES:
            for spender in (branch_transport, ref_discovery, ref_transport):
                with self.subTest(name=credential_name, owner=spender):
                    self.assertIn(credential_name, credentials.__dict__)
                    self.assertNotIn(credential_name, spender.__dict__)

    def test_the_remote_read_has_one_binding(self) -> None:
        # A branch tip and a whole refname are the same `ls-remote`, so the
        # branch transport spends the ref owner's read rather than keeping one
        # of its own. A copy beside the caller would be the patch target a test
        # aims at while the read a push actually takes stayed the owner's.
        self.assertIn(_REF_READ, ref_transport.__dict__)
        self.assertNotIn(_REF_READ, branch_transport.__dict__)

    def test_the_namespace_listing_has_one_binding(self) -> None:
        # Nothing is pinned to what a pattern listing says, so it answers on an
        # owner of its own rather than beside the reads a write is leased to.
        # Neither name is re-exported back onto the transport: a copy there
        # would be the patch target a discovery test aims at while the listing
        # a maintenance pass actually takes stayed the owner's.
        for listing_name in _REF_LISTING_NAMES:
            with self.subTest(name=listing_name):
                self.assertIn(listing_name, ref_discovery.__dict__)
                self.assertNotIn(listing_name, ref_transport.__dict__)

    def test_the_streamed_spawn_shares_the_hardening(self) -> None:
        # The streamed form answers on an owner of its own, and takes the argv
        # prefix and the environment off the command owner rather than binding
        # either name beside itself. A copy here would be free to lose a
        # protection the runners in `commands` keep, with every call site
        # still reading right.
        self.assertIn(_STREAMED_RUNNER, streaming.__dict__)
        self.assertNotIn(_STREAMED_RUNNER, commands.__dict__)
        for policy_name in _HARDENING_POLICY_NAMES:
            with self.subTest(name=policy_name):
                self.assertIn(policy_name, commands.__dict__)
                self.assertNotIn(policy_name, streaming.__dict__)

    def test_the_retired_transport_does_not_resolve(self) -> None:
        # Anything importable at this path would be a facade over the two
        # transports split out of it -- free to drift from either owner
        # silently and invisible to a patch aimed at one. Resolving the spec
        # rather than stat-ing one path catches a copy planted anywhere the
        # interpreter would find it.
        self.assertIsNone(find_spec(_RETIRED_TRANSPORT))


if __name__ == "__main__":
    unittest.main()
