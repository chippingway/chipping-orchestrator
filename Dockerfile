# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
#
# The orchestrator's container images, built from the checkout's root with the
# context `Dockerfile.dockerignore` allowlists. Two targets:
#
#   runtime  the installed package in an environment of its own, run by a
#            non-root account, for a consumer that launches no agent
#   agent    the default: the same package and account beside Git, CA
#            certificates, bash, ripgrep, pinned Linux releases of Codex,
#            Claude Code, and Antigravity, and the keyring Antigravity signs
#            in to, launching `chipping-orchestrator run` through
#            docker/entrypoint.sh once every CLI is signed in
#
# Building, rebuilding, the account's UID/GID, provenance, images derived
# from `agent` for a target's toolchain, and signing the CLIs in are in
# docs/configuration/operations.md.

# Python 3.12 on Debian 13, pinned by the digest of its multi-architecture
# index, so every rebuild starts from the same interpreter and userland.
ARG PYTHON_IMAGE=python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# The account both targets run as. Build with the owner of the host
# directories the container writes to, so what it creates there keeps that
# owner.
ARG AGENT_UID=1000
ARG AGENT_GID=1000

# Each agent CLI's Linux release, for amd64 and arm64, with the digest its
# publisher lists: the release's own SHA-256 for Codex and Claude Code, and
# the SHA-512 of Antigravity's update manifest, whose download path also
# carries a build number.
ARG CODEX_VERSION=0.177.4
ARG CODEX_SHA256_AMD64=5723c51c71532ed4b14f842a1378b1662ec893164613f639aa61a6bdb13248e9
ARG CODEX_SHA256_ARM64=708fa553af00bb0ced3695b4d461517a27274aa95bb0d4431061e71f962c0f94
ARG CLAUDE_CODE_VERSION=2.1.348
ARG CLAUDE_CODE_SHA256_AMD64=4b9d91c439fe61367d06c797a894a59838b82b8b381425660361cf04cfcc5257
ARG CLAUDE_CODE_SHA256_ARM64=e39ac5dcb574a0bb2055c2e1b192f9ec81e4a2b9d42fd07e7fa119d04f06f8ee
ARG ANTIGRAVITY_VERSION=1.5.31
ARG ANTIGRAVITY_BUILD=6688508300099584
ARG ANTIGRAVITY_SHA512_AMD64=b9ac5518d117a83a2e785a9d8e82f923a3b90fc2babf412fce90d374d82627a1b40e3b54896420e70b2cb2ecbdd92ba83f14b1400ca543d377da1ade3437bb9b
ARG ANTIGRAVITY_SHA512_ARM64=1d9356f01104f43ad851009ad0afd28edf909fe8e3d217469714841a44e38f788617468fa46990b95a53d3e56b7fe3602b76dc8781364215ddd6d498cd1527b9

# The commit the context was taken from. The context carries no `.git`, so
# only the build command can name it.
ARG SOURCE_REVISION=unknown


# Poetry 2.5.1 and its export plugin, from hashed pins, build the checkout's
# wheel and export the lock's main group with every artifact's hash. Only
# those two outputs leave this stage.
FROM ${PYTHON_IMAGE} AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
COPY docker/poetry-requirements.txt /opt/poetry-requirements.txt
RUN python -m venv /opt/poetry \
    && /opt/poetry/bin/python -m pip install --no-cache-dir --require-hashes \
        -r /opt/poetry-requirements.txt
WORKDIR /src
# The export reads the manifest and the lock alone, so a change under
# `orchestrator/` leaves it cached.
COPY pyproject.toml poetry.lock poetry.toml README.md LICENSE ./
RUN mkdir /dist \
    && env -u VIRTUAL_ENV -u CONDA_PREFIX /opt/poetry/bin/poetry check --lock \
    && env -u VIRTUAL_ENV -u CONDA_PREFIX /opt/poetry/bin/poetry export --only main \
        --format requirements.txt --output /dist/requirements.txt
