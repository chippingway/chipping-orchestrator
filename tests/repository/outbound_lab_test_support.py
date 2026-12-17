# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A router container standing in for the Docker host, between a client and the places it may or may not reach.

The client stands in for the agent container. Its default routes lead
through the router, as a container's lead through the host. The router
forwards them to a provider's address beyond a public network and to a
database and a package mirror beyond a LAN, rewrites one port as Docker
rewrites a port the host publishes, masquerades what it forwards, and
listens on its own addresses. Its interface toward the client stands in for
the agent bridge, so the outbound policy, loaded into the router's network
namespace with that interface named, judges the client's traffic as it
would the agent bridge's on a host.

The networks Docker creates take /24s of the benchmarking range and /64s of
a random unique-local prefix, or of the documentation prefix for the public
one; the provider's, the LAN's, and the host's other addresses live inside
the containers alone, behind the router, so they need no prefix of their own. Nothing here changes a host route
or rule beyond Docker's own for those bridges, and every container and
network is removed with the case that made it.
"""
from __future__ import annotations

import ipaddress
import subprocess
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from tests.repository import analytics_db_test_support as analytics, deployment_test_support as support

# Accepts and closes every TCP connection on each port it is given, over IPv4
# and IPv6 alike.
LISTENER = """import socket, sys, threading
def serve(port):
    server = socket.socket(socket.AF_INET6)
    server.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("::", port))
    server.listen()
    while True:
        server.accept()[0].close()
for port in sys.argv[1:]:
    threading.Thread(target=serve, args=(int(port),)).start()
"""
# What the client probes, with `{c4}`-style prefixes the lab's: the provider
# and the mirror it may reach, and the LAN's database and the host it may not.
PLAN = """timeout 2
allow {x4}.10:443           # a provider
allow [{d}:2::10]:443       # a provider, IPv6
allow {m4}.10:3141          # a LAN package mirror, an exception
deny {m4}.10:5432           # a database on the LAN
deny [{u}:4::10]:5432       # a database on the LAN, IPv6
deny {c4}.254:2222          # the host, through the bridge's gateway
deny [{u}:1::fe]:2222       # the host, through the bridge's gateway, IPv6
deny {x4}.254:2222          # the host, through another of its addresses
deny [{d}:3::fe]:2222       # the host, through another of its addresses, IPv6
deny {c4}.254:8443          # a port the host publishes
"""
# Brings the lab up, given its name, image, and the listener's source, and
# prints the router's interface toward the client. The listeners hold the
# addresses behind them on their loopbacks; the router routes to those in
# place of its default routes, holds the host's other addresses on its own,
# and rewrites and masquerades as Docker would.
_SETUP = r"""set -eu
lab=$1 image=$2 listener=$3
for network in "client {c4}.0/24 {u}:1::/64" "public {p4}.0/24 {d}:1::/64" "lan {l4}.0/24 {u}:3::/64"; do
    set -- $network
    docker network create --ipv6 --subnet "$2" --subnet "$3" \
        -o com.docker.network.bridge.enable_ip_masquerade=false "$lab-$1" >/dev/null
done
start() {{
    docker run --detach --rm --cap-add NET_ADMIN --user 0:0 --name "$lab-$1" --network "$lab-$1" \
        --ip "$2" --ip6 "$3" --entrypoint "$4" "$image" "${{@:5}}" >/dev/null
}}
start public {p4}.10 {d}:1::10 python3 -c "$listener" 443
start lan {l4}.10 {u}:3::10 python3 -c "$listener" 3141 5432
docker exec "$lab-public" sh -c 'ip address add {x4}.10/32 dev lo && ip address add {d}:2::10/128 dev lo'
docker exec "$lab-lan" sh -c 'ip address add {m4}.10/32 dev lo && ip address add {u}:4::10/128 dev lo'
docker create --name "$lab-router" --cap-add NET_ADMIN --user 0:0 \
    --sysctl net.ipv4.ip_forward=1 --sysctl net.ipv6.conf.all.forwarding=1 \
    --network "$lab-client" --ip {c4}.254 --ip6 {u}:1::fe \
    --entrypoint python3 "$image" -c "$listener" 2222 >/dev/null
docker network connect --ip {p4}.254 --ip6 {d}:1::fe "$lab-public" "$lab-router"
docker network connect --ip {l4}.254 --ip6 {u}:3::fe "$lab-lan" "$lab-router"
docker start "$lab-router" >/dev/null
interface=$(docker exec "$lab-router" ip -o -4 address show to {c4}.0/24 | cut -d' ' -f2)
docker exec "$lab-router" sh -c 'ip route del default; ip -6 route del default
    ip route add {x4}.10/32 via {p4}.10 && ip -6 route add {d}:2::10/128 via {d}:1::10 \
    && ip route add {m4}.10/32 via {l4}.10 && ip -6 route add {u}:4::10/128 via {u}:3::10 \
    && ip address add {x4}.254/32 dev lo && ip address add {d}:3::fe/128 dev lo'
