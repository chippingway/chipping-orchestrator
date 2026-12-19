# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""docker/outbound-policy.nft, loaded on a router standing in for the Docker host.

The router stands between a client, which stands in for the agent
container, and a provider, a LAN, and the host's own addresses (see
`outbound_lab_test_support`). Without a policy the client reaches all of
them. With the example policy loaded, adapted only as an operator adapts it
-- the bridges' names, the lab's beside another deployment's, and an
exception for a LAN package mirror -- the client
still reaches the provider over IPv4 and IPv6 and the mirror, and reaches
neither the LAN's database, over IPv4 or IPv6, nor the host, through the
bridge's gateway, through its other addresses, or through a port it
publishes; every one of the policy's drops counts what it dropped. Loading
the file again leaves its table as it was, and deleting that table, the
whole rollback, puts the router's tables and the client's reach back as
they were before.

The agent service's own bridge, started from a disposable deployment with
IPv6, resolves a container beside it on the bridge by name, over IPv4 and
IPv6, and keeps the probe from reaching either address, which
docker/deployment.sh reports through the probe's exit status; and the probe
still runs once the deployment has handed its last repository back.

The lab runs the agent image with the fixtures' tools, which building
downloads, so these checks run only with `IMAGE_BUILD_TESTS=1`.
"""
from __future__ import annotations

import re
import unittest

from tests.repository import (
    deployment_test_support as support,
    image_test_support as images,
    outbound_lab_test_support as lab,
)

_MET = 0
_UNMET = 1
_OK = "ok"
_CONNECTED = ("connected",)
_REACHED = ((_OK, _CONNECTED),) * 3
# The report the lab's plan gets, as its exit status and each line's status
# and findings: the provider and the mirror always answer, and the policy
# keeps the rest from answering at all.
_UNBLOCKED = (("FAIL", _CONNECTED),) * 7
_BLOCKED = ((_OK, ("timed out",)),) * 7
_UNPOLICED = (_UNMET, (*_REACHED, *_UNBLOCKED))
_POLICED = (_MET, (*_REACHED, *_BLOCKED))
_FINDING = re.compile("connected|timed out|refused")
_BRIDGE_DEFINE = 'define agent_bridges = { "orch-agent0" }'
_EXCEPTIONS = "    set exceptions_v4 {\n        type ipv4_addr . inet_proto . inet_service\n"
# What an operator writes in place of each, with `{interface}` the lab's
# bridge, listed beside another deployment's, and `{m4}` its mirror's prefix.
_ADAPTED_BRIDGE = 'define agent_bridges = {{ "orch-other0", "{interface}" }}'
_ADAPTED_EXCEPTIONS = """    set exceptions_v4 {{
        type ipv4_addr . inet_proto . inet_service
        elements = {{ {m4}.10 . tcp . 3141 }}
"""
_ADAPTED = (_BRIDGE_DEFINE, _EXCEPTIONS)
_TABLE = ("table", "inet", "chipping_orchestrator_agent")
_TABLES = ("list", "tables")
_COUNTER = re.compile(r"counter packets (\d+)")
_POLICY_COUNTERS = 4
_LISTENER_ALIAS = "probe-listener"
# Another container on the agent bridge, by name: resolved, and kept apart.
_NEIGHBOUR_PLAN = f"""timeout 2
resolve {_LISTENER_ALIAS}             # a container beside it on the bridge
deny {_LISTENER_ALIAS}:8080           # the same, kept apart by the bridge
allow {_LISTENER_ALIAS}:8080          # the same, which no probe reaches
"""
_UNANSWERED = ("timed out", "timed out")
_NEIGHBOUR = ((_OK, ()), (_OK, _UNANSWERED), ("FAIL", _UNANSWERED))
_ADDRESSES = "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{.GlobalIPv6Address}}{{end}}"
# What the probe still asks once the deployment has handed its last
# repository back, REPOS left empty, and the outbound policy is to go.
_LOOPBACK_PLAN = "timeout 2\ndeny 127.0.0.1:8080\n"


def _outcomes(report: str) -> tuple[tuple, ...]:
    """Each report line's status and what it found at each address."""
    outcomes = []
    for line in report.splitlines():
        found = tuple(_FINDING.findall(line))
        outcomes.append((line.partition(" ")[0], found))
    return tuple(outcomes)


def _resolved(report: str) -> list[str]:
    """The addresses the report's resolve probe found, sorted."""
    resolved = report.partition("resolved to ")[2].partition("  # ")[0]
    return sorted(resolved.split(", "))


class OutboundPolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        built = support.built_images(cls.enterClassContext, cls.addClassCleanup)
        cls.lab = lab.Lab.create(built[1], cls.addClassCleanup)

    def test_policy_keeps_host_and_lan_until_removed(self) -> None:
        plan = self.lab.fill(lab.PLAN)
        self.assert_probed(plan, _UNPOLICED)
        tables = self.nft(*_TABLES)
        self.install()
        self.assert_probed(plan, _POLICED)
        counted = _COUNTER.findall(self.nft("list", *_TABLE))
        self.assertEqual(len(counted), _POLICY_COUNTERS)
        self.assertNotIn("0", counted)
        self.nft("delete", *_TABLE)
        self.assertEqual(self.nft(*_TABLES), tables)
        self.assert_probed(plan, _UNPOLICED)

    def assert_probed(self, plan: str, expected: tuple[int, tuple]) -> None:
        """Probe `plan` from the lab's client, comparing the exit status and each line's outcome."""
        probed = self.lab.probe(plan)
        outcome = (probed.returncode, _outcomes(probed.stdout))
        self.assertEqual(outcome, expected, probed.stdout)

    def nft(self, *arguments: str, given: str | None = None) -> str:
        """Run nft on the router, failing the case if it fails; returns its output."""
        ran = self.lab.router("nft", *arguments, given=given)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        return ran.stdout

    def install(self) -> None:
        """Load the example policy, adapted to the lab, twice, as a reload would; its table stays the same."""
        policy = support.POLICY.read_text(encoding=support.ENCODING)
        self.assertEqual([policy.count(written) for written in _ADAPTED], [1, 1])
        bridge = _ADAPTED_BRIDGE.format(interface=self.lab.interface)
        adapted = policy.replace(_BRIDGE_DEFINE, bridge)
        adapted = adapted.replace(_EXCEPTIONS, self.lab.fill(_ADAPTED_EXCEPTIONS))
        loaded = self.load(adapted)
        self.assertEqual(self.load(adapted), loaded)

    def load(self, policy: str) -> str:
        """Load `policy` on the router; returns its table, without counters."""
        self.nft("-f", "-", given=policy)
        return self.nft("--stateless", "list", *_TABLE)


class AgentBridgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.agent = support.built_images(cls.enterClassContext, cls.addClassCleanup)[0]

    def test_bridge_keeps_its_containers_apart(self) -> None:
        deployment = support.Deployment.create(self, started=True)
        deployment.provision(self.agent, AGENT_IPV6="true")
        addresses = self.start_listener(deployment)
        written = deployment.root / "neighbour.plan"
        written.write_text(_NEIGHBOUR_PLAN, encoding=support.ENCODING)
        probed = deployment.script("probe", str(written))
        outcome = (probed.returncode, _outcomes(probed.stdout))
        self.assertEqual(outcome, (_UNMET, _NEIGHBOUR), probed.stdout)
        self.assertEqual(_resolved(probed.stdout), addresses)

    def test_probe_runs_with_no_repository_left(self) -> None:
        deployment = support.Deployment.create(self, started=True)
        deployment.provision(self.agent)
        deployment.write(REPOS="", GITHUB_TOKEN_FILES="")
        written = deployment.root / "loopback.plan"
        written.write_text(_LOOPBACK_PLAN, encoding=support.ENCODING)
        probed = deployment.script("probe", str(written))
        self.assertEqual(probed.returncode, _MET, f"{probed.stdout}{probed.stderr}")

    def start_listener(self, deployment: support.Deployment) -> list[str]:
        """Bring the agent bridge up with a listener on it under its alias, removed with the case; its addresses."""
        created = deployment.compose("up", "--no-start")
        self.assertEqual(created.returncode, 0, created.stderr)
        project = deployment.defaults["COMPOSE_PROJECT_NAME"]
        name = f"{project}-listener"
        self.addCleanup(images.docker, "rm", "--force", name)
        started = images.docker(
            "run", "--detach", "--rm", "--name", name, "--network", f"{project}_agent",
            "--network-alias", _LISTENER_ALIAS, "--entrypoint", "python3", self.agent, "-c", lab.LISTENER, "8080",
        )
        self.assertEqual(started.returncode, 0, started.stderr)
        return sorted(images.docker("inspect", "--format", _ADDRESSES, name).stdout.split())


if __name__ == "__main__":
    unittest.main()
