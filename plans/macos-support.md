# macOS support: implementation plan and issue draft

Working notes for running the orchestrator on a MacBook, written on 2026-12-28.
The reason is to drive development of the 6Money iPhone app from that Mac.

## What I found

- The poller uses only POSIX calls that macOS has: `fcntl.flock`, process groups, signals.
  Nothing in `orchestrator/` reads `/proc`.
- The service commands (`init`, `start`, `stop`, `restart`, `status`, `remove`) are systemd-only.
  They call `systemctl --user`, `loginctl`, and `journalctl`, and parse unit files and drop-ins.
  `add-repo` also runs `systemctl --user is-active` to decide whether to print its restart hint.
- Three test files reach those commands through `cli.main`, so they would follow the platform:
  `tests/service/test_init_journey.py`, `tests/service/test_add_repo_command.py`, and
  `tests/cli/test_unconfigured_launch.py`. The other systemd tests call a module directly.
- `run.sh` already works on this Mac (macOS 27.3: bash 3.2, BSD `date -I`, `/usr/bin/timeout`).
- The docs and CI say Linux only: `README.md`, `CONTRIBUTING.md`, `docs/development.md`, `ci.yml`.
- Not verified: I could not run the test suite. This Mac has no Python 3.12+ or Poetry.

## Decisions I recommend

- On macOS the service is a per-user launchd LaunchAgent in the desktop login session.
  An iPhone build needs that session for the Keychain and the Simulator.
- Installed paths stay the same on macOS: `~/.config/chipping-orchestrator/.env`, the token files,
  and `~/.local/state/chipping-orchestrator/logs`. No persisted format moves (C-03).
- `service_commands.py` picks the systemd or launchd commands by `sys.platform`.
  Linux behaviour and messages stay identical, and no shared manager abstraction is added.
- Help text follows the platform the same way. Linux help does not change, and macOS help says
  launchd where Linux says systemd, the unit, the journal, or linger.
- Restart pacing differs from Linux, and I recommend accepting that. launchd has no `RestartSec`.
  `ThrottleInterval` 30 makes launchd start the job at most once every 30 seconds, counted from
  the previous start. A poller that fails sooner waits out the rest of the 30 seconds, and one
  that fails later restarts at once. Either way there is no tight loop on a refused start or a
  GitHub outage, which is what the 30 seconds are for on Linux. A pause after every failure
  would need a wrapper that sleeps before it exits: new code in the stop path, with no Linux
  counterpart.
- A test that drives one system's service through the command line runs on that system only.
  I would not set `sys.platform` in a test to run it elsewhere, because the standard library
  reads it too.
- Container deployment (`docker/`), the fuzz group, and the host-records scripts stay Linux-only.

## Plan

0. You file the issue below on GitHub by hand: `git` cannot create an issue, and `gh` is not used.
   Commits, branches, and pushes go through `git` directly.

Part A: the poller and the development workflow run on macOS.

1. Install Python 3.12 and Poetry 2.5.1. In the checkout, run
   `env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync`, then
   `env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run pytest tests`, and list every failure.
   `poetry sync` fills the checkout's `.venv/` without activating it, so a bare `pytest` would
   not be found or would test some other installation, not the locked dependencies.
2. Fix each failure in the module that owns it. Two are already visible:
   `tests/scheduler/writer_claim_helpers.py` reads `/proc/self/fd`,
   and the container containment tests read `/proc/self/ns` and should skip off Linux.
3. Expect path failures too: `/tmp` and `/var` are symlinks, and the default disk ignores case.
4. `run.sh`: name the oldest macOS release it supports, and warn clearly where `timeout` is missing.
5. Add one `macos-latest` leg to the `ci` job, and update `tests/repository/test_ci_workflow.py`.
6. Update the requirement lines in `README.md`, `CONTRIBUTING.md`, and `docs/development.md`.

Part B: the service commands manage a LaunchAgent. It depends on part A.

7. `service/launchd.py`: a `launchctl` adapter with the same test seam `systemd.py` has.
8. `service/launch_agent.py`: the plist at `~/Library/LaunchAgents/`, written with `plistlib`.
   It carries the interpreter, the captured `PATH`, the home as working directory, a restart
   after a failed exit (`KeepAlive` with `SuccessfulExit` false), a `ThrottleInterval` of 30,
   and an `ExitTimeOut` above `SHUTDOWN_GRACE_SECONDS`. launchd's own stop deadline is
   system-defined, so leaving it unset could cut the drain short.
9. `init`: same refusals and same `check`, then write the plist and enable it without starting.
   The linger step becomes a line saying the service runs only while the user is logged in.
10. `start` and `restart`: run the local check with the plist's environment, then load the job
    and watch it for 5 seconds. A job that has exited and waits for its next start is a failure,
    as one waiting out `RestartSec` is on Linux. A failure prints the end of the log file, not
    a journal.
11. `stop` unloads the job and leaves it enabled. `remove` unloads it and deletes only the plist.
12. Refuse with a clear message where there is no desktop session, such as an SSH-only login.
13. `add-repo` asks launchd whether the service is running before it prints its restart hint.
    Left as it is, `systemctl` cannot run on macOS and the hint never prints.
14. Give the help and messages that name systemd their macOS wording, chosen by `sys.platform`.
15. New tests in `tests/service/` drive the launchd modules against a fake `launchctl`.
    The systemd tests that call a module directly do not change and run on both systems:
    they patch `systemd.run_command` and never reach the platform choice.
