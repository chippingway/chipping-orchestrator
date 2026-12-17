# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Probe what the container this runs in reaches, against a plan of what it should.

docker/deployment.sh probe runs this inside a one-off container of the agent
service, with the service's network, user, and limits, on the plan named in
the command; it reads the plan from the file its one argument names, or from
standard input without one. Each line of the plan is one probe:

    resolve NAME [ipv4|ipv6]      the container's resolver answers for NAME
    allow HOST:PORT [ipv4|ipv6]   a TCP connection to HOST on PORT succeeds
    deny HOST:PORT [ipv4|ipv6]    no TCP connection to any address of HOST on PORT succeeds
    timeout SECONDS               how long each connection may take, 5 by default

HOST is a name, an IPv4 address, or an IPv6 address in brackets; a family word
limits a name to that family's addresses. `#` starts a comment, which on a
probe's line becomes the probe's label in the report.

A deny probe is met when nothing answers the connection: it times out, is
refused, or finds no route. A refusal also comes from a host that received
the packet and has nothing listening there, so only a deny probe aimed at a
port something listens on shows a policy in effect. Every probe runs at once;
the report lists them in the plan's order, and the exit status is 0 when every
probe met its expectation, 1 when any did not, and 2 for a plan this cannot
read. It reads only the plan and sends nothing but name lookups and TCP
handshakes, each closed once it is answered.
"""
from __future__ import annotations

import ipaddress
import socket
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

_FAMILIES = {"ipv4": socket.AF_INET, "ipv6": socket.AF_INET6}
_CONNECTIONS = ("allow", "deny")
_RESOLVE = "resolve"
_TIMEOUT = "timeout"
_DEFAULT_TIMEOUT = 5.0
_MAX_PORT = 65535
_MAX_WORKERS = 32
_MET = 0
_UNMET = 1
_UNREADABLE = 2
_USAGE = "usage: reachability.py [PLAN]"


class PlanError(ValueError):
    """A plan line this cannot read, named by its number."""


@dataclass(frozen=True)
class Probe:
    """One expectation of the plan, with the words it was written in."""

    expectation: str
    host: str
    port: int
    family: int
    written: str
    label: str


@dataclass(frozen=True)
class Plan:
    timeout: float
    probes: tuple[Probe, ...]


def _endpoint(target: str) -> tuple[str, int]:
    """HOST and PORT of `HOST:PORT`, the host unbracketed."""
    if target.startswith("["):
        host, closed, rest = target[1:].partition("]")
        port = rest.removeprefix(":")
        if not closed or rest == port:
            raise ValueError(f"{target} is no [IPv6]:PORT")
    else:
        host, colon, port = target.rpartition(":")
        if not colon or ":" in host:
            raise ValueError(f"{target} is no HOST:PORT; write an IPv6 address in brackets")
    if not host or not port.isdigit() or not 0 < int(port) <= _MAX_PORT:
        raise ValueError(f"{target} names no host and port")
    if target.startswith("[") and _literal_family(host) != socket.AF_INET6:
        raise ValueError(f"{host} in brackets is no IPv6 address")
    return host, int(port)


def _literal_family(host: str) -> int:
    """The family of an address literal, or AF_UNSPEC for a name."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return socket.AF_UNSPEC
    return socket.AF_INET6 if address.version == 6 else socket.AF_INET


def _probe(words: list[str], label: str) -> Probe:
    expectation, target, *rest = words
    if len(rest) > 1 or (rest and rest[0] not in _FAMILIES):
        raise ValueError(f"after {target} comes only ipv4 or ipv6, not {' '.join(rest)}")
    family = _FAMILIES[rest[0]] if rest else socket.AF_UNSPEC
    if expectation == _RESOLVE:
        host, port = target, 0
    else:
        host, port = _endpoint(target)
    literal = _literal_family(host)
    if family and literal and family != literal:
        raise ValueError(f"{host} is no {rest[0]} address")
    return Probe(expectation, host, port, family, " ".join(words[1:]), label)


def parse(text: str) -> Plan:
    """The timeout and probes `text` lists, in its order."""
    timeout = _DEFAULT_TIMEOUT
    probes = []
    for number, line in enumerate(text.splitlines(), start=1):
        written, _, comment = line.partition("#")
        words = written.split()
        if not words:
            continue
        try:
            if words[0] == _TIMEOUT and len(words) == 2:
                timeout = float(words[1])
                if not timeout > 0:
                    raise ValueError("a timeout is a positive number of seconds")
            elif words[0] in {_RESOLVE, *_CONNECTIONS} and len(words) > 1:
                probes.append(_probe(words, comment.strip()))
            else:
                raise ValueError("a line is resolve, allow, deny, or timeout and what it takes")
        except ValueError as error:
            raise PlanError(f"plan line {number}: {error}") from None
    if not probes:
        raise PlanError("the plan names no probe")
    return Plan(timeout, tuple(probes))


def _connected(info: tuple, timeout: float) -> str:
    """How a TCP connection to one address went: `connected`, or why not."""
    family, kind, protocol, _, address = info
    with socket.socket(family, kind, protocol) as connection:
        connection.settimeout(timeout)
        try:
            connection.connect(address)
        except TimeoutError:
            return "timed out"
        except ConnectionRefusedError:
            return "refused"
        except OSError as error:
            return (error.strerror or str(error)).lower()
    return "connected"


def run(probe: Probe, timeout: float) -> tuple[bool, str]:
    """Whether `probe` met its expectation, and what it found."""
    try:
        infos = socket.getaddrinfo(probe.host, probe.port, probe.family, socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as error:
        return probe.expectation == "deny", f"not resolved: {error}"
    unique = {info[4][0]: info for info in infos}
    if probe.expectation == _RESOLVE:
        return True, f"resolved to {', '.join(unique)}"
    outcomes = []
    for address, info in unique.items():
        outcome = _connected(info, timeout)
        if outcome == "connected":
            return probe.expectation == "allow", f"connected to {address}"
        outcomes.append(f"{address} {outcome}")
    return probe.expectation == "deny", "; ".join(outcomes)


def report(probe: Probe, met: bool, found: str) -> str:
    """The report's line for one probe."""
    line = f"{'ok' if met else 'FAIL':4} {probe.expectation:7} {probe.written}: {found}"
    return f"{line}  # {probe.label}" if probe.label else line


def main(arguments: list[str]) -> int:
    if len(arguments) > 1:
        print(_USAGE, file=sys.stderr)
        return _UNREADABLE
    try:
        text = Path(arguments[0]).read_text(encoding="utf-8") if arguments else sys.stdin.read()
        plan = parse(text)
    except (OSError, UnicodeDecodeError, PlanError) as error:
        print(f"reachability: {error}", file=sys.stderr)
        return _UNREADABLE
    with ThreadPoolExecutor(max_workers=min(_MAX_WORKERS, len(plan.probes))) as pool:
        results = list(pool.map(lambda probe: run(probe, plan.timeout), plan.probes))
    unmet = 0
    for probe, (met, found) in zip(plan.probes, results, strict=True):
        print(report(probe, met, found), flush=True)
        unmet += not met
    if unmet:
        print(f"reachability: {unmet} of {len(plan.probes)} probes did not meet their expectation", file=sys.stderr)
        return _UNMET
    return _MET


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