# Without `.git`, Poetry cannot tell an untracked file from a tracked one and
# packages whatever arrives here, which the ignore file narrows to the modules
# in the package's tracked directories and the two `.env` templates.
COPY orchestrator/ orchestrator/
RUN env -u VIRTUAL_ENV -u CONDA_PREFIX /opt/poetry/bin/poetry build --format wheel --output /dist/wheel


# What both targets share: the account, its home, and the entry point. Root is
# refused, since the account exists to keep the processes and the files they
# write unprivileged. So is a UID the base image already gives an account, such
# as 33 (`www-data`): the container would resolve that account's name and home
# instead. A GID the base image already assigns, such as 100 (`users`), becomes
# the account's group. Changing either ID rebuilds every layer built on this.
FROM ${PYTHON_IMAGE} AS base
ARG AGENT_UID
ARG AGENT_GID
RUN if [ "${AGENT_UID}" -eq 0 ] || [ "${AGENT_GID}" -eq 0 ]; then \
        echo "AGENT_UID and AGENT_GID must not be 0" >&2; exit 1; \
    fi \
    && if taken="$(getent passwd "${AGENT_UID}")"; then \
        echo "AGENT_UID ${AGENT_UID} already belongs to ${taken%%:*} in the base image" >&2; exit 1; \
    fi \
    && { getent group "${AGENT_GID}" > /dev/null || groupadd --gid "${AGENT_GID}" agent; } \
    && useradd --uid "${AGENT_UID}" --gid "${AGENT_GID}" --home-dir /home/agent --create-home \
        --shell /bin/bash agent
# HOME is left to Docker, which takes it from the account the container runs
# as, so the root-run steps below write nothing into the account's home.
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /home/agent
ENTRYPOINT ["/opt/chipping-orchestrator/bin/chipping-orchestrator"]
LABEL org.opencontainers.image.title="chipping-orchestrator" \
    org.opencontainers.image.source="https://github.com/chippingway/chipping-orchestrator" \
    org.opencontainers.image.licenses="Apache-2.0"

# The dedicated environment with the export's pinned, hashed dependencies and
# nothing else. The export leaves out the project itself, so a release that
# changes only the version reuses this layer; the export stays in the image as
# the record of what the environment was installed from.
FROM base AS dependencies
COPY --from=builder /dist/requirements.txt /usr/local/share/chipping-orchestrator/requirements.txt
RUN python -m venv /opt/chipping-orchestrator \
    && /opt/chipping-orchestrator/bin/python -m pip install --no-cache-dir --require-hashes \
        --only-binary :all: -r /usr/local/share/chipping-orchestrator/requirements.txt

