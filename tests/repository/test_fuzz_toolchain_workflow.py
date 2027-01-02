# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What `.github/workflows/fuzz-toolchain.yml` builds, compares, and publishes.

The image it publishes ends up under every fuzz build that pins it, so what
reaches that image is the point of these checks. Only a push to `main`
publishes, from a job that alone holds a write grant, checks nothing out, and
takes the image from its own run. A recipe the registry says is published is
not pushed again, but any failed lookup counts as unpublished, so the tag can
move and is not what a pin rests on. The job offers a pin only for the image
its run built: another image under the tag, one that reads back changed, and
one a fork's run could not pull are not offered.

A pull request that changes an input builds the changed recipe, and both ways
of using it are built: the comparison runs the recipe even where the
Dockerfile pins an image, and takes the image this run built only where the
Dockerfile pins none.
"""
from __future__ import annotations

import json
import re
import subprocess
import tarfile
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.repository import (
    clusterfuzzlite_workflow_test_support as workflows,
    fuzz_toolchain_test_support as support,
)

_ENCODING = "utf-8"
_INPUTS = (support.DOCKERFILE, support.REQUIREMENTS, f".github/workflows/{support.WORKFLOW}")
_PATHS = "".join(f'      - "{path}"\n' for path in _INPUTS)
_TRIGGERS = (
    f"\non:\n  pull_request:\n    paths:\n{_PATHS}"
    f"  push:\n    branches: [main]\n    paths:\n{_PATHS}"
    "\npermissions:\n  contents: read\n\n"
)
_FROM_MAIN = (
    "    if: github.event_name == 'push' && github.ref == 'refs/heads/main'\n"
    "    needs: [toolchain, compare]\n"
)
_GRANTS = "    permissions:\n      packages: write\n    environment: fuzz-toolchain\n"
# Ways a run could take in what another run left.
_OUTSIDE_SOURCES = ("actions/cache", "--cache-from", "type=gha", "run-id:", "github-token:", "pull_request_target")

_DIGEST = "sha256:abababababababababababababababababababababababababababababababab"
_IMAGE = "ghcr.io/chippingway/toolchain:recipe-0123456789abcdef"
_PUBLISHED = f"{_IMAGE}@{_DIGEST}"
_PINNED_STAGE = f"FROM {_PUBLISHED} AS toolchain"
_COMPILED_STAGE = "FROM recipe AS toolchain"
_TOOLCHAIN_STAGE = re.compile("^FROM .* AS toolchain$", re.MULTILINE)
_REQUIREMENTS = "poetry==1"
# Edits to a Dockerfile, each a pattern and what replaces it. These leave its
# recipe as it was: a comment, the image pinned, the build after the recipe.
_BESIDE_THE_RECIPE = (
    ("# The toolchain alone", "# Only the toolchain"),
    (_TOOLCHAIN_STAGE.pattern, _PINNED_STAGE),
    ("WORKDIR ", "WORKDIR /"),
)
# And these change it: the CPython release, and the base image.
_IN_THE_RECIPE = (
    ("FUZZ_PYTHON_VERSION=3", "FUZZ_PYTHON_VERSION=4"),
    ("base-builder-python@sha256:", "base-builder-python@sha256:0"),
)

# Each way the comparison builds: the arm, what the Dockerfile's `toolchain`
# stage stands on, the stage the build reads, and whether the image this run
# built takes that stage's place.
_BUILDS = (
    ("compiled", "recipe", _COMPILED_STAGE, False),
    ("compiled", _PUBLISHED, _COMPILED_STAGE, False),
    ("image", "recipe", _COMPILED_STAGE, True),
    ("image", _PUBLISHED, _PINNED_STAGE, False),
)
# Records what it was asked, and the `toolchain` stage the build would read.
_DOCKER = '#!/bin/sh\necho "$@" > asked\ngrep " AS toolchain$" .clusterfuzzlite/Dockerfile > stage\n'
# A registry in three files: `published` holds the digest its tag names once an
# image is there, `landing` the one a copy leaves, and `private` stands while
# reading takes a sign-in. The artifact's own digest is the one built.
_SKOPEO = f"""#!/bin/bash
echo "$1" >> asked
case "$*" in
  login*) cat > signed-in ;;
  logout*) rm signed-in ;;
  copy*) cp landing published ;;
  inspect*oci-archive:toolchain.tar) echo "{_DIGEST}" ;;
  inspect*)
    [ -e signed-in ] || [ ! -e private ] || exit 1
    cat published ;;
