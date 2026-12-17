# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent service started in Docker from a disposable deployment, and what it reaches there.

Created from the rendered service, the container carries every control the
file sets: a read-only root, no capability, no new privileges, Docker's
default seccomp profile, an init, private IPC and cgroup namespaces, the
CPU, memory without swap, and PID limits, the restart policy, the stop
grace, rotated local logs, a bounded executable /tmp, no device, published
port, or added group, and the home volume, project directory, and logs leaf
as its only mounts, on a bridge of its own without traffic between its
containers. Docker refuses to create it on a relative or missing project
directory or logs leaf, and creates neither.

Inside it, as the image's account with the volume the bootstrap script
provisions, nothing holds a capability or can gain one, PID 1 is the init,
the cgroup limits are the settings', and the mount table, outside /proc,
/sys, and /dev, is those three mounts, /tmp, and the files Docker manages:
of the paths the report tries, the account writes its home, /tmp, the
project directory, and the logs leaf, and none on the root filesystem; and
what it writes belongs, on the host, to the account the image was built
for. Docker's runtime filesystems under /dev, such as /dev/shm, are left
writable and untried. Nothing the
container can read holds the sentinel planted in the operator's home, its
settings file, the state directory beside the logs, or a sibling checkout,
though a file under the project directory holding it is found. Its devices
are Docker's standard ones, no SSH agent is offered, the only sockets are
the session's own, and every namespace the report names is its own; the
user namespace is the host's, as Docker runs containers by default.

Building the images downloads releases, so these checks run only with
`IMAGE_BUILD_TESTS=1`.
"""
from __future__ import annotations

import json
import operator
import os
import unittest
from pathlib import Path
from types import MappingProxyType

from tests.repository import deployment_test_support as support, image_test_support as images

_FAILED = 1
_PROJECT_DIR = "PROJECT_DIR"
_LOG_DIR = "LOG_DIR"
_PROJECT_NAME = "COMPOSE_PROJECT_NAME"
# The HostConfig every container of the service is created with, under the
# settings' defaults, its network aside.
_HOST_CONFIG = MappingProxyType({
    "ReadonlyRootfs": True,
    "CapAdd": None,
    "CapDrop": ["ALL"],
    "SecurityOpt": ["no-new-privileges:true", "seccomp=builtin"],
    "Privileged": False,
    "Init": True,
    "IpcMode": "private",
    "CgroupnsMode": "private",
    "PidMode": "",
    "UTSMode": "",
    "UsernsMode": "",
    "NanoCpus": 4_000_000_000,
    "Memory": 8 * 1024 ** 3,
    "MemorySwap": 8 * 1024 ** 3,
    "PidsLimit": 4096,
    "RestartPolicy": {"Name": "unless-stopped", "MaximumRetryCount": 0},
    "LogConfig": {"Type": "local", "Config": {"max-file": "5", "max-size": "20m"}},
    "Tmpfs": {"/tmp": "size=2g,mode=1777,exec"},
    "Devices": None,
    "DeviceRequests": None,
    "DeviceCgroupRules": None,
    "GroupAdd": None,
    "PortBindings": {},
    "PublishAllPorts": False,
    "VolumesFrom": None,
    "Links": None,
    "Sysctls": None,
})
_CONFIG = MappingProxyType({"User": "agent", "StopTimeout": 60, "StopSignal": "SIGTERM"})
_NETWORK = MappingProxyType({"Driver": "bridge", "Internal": False, "EnableIPv6": False})
_MOUNT = operator.itemgetter("Type", "Destination", "RW")
_NAMESPACES = ("cgroup", "ipc", "mnt", "net", "pid", "uts")
# Reports, from inside the container, what the checks compare: given the
# project directory, the logs leaf, the sentinel, and the host's namespaces
# as readlink names them.
_INSIDE = r"""project=$1 logs=$2 sentinel=$3
shift 3
echo "ids $(id -u) $(id -g)"
grep -E '^(CapInh|CapPrm|CapEff|CapBnd|CapAmb|NoNewPrivs|Seccomp):' /proc/self/status | tr -s '\t' ' '
echo "init $(tr '\0' '\n' < /proc/1/cmdline | head -n 1)"
echo "limits $(cd /sys/fs/cgroup && cat memory.max memory.swap.max pids.max cpu.max | xargs)"
awk '$5 !~ "^/(proc|sys|dev)(/|$)" { split($6, options, ","); print "mount", $5, options[1] }' \
    /proc/self/mountinfo | sort
for path in / /etc /usr /var/tmp /run /home/agent /tmp "$project" "$logs"; do
    if touch "$path/.written" 2>/dev/null; then echo "writes $path"; rm "$path/.written"; else echo "refused $path"; fi
done
touch "$project/written" "$logs/written"
cp /bin/true /tmp/true && /tmp/true && echo "executes /tmp"
grep -rlsF --exclude-dir=proc --exclude-dir=sys "$sentinel" / | sed 's/^/sentinel /'
echo "ssh-agent ${SSH_AUTH_SOCK:-none}"
extra=$(ls /dev | grep -vxE 'core|fd|full|mqueue|null|ptmx|pts|random|shm|std(err|in|out)|tty|urandom|zero' | xargs)
echo "extra devices ${extra:-none}"
[ -n "$(find "$XDG_RUNTIME_DIR" -type s)" ] && echo "session sockets found"
strays=$(find / \( -path /proc -o -path /sys -o -path "$XDG_RUNTIME_DIR" \) -prune -o -type s -print | xargs)
echo "stray sockets ${strays:-none}"
for host in "$@"; do
    space=${host%%:*}
    if [ "$(readlink "/proc/self/ns/$space")" = "$host" ]; then echo "shares $space"; else echo "owns $space"; fi