# The wheel joins that environment without resolving anything, and `pip check`
# proves the export already satisfied it. `agent` repeats this instruction
# verbatim, above its own environment.
FROM dependencies AS runtime
RUN --mount=type=bind,from=builder,source=/dist/wheel,target=/tmp/wheel \
    /opt/chipping-orchestrator/bin/python -m pip install --no-cache-dir --no-deps --no-index /tmp/wheel/*.whl \
    && /opt/chipping-orchestrator/bin/python -m pip check \
    && ln -s /opt/chipping-orchestrator/bin/chipping-orchestrator /usr/local/bin/chipping-orchestrator
ARG AGENT_UID
ARG AGENT_GID
USER ${AGENT_UID}:${AGENT_GID}
CMD ["--help"]
ARG PYTHON_IMAGE
ARG SOURCE_REVISION
LABEL org.opencontainers.image.revision="${SOURCE_REVISION}" \
    org.opencontainers.image.base.name="${PYTHON_IMAGE}"


# Each CLI is fetched in a stage of its own, refused unless it matches its
# pinned digest, and unpacked under `/opt` rather than any home, so a home
# mounted empty still finds it. The publishers release Linux builds for amd64
# and arm64 alone; any other architecture stops the build here.
FROM ${PYTHON_IMAGE} AS fetch
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
SHELL ["/bin/bash", "-euo", "pipefail", "-c"]

# The standalone package the Codex installer lays out: `bin/codex` beside the
# helpers and resources it finds relative to itself. The `codex` executable is
# statically linked against musl; the voice helper under
# `codex-resources/voice/` links glibc and the GStreamer and GLib libraries
# bundled beside it, and the build checks neither.
FROM fetch AS codex
ARG TARGETARCH
ARG CODEX_VERSION
ARG CODEX_SHA256_AMD64
ARG CODEX_SHA256_ARM64
RUN case "${TARGETARCH}" in \
        amd64) target=x86_64-unknown-linux-musl; digest="${CODEX_SHA256_AMD64}" ;; \
        arm64) target=aarch64-unknown-linux-musl; digest="${CODEX_SHA256_ARM64}" ;; \
        *) echo "Codex publishes no Linux release for ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /tmp/codex.tar.gz \
        "https://github.com/openai/codex/releases/download/rust-v${CODEX_VERSION}/codex-package-${target}.tar.gz"; \
    echo "${digest}  /tmp/codex.tar.gz" | sha256sum --check --strict; \
    mkdir -p /opt/codex; \
    tar -xzf /tmp/codex.tar.gz -C /opt/codex --no-same-owner; \
    rm /tmp/codex.tar.gz

# The native glibc build the Claude Code installer downloads.
FROM fetch AS claude-code
ARG TARGETARCH
ARG CLAUDE_CODE_VERSION
ARG CLAUDE_CODE_SHA256_AMD64
ARG CLAUDE_CODE_SHA256_ARM64
RUN case "${TARGETARCH}" in \
        amd64) platform=linux-x64; digest="${CLAUDE_CODE_SHA256_AMD64}" ;; \
        arm64) platform=linux-arm64; digest="${CLAUDE_CODE_SHA256_ARM64}" ;; \
        *) echo "Claude Code publishes no Linux release for ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    mkdir -p /opt/claude-code/bin; \
    curl -fsSL -o /opt/claude-code/bin/claude \
        "https://downloads.claude.ai/claude-code-releases/${CLAUDE_CODE_VERSION}/${platform}/claude"; \
    echo "${digest}  /opt/claude-code/bin/claude" | sha256sum --check --strict; \
    chmod 0755 /opt/claude-code/bin/claude

# The glibc build the Antigravity installer downloads: one `antigravity`
# executable, installed as `agy`.
FROM fetch AS antigravity
ARG TARGETARCH
ARG ANTIGRAVITY_VERSION
ARG ANTIGRAVITY_BUILD
ARG ANTIGRAVITY_SHA512_AMD64
ARG ANTIGRAVITY_SHA512_ARM64
RUN case "${TARGETARCH}" in \
        amd64) path=linux-x64/cli_linux_x64.tar.gz; digest="${ANTIGRAVITY_SHA512_AMD64}" ;; \
        arm64) path=linux-arm/cli_linux_arm64.tar.gz; digest="${ANTIGRAVITY_SHA512_ARM64}" ;; \
        *) echo "Antigravity publishes no Linux release for ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    release="${ANTIGRAVITY_VERSION}-${ANTIGRAVITY_BUILD}"; \
    curl -fsSL -o /tmp/agy.tar.gz \
        "https://storage.googleapis.com/antigravity-public/antigravity-cli/${release}/${path}"; \
    echo "${digest}  /tmp/agy.tar.gz" | sha512sum --check --strict; \
    tar -xzf /tmp/agy.tar.gz -C /tmp --no-same-owner antigravity; \
    install -D -m 0755 /tmp/antigravity /opt/antigravity/bin/agy; \
    rm /tmp/agy.tar.gz /tmp/antigravity


# The tools sit below the orchestrator's environment, so an upgrade that
# changes only the package keeps every tool layer and replaces the wheel's.
FROM base AS agent
# Git drives every clone and worktree; bash and ripgrep are what the agents'
# shell and search tools run. Antigravity keeps its sign-in in a Secret
# Service, which GNOME Keyring provides on a D-Bus session bus the entry point
# starts inside the container; `dbus-send` is how it checks the keyring
# unlocked. `dbus-x11` stands in for the session bus package GNOME Keyring
# asks for, which would bring systemd. No CLI is given more: the `codex`
# executable is static, and the check below proves that Claude Code and
# Antigravity resolve every library they link. The directories the policy
# files and the entry point are copied into are made here, since a `COPY
# --chmod` would give the ones it makes the file's mode.
RUN apt-get update \
    && apt-get install -y --no-install-recommends bash ca-certificates dbus-bin dbus-daemon \
        dbus-session-bus-common dbus-x11 git gnome-keyring ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -m 0755 /etc/codex /etc/claude-code /usr/local/lib/chipping-orchestrator
COPY --from=codex /opt/codex/ /opt/codex/
COPY --from=claude-code /opt/claude-code/ /opt/claude-code/
COPY --from=antigravity /opt/antigravity/ /opt/antigravity/
# Claude Code and Antigravity resolve their libraries here, and every CLI
# reports the release it was pinned to, run in a home that is discarded with
# the check.
ARG CODEX_VERSION
ARG CLAUDE_CODE_VERSION
ARG ANTIGRAVITY_VERSION
RUN --mount=type=tmpfs,target=/root \
    ln -s /opt/codex/bin/codex /usr/local/bin/codex \
    && ln -s /opt/claude-code/bin/claude /usr/local/bin/claude \
    && ln -s /opt/antigravity/bin/agy /usr/local/bin/agy \
    && for binary in /opt/claude-code/bin/claude /opt/antigravity/bin/agy; do \
        if ldd "${binary}" | grep 'not found'; then echo "${binary} lacks a library" >&2; exit 1; fi; \
    done \
    && HOME=/root codex --version | grep -qwF "${CODEX_VERSION}" \
    && HOME=/root claude --version | grep -qwF "${CLAUDE_CODE_VERSION}" \
    && HOME=/root agy --version | grep -qwF "${ANTIGRAVITY_VERSION}"
# Each CLI's own policy, which the account cannot edit: Codex keeps its
# ChatGPT login in a file in the home, counts an API key as no login, and
# never looks for an update; Claude Code accepts only a Claude subscription
# login, refusing API keys, and never updates; Antigravity's updater is off.
# The entry point refuses the settings that would bill an API account, starts
# the session services, and has the start checks beside it load the
# orchestrator's settings and check the logins before the orchestrator polls.
COPY --chmod=0644 docker/codex-managed-config.toml /etc/codex/managed_config.toml
COPY --chmod=0644 docker/claude-managed-settings.json /etc/claude-code/managed-settings.json
COPY --chmod=0755 docker/entrypoint.sh /usr/local/lib/chipping-orchestrator/entrypoint.sh
COPY --chmod=0644 docker/start_checks.py /usr/local/lib/chipping-orchestrator/start_checks.py
ENV AGY_CLI_DISABLE_AUTO_UPDATE=true
COPY --from=dependencies /usr/local/share/chipping-orchestrator/ /usr/local/share/chipping-orchestrator/
COPY --from=dependencies /opt/chipping-orchestrator/ /opt/chipping-orchestrator/
RUN --mount=type=bind,from=builder,source=/dist/wheel,target=/tmp/wheel \
    /opt/chipping-orchestrator/bin/python -m pip install --no-cache-dir --no-deps --no-index /tmp/wheel/*.whl \
    && /opt/chipping-orchestrator/bin/python -m pip check \
    && ln -s /opt/chipping-orchestrator/bin/chipping-orchestrator /usr/local/bin/chipping-orchestrator
ARG AGENT_UID
ARG AGENT_GID
USER ${AGENT_UID}:${AGENT_GID}
ENTRYPOINT ["/usr/local/lib/chipping-orchestrator/entrypoint.sh"]
CMD ["run"]
ARG PYTHON_IMAGE
ARG SOURCE_REVISION
LABEL org.opencontainers.image.revision="${SOURCE_REVISION}" \
    org.opencontainers.image.base.name="${PYTHON_IMAGE}" \
    io.github.chippingway.chipping-orchestrator.codex.version="${CODEX_VERSION}" \
    io.github.chippingway.chipping-orchestrator.claude-code.version="${CLAUDE_CODE_VERSION}" \
    io.github.chippingway.chipping-orchestrator.antigravity.version="${ANTIGRAVITY_VERSION}"
