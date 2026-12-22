# Issue #2401: repository architecture boundary checks

## Agreement and scope

The issue thread explicitly confirmed shared understanding and requested this
plan after settling the following design. The original issue title, "Add
ast-grep rules", no longer describes the chosen mechanism.

- **Protect this repository's contributors and CI.** Scan this repository's production source. Do
  not distribute policies to watched repositories or add runtime enforcement.
- **Add architectural protection.** Protect existing ownership and execution contracts; do not turn
  this into formatting, generic lint expansion, or a codemod project.
- **No new tool; close the boundaries in `tests/repository`.** Use the standard-library AST and
  existing test infrastructure. Add no ast-grep dependency, rule configuration, installer, separate
  checker command, or CI job.
- **Cover configuration reads, charged agent launches, and workflow-label mutation.** Keep these
  focused checks together with the existing architectural tests. Broader analytics and
  compatibility-review ideas are deferred.
- **Authorize label operations and guard overrides by specific function, and reject unused
  exceptions.** No module-wide or package-wide permission and no historical exemption left behind
  after its use disappears.
- **Match any call passing the `guarded` keyword.** The permission check applies regardless of the
  callee spelling or keyword value. Checking only `guarded=False` is insufficient.
- **Add a `subprocess` import boundary to the launch check.** No module under `workflow/`,
  `github/`, `observability/`, `scheduler/`, `config/`, or `skills/` may import `subprocess`, at any
  scope. The three existing launch hops alone do not catch a direct CLI launch.

These are ordinary failing repository tests, collected by the existing required
CI job. There is no advisory rollout, blanket baseline, or automatic source
rewrite. This commit records the design only; implementation follows separately.

This file is the agreed implementation handoff for the issue. As required by
[AGENTS.md](../AGENTS.md), `plans/` remains working notes: the issue agreement and
[contracts](../docs/contracts.md) own the decisions and guarantees. Production
code, tests, comments, and commit messages must not cite this plan as a contract.

## Repository evidence

All local source observations below were checked at
`8e04ff2c43b93aca474e90b98cc165c14249219a`. Historical commits explain the decisions
the new checks protect; the current paths are authoritative for implementation.

- [docs/contracts.md](../docs/contracts.md), C-02, C-13, and C-15

  Label writes preserve other labels, consumers read settings through `orchestrator.config`, and
  agent launches must not evade lifetime charging. C-03 preserves current public surfaces and
  persisted formats.

- [layout_test_support.py](../tests/repository/layout_test_support.py),
  [import_test_support.py](../tests/repository/import_test_support.py), and
  [test_source_reading.py](../tests/repository/test_source_reading.py); `385dac609`

  Existing readers discover production modules from disk, parse source, retain original imported
  targets despite aliases, and inspect deferred as well as immediate imports. Reader fixtures
  already distinguish functions, methods, class bodies, guarded imports, and relative imports.

- [test_layering.py](../tests/repository/test_layering.py); `385dac609`

  Existing policy uses narrow exceptions and fails when an exception becomes unused. Relative
  production imports are already rejected. Reuse these conventions rather than building a general
  policy engine.

- [config/__init__.py](../orchestrator/config/__init__.py) and
  [test_reload.py](../tests/config/test_reload.py); `035ab1e10`

  Reload rebinds resolved values on the same configuration module. Importing a setting into a
  consumer can retain an earlier binding. Configuration types, helper owners, and public exports
  remain legitimate.

- [test_agent_spawn_boundary.py](../tests/repository/test_agent_spawn_boundary.py); `f7df36e60`,
  extended for Antigravity in `334a0ef5e`

  The existing check limits references to three launch hops and checks the tracked call and charge
  ordering. Its expression-name reader does not inspect import aliases, so a renamed direct import
  is an additional source form to cover.