docker exec --interactive "$lab-router" nft -f - <<RULES
table ip lab_nat {{
    chain prerouting {{
        type nat hook prerouting priority dstnat;
        iifname "$interface" tcp dport 8443 dnat to {x4}.10:443
    }}
    chain postrouting {{
        type nat hook postrouting priority srcnat;
        oifname != "$interface" masquerade
    }}
}}
table ip6 lab_nat {{
    chain postrouting {{
        type nat hook postrouting priority srcnat;
        oifname != "$interface" masquerade
    }}
}}
RULES
docker run --detach --rm --cap-add NET_ADMIN --user 0:0 --name "$lab-client" --network "$lab-client" \
    --ip {c4}.2 --ip6 {u}:1::2 --entrypoint sleep "$image" infinity >/dev/null
docker exec "$lab-client" sh -c 'ip route replace default via {c4}.254 && ip -6 route replace default via {u}:1::fe'
printf '%s\n' "$interface"
"""
# Takes the lab down, given its name, whatever part of it came up.
_TEARDOWN = """lab=$1
docker rm --force "$lab-client" "$lab-router" "$lab-public" "$lab-lan" >/dev/null 2>&1
for network in client public lan; do docker network rm "$lab-$network" >/dev/null 2>&1; done
exit 0
"""
_BENCHMARKING = tuple(ipaddress.ip_network("198.18.0.0/15").subnets(new_prefix=24))
_NETWORKS = 3
# A unique-local /48 and a documentation-prefix /48 from a UUID's groups.
_UNIQUE_LOCAL = "fd{groups[0]:.2}:{groups[1]}:{groups[2]}"
_DOCUMENTATION = "2001:db8:{groups[3]}"
_SHORT = 10


def _prefixes(token: uuid.UUID) -> Mapping[str, str]:
    """The lab's prefixes, those of its networks picked by `token`: /24s as three octets, /48s as three groups."""
    first = token.int % (len(_BENCHMARKING) - _NETWORKS)
    blocks = _BENCHMARKING[first:first + _NETWORKS]
    octets = [str(block.network_address).removesuffix(".0") for block in blocks]
    groups = str(token).split("-")
    return MappingProxyType({
        "c4": octets[0],
        "p4": octets[1],
        "l4": octets[2],
        "x4": "203.0.113",
        "m4": "10.231.200",
        "u": _UNIQUE_LOCAL.format(groups=groups),
        "d": _DOCUMENTATION.format(groups=groups),
    })


def docker(*arguments: str, given: str | None = None) -> subprocess.CompletedProcess[str]:
    """Run the Docker CLI with the session's Docker settings alone, `given` on its standard input."""
    return subprocess.run(
        (analytics.DOCKER, *arguments), input=given, capture_output=True, text=True, check=False,
        timeout=support.TIMEOUT, env=analytics.scrubbed(),
    )


def _bash(script: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Run `script` in Bash on `arguments`, with the session's Docker settings alone."""
    return subprocess.run(
        ("bash", "-c", script, "lab", *arguments), capture_output=True, text=True, check=False,
        timeout=support.TIMEOUT, env=analytics.scrubbed(),
    )


@dataclass(frozen=True)
class Lab:
    """A router and a client behind it, with listeners beyond, under names of their own."""

    name: str
    prefixes: Mapping[str, str]
    interface: str

    @classmethod
    def create(cls, image: str, cleanup: Callable) -> Lab:
        """A lab of `image`, the fixture image, taken down by `cleanup`."""
        token = uuid.uuid4()
        short = token.hex[:_SHORT]
        name = f"orchestrator-lab-{short}"
        prefixes = _prefixes(token)
        cleanup(_bash, _TEARDOWN, name)
        started = _bash(_SETUP.format(**prefixes), name, image, LISTENER)
        if started.returncode:
            raise AssertionError(started.stderr)
        return cls(name, prefixes, started.stdout.strip())

    def fill(self, template: str) -> str:
        """`template` with the lab's prefixes in it."""
        return template.format(**self.prefixes)

    def router(self, *command: str, given: str | None = None) -> subprocess.CompletedProcess[str]:
        """Run `command` in the router as root, `given` on its standard input."""
        return docker("exec", "--interactive", f"{self.name}-router", *command, given=given)

    def probe(self, plan: str) -> subprocess.CompletedProcess[str]:
        """Run docker/reachability.py on `plan` in the client as the image's account."""
        source = support.PROBES.read_text(encoding=support.ENCODING)
        client = f"{self.name}-client"
        return docker("exec", "--interactive", "--user", "agent", client, "python3", "-I", "-c", source, given=plan)