esac
"""
_OTHER_DIGEST = "sha256:cdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcd"


def _edited(dockerfile: str, edits: tuple[tuple[str, str], ...]) -> str:
    """`dockerfile` with each edit made once, refusing one that matches nothing."""
    for pattern, replacement in edits:
        edit = re.compile(pattern, re.MULTILINE)
        dockerfile, made = edit.subn(replacement, dockerfile, count=1)
        if not made:
            raise LookupError(f"nothing in the Dockerfile matches {pattern!r}")
    return dockerfile


class FuzzToolchainDeclarationTest(unittest.TestCase):
    def test_runs_when_an_input_changes(self) -> None:
        self.assertIn(_TRIGGERS, workflows.workflow_text(support.WORKFLOW))

    def test_only_a_push_to_main_publishes(self) -> None:
        jobs = workflows.jobs(workflows.workflow_text(support.WORKFLOW))
        publish = jobs.pop("publish")
        self.assertIn(_FROM_MAIN, publish)
        self.assertIn(_GRANTS, publish)
        self.assertNotIn("actions/checkout", publish)
        for name, steps in jobs.items():
            with self.subTest(job=name):
                self.assertNotIn(": write", steps)
                # A checkout takes the token by default, and keeps none here.
                self.assertNotIn("github.token", steps)
                self.assertIn("          persist-credentials: false\n", steps)

    def test_a_run_takes_in_nothing_another_run_left(self) -> None:
        workflow = workflows.workflow_text(support.WORKFLOW)
        for source in _OUTSIDE_SOURCES:
            with self.subTest(source=source):
                self.assertNotIn(source, workflow)

    def test_a_recipe_is_named_by_what_it_builds_from(self) -> None:
        dockerfile = (support.ROOT / support.DOCKERFILE).read_text(encoding=_ENCODING)
        recipe = support.name_recipe(dockerfile, _REQUIREMENTS)
        self.assertRegex(recipe.tag, "^recipe-[0-9a-f]{16}$")
        pinned = support.name_recipe(_edited(dockerfile, _BESIDE_THE_RECIPE), _REQUIREMENTS)
        self.assertEqual(pinned, (recipe.tag, _PUBLISHED))
        tags = {recipe.tag, support.name_recipe(dockerfile, "poetry==2").tag}
        for edit in _IN_THE_RECIPE:
            tags.add(support.name_recipe(_edited(dockerfile, (edit,)), _REQUIREMENTS).tag)
        self.assertEqual(len(tags), len(_IN_THE_RECIPE) + 2)


class FuzzToolchainCompareTest(unittest.TestCase):
    def test_each_build_takes_its_own_toolchain(self) -> None:
        for arm, stands_on, built_on, overridden in _BUILDS:
            with self.subTest(toolchain=arm, stage=stands_on):
                self._check_build(arm, stands_on, built_on, overridden=overridden)

    def _check_build(self, arm: str, stands_on: str, built_on: str, *, overridden: bool) -> None:
        workspace = Path(self.enterContext(TemporaryDirectory()))
        support.stand_in(workspace, "docker", _DOCKER)
        self._hand_over(workspace)
        dockerfile = workspace / support.DOCKERFILE
        dockerfile.parent.mkdir()
        dockerfile.write_text(f"FROM {stands_on} AS toolchain\n", encoding=_ENCODING)
        environment = {"TOOLCHAIN": arm, "STAGE": stands_on, "GITHUB_ENV": str(workspace / "environment")}
        support.run_step("compare", "Build the fuzzing image", workspace, **environment).check_returncode()
        self.assertEqual((workspace / "stage").read_text(encoding=_ENCODING), f"{built_on}\n")
        override = f"--build-context toolchain=oci-layout://{workspace}/toolchain@{_DIGEST}"
        asked = (workspace / "asked").read_text(encoding=_ENCODING)
        self.assertEqual(asked.count("--build-context"), int(overridden))
        self.assertEqual(asked.count(override), int(overridden))

    def _hand_over(self, workspace: Path) -> None:
        """Leave the toolchain artifact where the comparison downloads it: a tar of an OCI layout."""
        (workspace / "toolchain").mkdir()
        index = json.dumps({"manifests": [{"digest": _DIGEST}]})
        (workspace / "index.json").write_text(index, encoding=_ENCODING)
        with tarfile.open(workspace / "toolchain" / "toolchain.tar", "w") as layout:
            layout.add(workspace / "index.json", "index.json")


class FuzzToolchainPublishTest(unittest.TestCase):
    def setUp(self) -> None:
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.summary = self.workspace / "summary"
        support.stand_in(self.workspace, "skopeo", _SKOPEO)
        (self.workspace / "landing").write_text(_DIGEST, encoding=_ENCODING)

    def test_a_recipe_is_published_once(self) -> None:
        for _ in range(2):
            published = self._publish()
            self.assertEqual(published.returncode, 0, published.stderr)
        self.assertEqual(self._copies(), 1)
        offered = self.summary.read_text(encoding=_ENCODING)
        self.assertEqual(offered.count(f"    {_PINNED_STAGE}\n"), 2)

    def test_an_image_forks_cannot_pull_is_no_pin(self) -> None:
        (self.workspace / "private").touch()

        published = self._publish()

        self.assertEqual(published.returncode, 1)
        self.assertIn("make the package public", published.stdout)
        self.assertFalse(self.summary.exists())

    def test_another_image_under_the_tag_is_no_pin(self) -> None:
        (self.workspace / "published").write_text(_OTHER_DIGEST, encoding=_ENCODING)

        published = self._publish()

        self.assertEqual(published.returncode, 0, published.stderr)
        self.assertEqual(self._copies(), 0)
        self.assertIn("no pin is offered", self.summary.read_text(encoding=_ENCODING))
        self.assertNotIn(" AS toolchain", published.stdout)

    def test_a_push_that_reads_back_changed_fails(self) -> None:
        (self.workspace / "landing").write_text(_OTHER_DIGEST, encoding=_ENCODING)

        published = self._publish()

        self.assertEqual(published.returncode, 1)
        self.assertEqual(self._copies(), 1)
        self.assertIn(f"reads back as {_OTHER_DIGEST}, not {_DIGEST}", published.stdout)
        self.assertFalse(self.summary.exists())

    def _copies(self) -> int:
        """How many times the registry was asked to take an image."""
        return (self.workspace / "asked").read_text(encoding=_ENCODING).splitlines().count("copy")

    def _publish(self) -> subprocess.CompletedProcess[str]:
        return support.run_step(
            "publish", "Publish the toolchain image", self.workspace,
            IMAGE=_IMAGE, GH_TOKEN="token", GITHUB_ACTOR="actor", GITHUB_STEP_SUMMARY=str(self.summary),
        )