16. The three test files that go through `cli.main` change:
    - `tests/service/test_init_journey.py` fakes only `systemd.run_command` and expects a
      systemd unit. It runs on Linux only and skips elsewhere with its reason. A launchd twin
      with a fake `launchctl` runs on macOS only.
    - `tests/service/test_add_repo_command.py` fakes the host's adapter, and takes the question
      it expects `add-repo` to ask and the restart line it expects from the platform.
    - `tests/cli/test_unconfigured_launch.py` takes the `init` and `remove` help lines it
      expects from the platform. The rest of it runs on both systems.
17. Docs: a macOS section in `docs/configuration/operations.md`, the module inventory in
    `docs/architecture/platform-modules.md`, and a note in `docs/security.md`.

## Risks

- A stop by signal exits 130 or 143, which launchd reads as a failure and restarts.
  So `stop` must unload the job, never signal it.
- A LaunchAgent cannot read `~/Documents`, `~/Desktop`, or `~/Downloads` without a privacy grant.
  Clones and `WORKTREES_DIR` must sit elsewhere. `~/Developer` is fine.
- A sleeping MacBook polls nothing.
- Claude Code keeps its sign-in in the login Keychain, reachable only from the desktop session.

## After this: 6Money on the Mac (a separate issue)

- The app is `geserdugarov/6Money`, checked out at `../6Money`: SwiftUI over a portable Swift
  package and SQLite. It is at the planning stage, with fixtures and no code yet.
- Its plan does every change on Kubuntu and leaves the Mac work to sessions run by hand.
  With the orchestrator on the Mac, its `scripts/mac-verify` can be the `VERIFY_COMMANDS` entry.
- That needs full Xcode and a pinned XcodeGen on the service's `PATH`.
  This Mac has only the Command Line Tools, which cannot build for iOS.
- Its Simulator tests need the desktop session, which is why the service is a LaunchAgent.
- Agents already run without a sandbox, so `xcodebuild` and the Simulator are reachable.
- An agent's worktree holds tracked files only. The ignored `tmp/` screenshots are not in it,
  and `../4Money` does not resolve from it. So a 6Money issue describes a screen in words, with
  invented data, and never attaches the private screenshots or the CSV.
- 4Money is a GPL-3.0-or-later Android app: a reference for behaviour, not a source to copy.
- Raise `AGENT_TIMEOUT` and `VERIFY_TIMEOUT` for Xcode builds, and give each worktree its own
  derived-data path. `MAX_PARALLEL_ISSUES_PER_REPO` is 1 by default, which suits one Simulator.
- Signing and the TestFlight upload stay with you, by hand, as the 6Money plan already says.

## Issue draft

**Title:** Support running the orchestrator on macOS

**Problem.** The orchestrator is documented and tested for Linux only. On macOS the service
commands fail because they call `systemctl`, `loginctl`, and `journalctl`, and no CI leg proves
that the poller works there.

**Goal.** An operator can install, configure, and run the orchestrator on macOS on Apple silicon:
in the foreground, through `run.sh` from a source checkout, and as an installed per-user service.

**Requirements.**

1. The test suite passes on macOS. A test that needs a Linux-only facility skips with its reason.
   A test that drives the systemd service through the command line runs on Linux only, and its
   launchd counterpart runs on macOS only.
2. CI runs the suite on a macOS runner beside the Linux legs.
3. `chipping-orchestrator run` and `run.sh` work on macOS, on a documented minimum release.
4. `init`, `start`, `stop`, `restart`, `status`, and `remove` manage a launchd LaunchAgent on macOS
   and keep their Linux meaning. `init` installs and enables without starting. `start` and
   `restart` first run the local check in the service's own environment. `stop` leaves the
   service enabled. `remove` deletes the service definition and nothing else. `add-repo` still
   says when a running service needs a restart. Each command's help names the service manager
   of the system it runs on.
5. A stop is graceful: launchd waits longer than `SHUTDOWN_GRACE_SECONDS` before it kills the job.
6. The service restarts after a failure and does not restart after `stop`. launchd starts it at
   most once every 30 seconds. That limits how often it starts and is not a pause after each
   failure: a poller that fails after running longer than 30 seconds restarts at once.
7. Linux behaviour, output, and file locations do not change. The installed settings, token, and
   log paths are the same on macOS.
8. The docs name macOS as supported and say how the service runs there: only while the user is
   logged in, where its logs are, how restarts are paced, what sleep does, and which parts stay
   Linux-only.

**Out of scope.** Container deployment under `docker/`, the fuzz group, the host-records transfer
procedures, Windows, anything specific to Xcode or iOS, and new dependencies.

**Acceptance.**

- CI is green on the macOS and Linux legs.
- On a Mac, `init`, `start`, `status`, `restart`, `stop`, and `remove` work in that order, and the
  started poller completes a tick.
- No persisted format changes (C-03), each issue still has one orchestrator writer (C-05), and
  tokens still never load from `.env` (C-11). Pollers that share one explicit `WORKTREES_DIR`
  still run side by side on the Mac, such as `run --once` beside the service.

**Suggested split.** Two children. The first makes the suite, `run.sh`, CI, and the requirement
docs work on macOS. The second adds the launchd service commands with their tests and operator
docs, and depends on the first.
