# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""docker/reachability.py, run against listeners on this host's loopback.

The probes report each line of a plan in the plan's order, saying whether it
met its expectation and what it found, and exit 1 naming how many did not,
or 0 when every one did, over IPv4 and IPv6 and from a file or standard
input. A plan they cannot read they refuse with status 2 and the line at
fault, as they do an invocation they cannot use. They read the shipped
example plan, its commented probes included. Nothing here needs Docker; the
probes inside the agent service's network are exercised by
`test_outbound_policy` and `test_deployment_containment`.
"""
from __future__ import annotations

import re
import socket
import subprocess
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch

from tests.repository import deployment_test_support as support

_PROBE_TIMEOUT = 60
_MET = 0
_UNMET = 1
_UNREADABLE = 2
_OK = "ok"
_PORTS_V4 = ("open", "closed")
_PORTS_V6 = ("open6", "closed6")
# A plan whose probes go every way one can, with `{open}` a port that listens
# and `{closed}` one that does not, and the report it gets.
_MIXED = """timeout 2
allow 127.0.0.1:{open}          # listening
deny 127.0.0.1:{closed}         # closed
allow 127.0.0.1:{closed}        # closed, wrongly allowed
deny 127.0.0.1:{open}           # listening, wrongly denied
resolve localhost ipv4
allow localhost:{open} ipv4
deny unresolvable.invalid:443   # nowhere
"""
_MIXED_REPORT = (
    "ok   allow   127.0.0.1:{open}: connected to 127.0.0.1  # listening",
    "ok   deny    127.0.0.1:{closed}: 127.0.0.1 refused  # closed",
    "FAIL allow   127.0.0.1:{closed}: 127.0.0.1 refused  # closed, wrongly allowed",
    "FAIL deny    127.0.0.1:{open}: connected to 127.0.0.1  # listening, wrongly denied",
    "ok   resolve localhost ipv4: resolved to 127.0.0.1",
    "ok   allow   localhost:{open} ipv4: connected to 127.0.0.1",
)
_MIXED_SUMMARY = "reachability: 2 of 7 probes did not meet their expectation\n"
_UNRESOLVED = "ok   deny    unresolvable.invalid:443: not resolved: "
_MET_V4 = "allow 127.0.0.1:{open}\ndeny 127.0.0.1:{closed}\n"
_MET_V6 = "allow [::1]:{open6}\ndeny [::1]:{closed6}\n"
_NO_HOST_PORT = "is no HOST:PORT; write an IPv6 address in brackets"
_NO_LINE = "a line is resolve, allow, deny, or timeout and what it takes"
_NAMES_NO_PORT = "names no host and port"
_BAD_LINE_TWO = "timeout 1\nallow 127.0.0.1\n"
# Plans the probes cannot read, and what they say of each.
_UNREADABLE_PLANS = (
    (_BAD_LINE_TWO, f"plan line 2: 127.0.0.1 {_NO_HOST_PORT}"),
    ("deny ::1:22\n", f"plan line 1: ::1:22 {_NO_HOST_PORT}"),
    ("allow [::1:22\n", "plan line 1: [::1:22 is no [IPv6]:PORT"),
    ("allow [::1]22\n", "plan line 1: [::1]22 is no [IPv6]:PORT"),
    ("allow [127.0.0.1]:22\n", "plan line 1: 127.0.0.1 in brackets is no IPv6 address"),
    ("allow example.com:0\n", f"plan line 1: example.com:0 {_NAMES_NO_PORT}"),
    ("allow example.com:65536\n", f"plan line 1: example.com:65536 {_NAMES_NO_PORT}"),
    ("allow 127.0.0.1:22 ipv6\n", "plan line 1: 127.0.0.1 is no ipv6 address"),
    ("allow example.com:22 ipv5\n", "plan line 1: after example.com:22 comes only ipv4 or ipv6, not ipv5"),
    ("timeout 0\n", "plan line 1: a timeout is a positive number of seconds"),
    ("connect example.com:22\n", f"plan line 1: {_NO_LINE}"),
    ("resolve\n", f"plan line 1: {_NO_LINE}"),
    ("# a comment alone\n\ntimeout 3\n", "the plan names no probe"),
)
# Invocations the probes refuse with status 2: their arguments, their
# standard input, and what they say.
_INVOCATIONS = (
    ((), _BAD_LINE_TWO, f"reachability: plan line 2: 127.0.0.1 {_NO_HOST_PORT}\n"),
    (("one", "two"), "", "usage: reachability.py [PLAN]\n"),
    (("/nonexistent/plan",), "", "reachability: [Errno 2] No such file or directory: '/nonexistent/plan'\n"),
)
_COMMENTED_PROBE = re.compile("^# (?=(?:resolve|allow|deny) )", re.MULTILINE)
_EXAMPLE_ALLOWS = frozenset(("github.com", "api.github.com", "pypi.org"))


def _probes() -> ModuleType:
    """docker/reachability.py, loaded as a module of its own."""
    spec = spec_from_file_location("deployment_reachability", support.PROBES)
    module = module_from_spec(spec)
    # Dataclasses look their module up by name while the class body runs.
    with patch.dict(sys.modules, {spec.name: module}):
        spec.loader.exec_module(module)
    return module


def _refusal(probes: ModuleType, plan: str) -> str:
    """What the probes say of `plan` refusing it, or that they read it."""
    try:
        probes.parse(plan)
    except probes.PlanError as error:
        return str(error)
    return "read"


def _ports(case: unittest.TestCase, address: str, names: tuple[str, str]) -> dict:
    """A port listening on `address` for `case` and one nothing listens on, under `names`; none without `address`."""
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    sockets = [case.enterContext(socket.socket(family)) for _ in names]
    try:
        for bound in sockets:
            bound.bind((address, 0))
    except OSError:
        return {}
    sockets[0].listen()
    ports = [listening.getsockname()[1] for listening in sockets]
    sockets[1].close()
    return dict(zip(names, ports, strict=True))


def _probe(*arguments: str, given: str = "") -> subprocess.CompletedProcess[str]:
    """Run docker/reachability.py on `arguments`, `given` on its standard input."""
    command = (sys.executable, "-I", str(support.PROBES), *arguments)
    return subprocess.run(
        command, input=given, capture_output=True, text=True, check=False, timeout=_PROBE_TIMEOUT,
    )


def _hosts(probes: tuple, expectation: str) -> set[str]:
    """The hosts of `probes` with `expectation`."""
    return {probe.host for probe in probes if probe.expectation == expectation}


class ReachabilityPlanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.ports = _ports(self, "127.0.0.1", _PORTS_V4)
        if not self.ports:
            self.skipTest("the loopback interface takes no IPv4 listener")

    def test_report_says_how_each_probe_went(self) -> None:
        probed = _probe(given=self.filled(_MIXED))
        self.assertEqual(probed.returncode, _UNMET, probed.stderr)
        lines = probed.stdout.splitlines()
        expected = [self.filled(line) for line in _MIXED_REPORT]
        self.assertEqual(lines[:-1], expected)
        unresolved = lines[-1]
        self.assertTrue(unresolved.startswith(_UNRESOLVED), unresolved)
        self.assertEqual(probed.stderr, _MIXED_SUMMARY)

    def test_plan_met_everywhere_exits_zero(self) -> None:
        ports_v6 = _ports(self, "::1", _PORTS_V6)
        self.ports.update(ports_v6)
        plan = "".join((_MET_V4, _MET_V6) if ports_v6 else (_MET_V4,))
        written = Path(self.enterContext(TemporaryDirectory())) / "met.plan"
        written.write_text(self.filled(plan), encoding=support.ENCODING)
        probed = _probe(str(written))
        self.assertEqual((probed.returncode, probed.stderr), (_MET, ""))
        statuses = [line.split()[0] for line in probed.stdout.splitlines()]
        self.assertEqual(len(statuses), plan.count("\n"))
        self.assertEqual(set(statuses), {_OK})

    def test_unreadable_plans_are_refused_by_line(self) -> None:
        probes = _probes()
        for plan, said in _UNREADABLE_PLANS:
            with self.subTest(plan=plan):
                self.assertEqual(_refusal(probes, plan), said)

    def test_unusable_invocations_exit_two(self) -> None:
        for arguments, given, said in _INVOCATIONS:
            with self.subTest(arguments=arguments, given=given):
                probed = _probe(*arguments, given=given)
                outcome = (probed.returncode, probed.stdout, probed.stderr)
                self.assertEqual(outcome, (_UNREADABLE, "", said))

    def test_plan_example_reads(self) -> None:
        example = support.PLAN_EXAMPLE.read_text(encoding=support.ENCODING)
        probes = _probes()
        shipped = probes.parse(example).probes
        self.assertLessEqual(_EXAMPLE_ALLOWS, _hosts(shipped, "allow"))
        uncommented = probes.parse(_COMMENTED_PROBE.sub("", example)).probes
        self.assertGreater(len(uncommented), len(shipped))
        denied = _hosts(uncommented, "deny")
        self.assertTrue(any(":" in host for host in denied), denied)

    def filled(self, template: str) -> str:
        """`template` with the case's ports in it."""
        return template.format(**self.ports)


if __name__ == "__main__":
    unittest.main()
