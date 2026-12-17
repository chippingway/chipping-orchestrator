# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent service's /tmp, which has to allow execution, in Docker.

In a one-off container of the service, the orchestrator's Git askpass
session hands Git a synthetic token through the helper it writes under
/tmp, and a small C project's build runs the helper it compiles into
TMPDIR, then the program it builds there. With /tmp mounted noexec, as
Docker mounts a tmpfs by default, Git cannot run the askpass helper and
never sees the token, and the build cannot run what it compiled. Neither
reaches GitHub or a package source.

Building the images downloads releases and a C toolchain, so these checks
run only with `IMAGE_BUILD_TESTS=1`.
"""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from types import MappingProxyType

from tests.repository import deployment_test_support as support

_GIT_FATAL = 128
_MAKE_FAILED = 2
_DENIED = "Permission denied"
# The same service with /tmp mounted as Docker mounts a tmpfs by default.
_NOEXEC = """services:
  agent:
    tmpfs: !override
      - /tmp:size=64m,mode=1777
"""
_TOKEN = "synthetic-askpass-token-4be1"
_PYTHON = "/opt/chipping-orchestrator/bin/python"
# Asks Git for a GitHub credential inside the orchestrator's askpass session
# for the token given as the one argument, as an authenticated fetch would.
_ASKPASS = r"""import os, subprocess, sys
from pathlib import Path
from orchestrator.config.models import RepoSpec
from orchestrator.git import credentials
spec = RepoSpec("acme/api", Path(os.getcwd()) / "api", "main")
asked = "protocol=https\nhost=github.com\nusername=x-access-token\n\n"
with credentials._git_auth_session(spec, sys.argv[1]) as session:
    filled = subprocess.run(("git", "credential", "fill"), input=asked, env=session.env, text=True, check=False)
sys.exit(filled.returncode)
"""
# A C project whose build compiles a header generator into TMPDIR and runs
# it there, then does the same with the program it builds.
_GENERATE_C = r"""#include <stdio.h>
int main(void) { puts("#define GENERATED 42"); return 0; }
"""
_MAIN_C = r"""#include <stdio.h>
#include "generated.h"
int main(void) { printf("generated %d\n", GENERATED); return 0; }
"""
_MAKEFILE = """.RECIPEPREFIX = >
test:
> $(CC) -o $(TMPDIR)/generate generate.c
> $(TMPDIR)/generate > generated.h
> $(CC) -o $(TMPDIR)/main main.c
> $(TMPDIR)/main
"""
_COMPILED = MappingProxyType({"generate.c": _GENERATE_C, "main.c": _MAIN_C, "Makefile": _MAKEFILE})


class ExecutableTmpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fixture = support.built_images(cls.enterClassContext, cls.addClassCleanup)[1]

    def setUp(self) -> None:
        self.deployment = support.Deployment.create(self, started=True)
        self.deployment.provision(self.fixture)
        override = self.deployment.root / "noexec.yml"
        override.write_text(_NOEXEC, encoding=support.ENCODING)
        self.noexec = (override,)

    def test_askpass_needs_executable_tmp(self) -> None:
        repos = f"REPOS=acme/api|{self.checkout()}|main"
        command = ("-e", repos, "--entrypoint", _PYTHON, support.SERVICE, "-I", "-c", _ASKPASS, _TOKEN)
        filled = self.deployment.one_off(*command)
        self.assertEqual(filled.returncode, 0, filled.stderr)
        self.assertIn(f"password={_TOKEN}", filled.stdout.splitlines())
        refused = self.deployment.one_off(*command, files=self.noexec)
        self.assertEqual(refused.returncode, _GIT_FATAL, refused.stdout)
        self.assertIn(f"askpass.sh': {_DENIED}", refused.stderr)
        self.assertNotIn(_TOKEN, refused.stdout)

    def test_built_helper_needs_executable_tmp(self) -> None:
        command = ("--entrypoint", "make", support.SERVICE, "-s", "-C", str(self.compiled_project()))
        built = self.deployment.one_off(*command)
        self.assertEqual((built.returncode, built.stdout), (0, "generated 42\n"), built.stderr)
        refused = self.deployment.one_off(*command, files=self.noexec)
        self.assertEqual(refused.returncode, _MAKE_FAILED, refused.stdout)
        self.assertIn(_DENIED, refused.stderr)

    def checkout(self) -> Path:
        """A Git checkout under the project directory for the orchestrator's settings to name; returns it."""
        checkout = self.deployment.project / "api"
        initialized = ("git", "init", "-q", str(checkout))
        subprocess.run(initialized, check=True, capture_output=True)
        return checkout

    def compiled_project(self) -> Path:
        """Write the C project under the project directory; returns its directory."""
        source = self.deployment.project / "compiled"
        source.mkdir()
        for name, text in _COMPILED.items():
            (source / name).write_text(text, encoding=support.ENCODING)
        return source


if __name__ == "__main__":
    unittest.main()