done
"""
_REPORTING = (support.SERVICE, "setup", "sh", "-c", _INSIDE, "inside")
_INSIDE_REPORT = """ids {ids[0]} {ids[1]}
CapInh: 0000000000000000
CapPrm: 0000000000000000
CapEff: 0000000000000000
CapBnd: 0000000000000000
CapAmb: 0000000000000000
NoNewPrivs: 1
Seccomp: 2
init /sbin/docker-init
limits 8589934592 0 4096 400000 100000
{mounts}
refused /
refused /etc
refused /usr
refused /var/tmp
refused /run
writes /home/agent
writes /tmp
writes {project}
writes {logs}
executes /tmp
sentinel {project}/planted
ssh-agent none
extra devices none
session sockets found
stray sockets none
owns cgroup
owns ipc
owns mnt
owns net
owns pid
owns uts
"""
_MOUNTS = (
    "mount / ro", "mount /etc/hostname ro", "mount /etc/hosts ro", "mount /etc/resolv.conf ro",
    "mount /home/agent rw", "mount /tmp rw", "mount /usr/sbin/docker-init ro", "mount {project} rw",
    "mount {logs} rw",
)
# A setting Docker refuses to create the container on, with `{root}` the
# deployment's, what it says, and a path it must not have created.
_UNUSABLE = (
    (_PROJECT_DIR, "projects", "the working directory 'projects' is invalid", "{root}/docker/projects"),
    (_LOG_DIR, "logs", "'logs' mount path must be absolute", "{root}/docker/logs"),
    (_PROJECT_DIR, "{root}/missing", "bind source path does not exist: {root}/missing", "{root}/missing"),
    (_LOG_DIR, "{root}/gone", "bind source path does not exist: {root}/gone", "{root}/gone"),
)


def _inspected(kind: str, name: str) -> dict:
    """What `docker KIND inspect NAME` reports."""
    inspected = images.docker(kind, "inspect", name)
    if inspected.returncode:
        raise AssertionError(inspected.stderr)
    return json.loads(inspected.stdout)[0]


def _picked(reported: dict, keys: object) -> dict:
    """The entries of `reported` under `keys`."""
    return {key: reported.get(key) for key in keys}


def _expected_mounts(deployment: support.Deployment) -> list[tuple]:
    """The container's mounts: the home volume, and the project directory and logs leaf at their own paths."""
    return sorted((
        ("volume", support.HOME_TARGET, True),
        ("bind", str(deployment.project), True),
        ("bind", str(deployment.logs), True),
    ))


def _expected_report(deployment: support.Deployment) -> list[str]:
    """What the report from inside the container says for `deployment`."""
    where = {"project": deployment.project, "logs": deployment.logs, "ids": support.AGENT_IDS}
    mounts = sorted(mount.format(**where) for mount in _MOUNTS)
    where["mounts"] = "\n".join(mounts)
    return _INSIDE_REPORT.format(**where).splitlines()


def _mounted(container: dict) -> list[tuple]:
    """The type, target, and writability of each of `container`'s mounts."""
    return sorted(map(_MOUNT, container["Mounts"]))


def _filled(template: str, deployment: support.Deployment) -> str:
    """`template` with the deployment's root in it."""
    return template.format(root=deployment.root)


class ContainedServiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.agent = support.built_images(cls.enterClassContext, cls.addClassCleanup)[0]

    def setUp(self) -> None:
        self.deployment = support.Deployment.create(self, started=True)
        self.deployment.provision(self.agent)

    def test_container_carries_the_rendered_controls(self) -> None:
        created = self.deployment.compose("up", "--no-start")
        self.assertEqual(created.returncode, 0, created.stderr)
        project = self.deployment.defaults[_PROJECT_NAME]
        container = _inspected("container", f"{project}-agent-1")
        host = container["HostConfig"]
        self.assertEqual(_picked(host, _HOST_CONFIG), _HOST_CONFIG)
        self.assertEqual(host["NetworkMode"], f"{project}_agent")
        self.assertEqual(_picked(container["Config"], _CONFIG), _CONFIG)
        self.assertEqual(_mounted(container), _expected_mounts(self.deployment))
        network = _inspected("network", f"{project}_agent")
        self.assertEqual(_picked(network, _NETWORK), _NETWORK)
        self.assertEqual(network["Options"]["com.docker.network.bridge.enable_icc"], "false")

    def test_container_reaches_only_its_directories(self) -> None:
        project, logs = self.deployment.project, self.deployment.logs
        (project / "planted").write_text(support.SENTINEL, encoding=support.ENCODING)
        host = [os.readlink(f"/proc/self/ns/{space}") for space in _NAMESPACES]
        arguments = (str(project), str(logs), support.SENTINEL, *host)
        ran = self.deployment.one_off(*_REPORTING, *arguments)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(ran.stdout.splitlines(), _expected_report(self.deployment))
        self.assert_owned(project / "written", logs / "written")

    def test_unusable_directories_are_refused(self) -> None:
        for name, setting, said, absent in _UNUSABLE:
            with self.subTest(setting=name, path=setting):
                self.deployment.write(**{name: _filled(setting, self.deployment)})
                created = self.deployment.compose("up", "--no-start")
                self.assertEqual(created.returncode, _FAILED, created.stdout)
                self.assertIn(_filled(said, self.deployment), created.stderr)
                self.assertFalse(Path(_filled(absent, self.deployment)).exists())

    def assert_owned(self, *paths: Path) -> None:
        """Each of `paths` belongs, on the host, to the account the image was built for."""
        for path in paths:
            owner = path.stat()
            self.assertEqual((owner.st_uid, owner.st_gid), support.AGENT_IDS, path)


if __name__ == "__main__":
    unittest.main()