- [github/issues.py](../orchestrator/github/issues.py),
  [github/label_moves.py](../orchestrator/github/label_moves.py), and
  [labels-and-state.md](../docs/state-machine/labels-and-state.md#typed-states-and-the-transition-guard);
  `212eb851e`, `7dd8f8850`

  The label owners validate names, apply transition policy, update the issue's cached labels, and
  emit the stage event. Additive moves preserve concurrent operator holds. Three documented recovery
  writes intentionally override transition checking.

- [github/pull_requests.py](../orchestrator/github/pull_requests.py)

  Adding a PR label is a legitimate raw label operation with its own owner. A ban on every label
  call outside issue relabeling would be wrong.

- [agents/processes.py](../orchestrator/agents/processes.py) and
  [git/verification/process.py](../orchestrator/git/verification/process.py); verification added in
  `b33c1ecc9`

  Process owners provide registration, process groups, and bounded cleanup. Verification
  deliberately uses a shell. The agreed restriction is on imports in six named packages, not every
  subprocess use or shell invocation in the repository.

- [.github/workflows/ci.yml](../.github/workflows/ci.yml), [pyproject.toml](../pyproject.toml);
  Poetry adoption in `7063085e7`

  The existing required job runs pytest over `tests` on Python 3.12, 3.13, and 3.14. These checks
  need neither a dependency nor CI wiring changes.

A read-only AST inventory of all 1,073 production Python files at that revision
found no direct imports of uppercase configuration values or configuration
wildcards, no `subprocess` imports in the six restricted packages, four raw
label-operation calls, and three calls with an explicit `guarded` keyword.
The latter two inventories are recorded below. This inventory is evidence of
the current source, not a run of the proposed checks.

## Chosen design

### Ownership of the checks

`tests/repository` owns the policies, source inspection helpers, diagnostics,
and reader examples. Discover all Python modules under `orchestrator/`, including
initializers and newly added modules; do not keep a manually maintained list of
files to scan. Inspect every scope, including imports and calls in functions,
methods, conditional blocks, and classes. Test fixtures and GitHub doubles may
continue to exercise low-level owners directly: they are not production subjects
of these restrictions.

Reuse the existing import and layout readers. Any additional call-owner reader
should remain small and local to the repository tests. Inspect source without
importing or executing production modules, resolving operator configuration, or
starting subprocesses. Source read and parse failures must fail the check rather
than silently dropping a file. Failure messages should identify the source
location, operation or imported target, and the ownership rule that was broken.

### Configuration reads

Reject direct imports of resolved setting values from `orchestrator.config`,
including renamed imports, multiple imported names, and wildcard imports.
Renaming a setting or moving the import into a function does not change the
policy. Classify the configuration surface without loading its environment;
avoid maintaining a second manually copied catalogue of setting values.

Allow importing the configuration module, its defining helper modules and types,
and reading values through the configuration module where needed. For example,
`config.AGENT_TIMEOUT` remains the intended access, while importing
`AGENT_TIMEOUT as timeout` into a consumer is rejected. Preserve existing public
exports and the reload/patch behavior. This is an import boundary, not a new
general analysis of every possible cached value or function default.

### Charged launch path

Extend the existing launch-boundary check with original import targets so that
renamed imports cannot hide a restricted entry. Retain the current checks of
references, the unique tracked call, and charge-before-launch ordering.

| Restricted entry | Permitted production references/imports |
| --- | --- |
| `run_subprocess` | The `agy`, `claude`, and `codex` backend owners under `orchestrator.agents.backends`. |
| `run_agy`, `run_claude`, `run_codex` | `orchestrator.agents.runner`. |
| `run_agent` | `orchestrator.workflow.engine.usage`, plus the existing public re-export in `orchestrator.agents`. |

The actual tracked call stays inside `_run_agent_tracked`.

Separately, reject imports of the standard-library `subprocess` module or its
members anywhere below these production package roots:

- `orchestrator/workflow/`
- `orchestrator/github/`
- `orchestrator/observability/`
- `orchestrator/scheduler/`
- `orchestrator/config/`
- `orchestrator/skills/`

Cover plain and aliased imports, `from subprocess import ...`, multiple names,
wildcards, and imports nested in any scope. There is no exception for importing
only an exception class, using `TYPE_CHECKING`, or deferring an import. Match
module boundaries exactly so a different module with a similar prefix is not
mistaken for `subprocess`.

This additional boundary catches a stage that starts a CLI directly without ever
naming one of the three launch hops. It grants no new permission elsewhere;
existing agent, git, runtime, and service process responsibilities keep their
current checks. No global ban on subprocesses or `shell=True` is introduced.

### Label-operation owners

Raw label mutation through the following APIs belongs to the exact functions
below. Represent permission per operation and qualified function identity,
including the containing class for methods.

- `set_labels` in `orchestrator.github.issues.set_workflow_label`
  - Validates and replaces the workflow labels while preserving repository labels, maintaining the
    cache and event.
- `add_to_labels` in `orchestrator.github.label_moves.move_workflow_label`
  - Adds the destination before removing replaced workflow labels, preserving concurrent holds.
- `remove_from_labels` in `orchestrator.github.label_moves._taken_off`
  - Removes only a named replaced label and handles an already-removed label.
- `add_to_labels` in `orchestrator.github.pull_requests.GitHubPullRequestMixin.add_pr_label`
  - Legitimate PR metadata operation.

Do not grant all functions in any of these modules the same permission. A
sibling function, nested function, method, or similarly named function in
another module has a different identity. Source inspection must not attribute
a nested callable's operation to an approved outer function. A permission whose
corresponding operation disappears must fail as unused, as must a newly observed
owner outside this list.

Preserve the child-creation path, which validates birth labels in its existing
GitHub owner. Preserve ordinary issue closure and comment/body edits; this is
not a blanket ban on `.edit()` or every GitHub mutation. Existing behavioral
tests continue to verify the semantics inside the approved owners.

### Explicit guard overrides

Inspect every production call that supplies an explicit keyword named
`guarded`, regardless of the called function's spelling or the argument value.
`guarded=False`, `guarded=True`, `guarded=flag`, and `guarded=expression()` all
require the same function-level permission. An alias for the called method must
not evade this keyword-based check. A variable assignment named `guarded` or a
parameter declaration alone is not a call and does not count.

- `orchestrator.workflow.stages.decomposition.late_relabel._restore_decomposing_label`
  - Restore a live adjudication after a human relabels it.
- `orchestrator.workflow.stages.decomposition.late_sweep._kept_in_the_sweep`
  - Restore a closed cancelled owner to a label queried by cleanup.
- `orchestrator.workflow.stages.decomposition.late_cancellation_terminal._retired`
  - Move a cancelled owner to `rejected` once its obligations are settled.

Require both directions: every observed owner is permitted, and every declared
exception still contains the operation it permits. The other functions in these
modules receive no exception. An ordinary caller relies on the default guard
behavior rather than explicitly supplying even `guarded=True`.

## Failure, compatibility, and limits

A source violation, unreadable/unparseable production file, or unused exception
fails the repository tests and therefore the existing CI job. There is no
automatic repair or silent acceptance of unrecognized input. An intentional
ownership change must update the narrow policy and its evidence in the same
review; a moved operation does not leave permission at its old location.

The tests introduce no workflow state, persisted format, runtime hook, public API
change, or deployment migration. No current source violation requiring a
production rewrite was found in the confirmed inventories. If implementation
finds a valid source form the reader misclassifies, correct the reader and add a
counterexample; do not paper over it with a broad exception.

These are source regression checks. They do not prove arbitrary Python execution,
resolve dynamically constructed imports, or perform whole-program data-flow
analysis of reflective calls and expanded keyword dictionaries. The agreed
`guarded` check observes the keyword at the call site. Preserve behavioral tests
for charging, runtime transition decisions, recovery, label preservation, and
configuration reload. Keep these practical limits explicit rather than claiming
that syntactic checks provide a runtime sandbox.

## Research and alternatives

The thread examined actual ast-grep rules, fixtures, and CI use before choosing
the existing test suite. The useful findings carry over to AST tests:

- **Sentry Skillet**, examined at `69b74a14f5aadacf71ed4b4e3516d1e83b20993c`:
  its [subprocess timeout rule] distinguishes synchronous calls from asynchronous
  processes whose surrounding owner provides cleanup. Its [package scripts] and
  [CI] demonstrate integration into an existing gate. Here, protect the process
  boundary without imposing an incorrect timeout argument on every `Popen`.
- **Sentry Toolkit**, examined at `2f5996c0e7deef138f4ebe6fc0ea147ddd4dfb4e`:
  its [public-tool-list rule] makes surface expansion require an explicit policy
  edit. Its [contributor instructions] nevertheless direct new rules to Oxlint.
  Existing adoption alone did not justify another tool here.
- **Joshua David Thomas's Django rule pack**, examined at
  `e8107ab7e9cd423742e03a3d29fe5ec2e022c041`: its [query-ownership rule] and
  [fixtures] illustrate keeping operations with their owners and testing
  legitimate similarly named operations as counterexamples.
- **Overby's rule pack**, examined at
  `626838e4a597918e371be0de52b6ba9f4aadccb3`: its [secret-logging rule]
  deliberately avoids ambiguous identifiers such as `token` and `key`. Here,
  usage accounting makes such broad matching particularly unsuitable.

[subprocess timeout rule]:
  https://github.com/getsentry/skillet/blob/69b74a14f5aadacf71ed4b4e3516d1e83b20993c/rules/subprocess-needs-timeout.yml
[package scripts]:
  https://github.com/getsentry/skillet/blob/69b74a14f5aadacf71ed4b4e3516d1e83b20993c/package.json
[CI]:
  https://github.com/getsentry/skillet/blob/69b74a14f5aadacf71ed4b4e3516d1e83b20993c/.github/workflows/ci.yml
[public-tool-list rule]:
  https://github.com/getsentry/toolkit/blob/2f5996c0e7deef138f4ebe6fc0ea147ddd4dfb4e/ast-grep-rules/no-expand-top-level-tools.yml
[contributor instructions]:
  https://github.com/getsentry/toolkit/blob/2f5996c0e7deef138f4ebe6fc0ea147ddd4dfb4e/AGENTS.md
[query-ownership rule]:
  https://github.com/joshuadavidthomas/ast-grep-rules/blob/e8107ab7e9cd423742e03a3d29fe5ec2e022c041/rules/django-no-query-outside-models.yml
[fixtures]:
  https://github.com/joshuadavidthomas/ast-grep-rules/blob/e8107ab7e9cd423742e03a3d29fe5ec2e022c041/tests/django-no-query-outside-models-test.yml
[secret-logging rule]:
  https://github.com/overby-me/ast-grep-rules/blob/626838e4a597918e371be0de52b6ba9f4aadccb3/rules/rust-secret-in-log-macro.yml

### Alternatives considered

- **ast-grep or another external checker** — Explicitly rejected by the human decision; the existing
  AST readers and CI provide the needed integration.
- **A generic configurable policy engine inside the tests** — Unnecessary for these finite
  boundaries; keep focused checks and reuse small readers.
- **Replace the existing layering, launch-order, or behavioral tests** — Rejected: the new source
  forms add coverage rather than establish those existing guarantees anew.
- **Match only unaliased names or `guarded=False`** — Rejected: aliases and nonliteral argument
  values can hide the same boundary crossing.
- **Whole-module label/guard exceptions or unused exemptions** — Explicitly rejected; permission
  belongs to specific functions and must still be exercised.
- **Rely only on the three named launch hops** — Explicitly rejected: a direct `subprocess` import
  and CLI launch skips all three.
- **Global subprocess ban, shell ban, or mandatory timeout syntax** — Rejected: established process
  owners, including verification, legitimately use these APIs with their own lifecycle management.
- **Broader analytics-reader separation and generic security rules** — Deferred; worthwhile
  candidates require their own precision and ownership analysis.
- **Compatibility declarations frozen by a matching policy copy** — The unconventional
  review-trigger option was considered and deferred: it duplicates contract state while proving no
  migration safety.

## Risks and required evidence

- **Alias or deferred-import blind spot.** A forbidden setting, launch entry, or subprocess import
  passes after renaming or moving it into a function.
  **Required protection** — Reader examples covering aliases, multiple names, nested scopes, and
  original targets.
- **Exception inherited by the wrong callable.** A sibling or nested helper inside an approved
  module passes a forbidden label operation or guard keyword.
  **Required protection** — Qualified function identity and negative examples in the same module and
  under an approved outer function.
- **Stale permission.** Deleting or moving a permitted operation leaves an exception available to
  later code.
  **Required protection** — An unused-exception failure independent of the unexpected-owner failure.
- **Literal-only guard matching.** `guarded=flag` or `guarded=True` is accepted outside the three
  owners.
  **Required protection** — Match keyword presence and test multiple values and a renamed callee.
- **Overbroad operation matching.** Legitimate PR labels, child creation, configuration types, or
  allowed process owners fail.
  **Required protection** — Accepted counterexamples from those existing owners; no blanket
  GitHub-edit or shell ban.
- **A check silently stops inspecting source.** Newly added files or read/parse failures yield a
  green suite.
  **Required protection** — Automatic discovery, failing reads/parses, and fixtures that prove
  forbidden examples are observed.
- **Tests presented as semantic proof.** A green source check is mistaken for proof of correct
  recovery or charging under failures.
  **Required protection** — Retain the existing behavioral checks and state the bounded syntactic
  coverage.

## Implementation and validation plan

1. Read the current contracts and the
   [development conventions](../.agents/skills/develop/SKILL.md). Reconfirm the
   inventories against the implementation checkout if it has advanced. Do not
   turn incidental findings into unrelated production refactors.
2. Extend the existing source-reader coverage with the required adversarial and
   accepted examples. Reuse the import reader for original targets; add only the
   function-ownership inspection needed for the label and keyword checks.
3. Add the configuration-import boundary under `tests/repository`, preserving
   configuration module, helper, type, and public-export compatibility.
4. Extend `test_agent_spawn_boundary.py` for renamed imported entries and the
   `subprocess` prohibition in the six named package trees. Preserve its existing
   reference, tracked-call, and ordering assertions.
5. Add focused raw-label-operation and explicit-`guarded` checks under
   `tests/repository`, using the exact function permissions above and rejecting
   both unexpected and unused permissions.
6. Exercise the following acceptance cases through synthetic source examples
   and the real production tree. Do not launch an agent, contact GitHub, or start
   a subprocess to test a source restriction.

   - **Configuration**
     - **Must reject** — Direct setting imports, aliases, a setting among several imported names,
       wildcards, deferred imports.
     - **Must accept or preserve** — Configuration module reads, legitimate helper/type imports,
       reload and patching behavior.
   - **Agent entry ownership**
     - **Must reject** — Restricted imports under aliases outside the approved callers, direct
       references outside the callers.
     - **Must accept or preserve** — Existing backend dispatch, tracked invocation, and public
       facade export.
   - **Subprocess packages**
     - **Must reject** — Plain, aliased, member, wildcard, conditional, class-body, and deferred
       imports under each of the six roots.
     - **Must accept or preserve** — Legitimate imports in existing process-owning packages;
       unrelated names with a similar prefix.
   - **Label operations**
     - **Must reject** — A new owner, a sibling or nested callable inheriting permission, and a
       removed use leaving an exception behind.
     - **Must accept or preserve** — Each of the four observed operation/function pairs, PR metadata
       labels, child creation, unrelated body/state edits.
   - **Guard keyword**
     - **Must reject** — Any explicit `guarded=` value outside the three functions, including a
       renamed callee; unused exceptions.
     - **Must accept or preserve** — The three documented recovery owners; ordinary calls omitting
       the keyword; non-call assignments or declarations named `guarded`.

7. In the future implementation worktree, install the existing locked environment
   as required by the repository, then run focused and full checks in the
   foreground:

   ```sh
   env -u VIRTUAL_ENV -u CONDA_PREFIX poetry sync
   env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run pytest tests/repository
   env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run ruff check orchestrator tests fuzz .github/scripts
   env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run flake8 orchestrator tests fuzz .github/scripts --select=WPS
   env -u VIRTUAL_ENV -u CONDA_PREFIX poetry run pytest tests
   ```

   The existing CI matrix supplies Python 3.12-3.14 coverage. Its remaining
   required checks continue to run normally. No new dependency, CI lane, runtime
   setting, or production source change is planned.

No architectural questions remain open after the thread's explicit confirmation.
This plan does not claim that the proposed tests have already been implemented
or run.
