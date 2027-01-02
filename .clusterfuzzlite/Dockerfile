# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
#
# The ClusterFuzzLite build image for the parser fuzz targets under `fuzz/`.
# ClusterFuzzLite builds it from the checkout's root, the context the root
# `.dockerignore` allowlists, and runs the base image's `compile`, which runs
# `build.sh` in the copied checkout. `docs/development.md` covers building and
# running it by hand, and where the `toolchain` stage comes from.

# The upstream Python builder, pinned by digest so a rebuild gets the same
# clang, libFuzzer sanitizer runtimes, `compile_python_fuzzer`, and Ubuntu
# 20.04 userland the packaged targets run against.
FROM gcr.io/oss-fuzz-base/base-builder-python@sha256:21f6fab17ace4dc76e1c56de91ee95d3d03da021df94b41056ba036f6c6f55e9 \
    AS base

FROM base AS recipe

# The builder's own Python is 3.11, under this project's `requires-python`, so
# the targets are built and packaged by a CPython 3.12 compiled here from the
# release tarball python.org publishes, refused unless it matches the digest
# below. Shared, as PyInstaller needs, and found through its rpath.
ARG FUZZ_PYTHON_VERSION=3.12.15
ARG FUZZ_PYTHON_SHA256=c2c4321961fab0fb999d66e0cecf521c2ab3994c7992873ea99e306c1094fd5a
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libbz2-dev libffi-dev liblzma-dev libsqlite3-dev uuid-dev zlib1g-dev \
    && rm -rf /var/lib/apt/lists/* \
    && cd /tmp \
    && curl -fsSLO "https://www.python.org/ftp/python/${FUZZ_PYTHON_VERSION}/Python-${FUZZ_PYTHON_VERSION}.tar.xz" \
    && echo "${FUZZ_PYTHON_SHA256}  Python-${FUZZ_PYTHON_VERSION}.tar.xz" | sha256sum --check --strict \
    && tar -xf "Python-${FUZZ_PYTHON_VERSION}.tar.xz" \
    && cd "Python-${FUZZ_PYTHON_VERSION}" \
    && env -u CFLAGS -u CXXFLAGS ./configure --prefix=/opt/fuzz-python --enable-shared \
        LDFLAGS="-Wl,-rpath,/opt/fuzz-python/lib" \
    && env -u CFLAGS -u CXXFLAGS make -j"$(nproc)" \
    && make install \
    && cd / \
    && rm -rf /tmp/Python-*

# Poetry installs the targets' dependencies from `poetry.lock`, in the version
# every workflow in this repository pins, from an environment of its own. That
# Poetry and every package it needs are pinned in `poetry-requirements.txt`,
# copied in alone ahead of the checkout, and pip refuses any artifact whose
# SHA-256 that file does not list, or a package it does not pin.
COPY .clusterfuzzlite/poetry-requirements.txt /opt/poetry-requirements.txt
RUN /opt/fuzz-python/bin/python3.12 -m venv /opt/poetry \
    && /opt/poetry/bin/python -m pip install --no-cache-dir --require-hashes \
        -r /opt/poetry-requirements.txt

# The toolchain alone, which `.github/workflows/fuzz-toolchain.yml` publishes
# from `main` and a fuzz build never reaches. CPython and Poetry run on
# libraries the base image carries, so what CPython was compiled against stays
# behind.
FROM scratch AS published
COPY --from=recipe /opt/fuzz-python /opt/fuzz-python
COPY --from=recipe /opt/poetry /opt/poetry

# Where this build's toolchain comes from: `recipe` compiles it here, and a
# published image, named by its recipe's tag and its digest, skips that.
FROM ghcr.io/chippingway/chipping-orchestrator-fuzz-toolchain:recipe-2be993bf9d5fd989@sha256:95091ee2f8e9226493a69725c28c8749cd8b99761ef6bc9c28c42096bff43900 AS toolchain

FROM base
COPY --from=toolchain /opt/fuzz-python /opt/fuzz-python
COPY --from=toolchain /opt/poetry /opt/poetry
COPY . $SRC/chipping-orchestrator
WORKDIR $SRC/chipping-orchestrator
COPY .clusterfuzzlite/build.sh $SRC/
