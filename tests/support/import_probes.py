# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One clean-interpreter import per target, read back by every guard that asks.

A package guard asks several things about the same import. Whether the module
loads at all in an interpreter no earlier import has populated, which is the
only place a cycle between two owners shows up: a suite that has already
imported half a tree resolves the other half off what the first half left
behind. Whether it asked for an optional dependency on the way. And what that
load planted in `sys.modules`, which is what a layering or import-cost
assertion is read off. The answers come out of the same run, so one recording
carries the return code, the standard error, the refused imports, and the
planted set rather than a subprocess being spent per question.

That run refuses the optional page dependencies. A module that asks for
neither never has the refusal answer it, so its import is the one a plain
interpreter makes, and the finder that refuses them loads nothing of its own.
A refused root is never planted, though: a guard asking whether one was
reached reads the refused imports, since the planted set is clean of it
whatever the module did.

The recording is cached per target for the rest of the process, because a
clean interpreter's answer for a module cannot vary inside a run and a guard
sweeping a tree asks after most of its modules several times. The processes of
a parallel run share it too (`tests/support/probe_recordings.py`). It answers
for this interpreter importing the named target and nothing else. A probe that
stages two imports in an order, or runs under an environment or a launch form
of its own, asks a different question and keeps its own script.

A sweep over a whole tree launches its interpreters side by side. Each is still
a process of its own importing one target, so running several at once changes
nothing any of them sees -- only how long the sweep waits for the last.
"""
from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cache
from textwrap import indent
from types import MappingProxyType

from tests.support.probe_recordings import recorded

# The package under test, which is the prefix a layering or cost assertion
# reads the planted set against.
_ORCHESTRATOR = "orchestrator"

# What reading the agent backend names plants: their owner in the config-free
# settings package and its marker. The configuration and the usage parsers both
# read them, so a guard that lets a module pay for either lets it pay for
# these, named exactly, and no other settings owner rides along unnoticed.
BACKEND_NAMES = frozenset((
    f"{_ORCHESTRATOR}.settings",
    f"{_ORCHESTRATOR}.settings.agent_backends",
))

# What importing `orchestrator.config` plants outside its own package: the two
# service owners it reads the install facts from -- whether a directory is a
# git checkout, and the installed layout -- and their marker package, and the
# agent backend names its agent specs are checked against. A guard that lets a
# module pay for the configuration lets it pay for these with it, named
# exactly, so no other service or settings owner rides along unnoticed.
CONFIGURATION_READS = frozenset((
    f"{_ORCHESTRATOR}.service",
    f"{_ORCHESTRATOR}.service.checkouts",
    f"{_ORCHESTRATOR}.service.paths",
    *BACKEND_NAMES,
))

# How many interpreters a sweep keeps running at once: one per processor, since
# each spends its time importing rather than waiting.
_SIDE_BY_SIDE = os.cpu_count() or 1

# The page packages of the optional `dashboard` dependency group, which the
# default install lacks. Refusing them is what keeps a recording honest on a
# machine that installed the group: a module-scope import is refused there too,
# and recorded even where the module swallows the refusal.
_OPTIONAL_ROOTS = ("plotly", "streamlit")

# The finder subclasses nothing, because `importlib.abc` and what it loads
# would then be in place before the import under test. The refused imports are
# reported whether or not that import failed, the planted set only when it did
# not. `sys.modules` is reported in full rather than narrowed to one prefix: an
# entrypoint guard holds a launch path to its own chain *and* to the optional
# dependency group it must not cost, and a driver is a third-party root.
#
# The report goes out on a descriptor of its own. The one the import under test
# prints to is pointed at the standard error first, since a line it wrote would
# otherwise be read back as part of the report. `os.fdopen` would load `io`,
# where the builtin loads nothing.
_PROBE_SCRIPT = """
import os
import sys

_REPORT = open(os.dup(1), 'w')
os.dup2(2, 1)
_REFUSED_ROOTS = {refused}
_ATTEMPTED = []


class _RefusingFinder:

    def find_spec(self, fullname, path=None, target=None):
        if fullname.partition('.')[0] in _REFUSED_ROOTS:
            _ATTEMPTED.append(fullname)
            raise ImportError(fullname)
        return None


sys.meta_path.insert(0, _RefusingFinder())
try:
{importer}
finally:
    print(*_ATTEMPTED, file=_REPORT, flush=True)
print(*sorted(sys.modules), file=_REPORT, flush=True)
"""


@dataclass(frozen=True)
class ImportProbe:
    """What one clean interpreter reported for a single import.

    `refused` names every refused import that was attempted, in order, and
    `modules` is empty when the import failed. `stderr` also carries whatever
    the import printed.
    """

    returncode: int
    stderr: str
    refused: tuple[str, ...]
    modules: frozenset[str]

    @classmethod
    def read(cls, written: Mapping[str, object]) -> ImportProbe:
        """The recording whose `written` form this is."""
        return cls(
            returncode=written["returncode"],
            stderr=written["stderr"],
            refused=tuple(written["refused"]),
            modules=frozenset(written["modules"]),
        )

    @property
    def written(self) -> Mapping[str, object]:
        """This recording as the JSON the processes of a parallel run hand each other."""
        return {
            "returncode": self.returncode,
            "stderr": self.stderr,
            "refused": list(self.refused),
            "modules": sorted(self.modules),
        }

    @property
    def orchestrator_modules(self) -> frozenset[str]:
        """The planted modules that belong to the package under test."""
        return self.planted_under(_ORCHESTRATOR)

    def planted_under(self, root: str) -> frozenset[str]:
        """The planted modules that are `root` or sit beneath it."""
        return frozenset(
            name for name in self.modules
            if name == root or name.startswith(f"{root}.")
        )


def run_refusing(refused: tuple[str, ...], importer: str) -> ImportProbe:
    """Run `importer` in a fresh interpreter that refuses the `refused` roots.

    An import that fails is recorded rather than raised on, so the guard
    asking whether the module imports standalone is the one that reports the
    traceback -- and reports it as a failed assertion against the module it
    named, instead of as an error raised out of a helper.
    """
    script = _PROBE_SCRIPT.format(
        refused=refused, importer=indent(importer, "    "),
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    attempted, _, planted = completed.stdout.partition("\n")
    return ImportProbe(
        returncode=completed.returncode,
        stderr=completed.stderr,
        refused=tuple(attempted.split()),
        modules=frozenset(planted.split()),
    )


@cache
def probe_import(module: str) -> ImportProbe:
    """Import `module` alone with the optional page dependencies refused."""
    return ImportProbe.read(recorded(
        module, lambda: run_refusing(_OPTIONAL_ROOTS, f"import {module}").written,
    ))


def side_by_side[Answer](
    launch: Callable[[str], Answer], targets: Iterable[str],
) -> Mapping[str, Answer]:
    """Answer `launch` for every target, several targets at a time.

    `launch` starts the interpreter for one target and waits for it, so the
    threads here only wait: each target still gets a process of its own.
    """
    ordered = tuple(targets)
    with ThreadPoolExecutor(max_workers=_SIDE_BY_SIDE) as pool:
        answers = pool.map(launch, ordered)
        return MappingProxyType(dict(zip(ordered, answers, strict=True)))
