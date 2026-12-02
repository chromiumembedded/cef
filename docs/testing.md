# Testing CEF

Use the existing [ceftests instructions](../tools/claude/CLAUDE_TEST_INSTRUCTIONS.md)
for native build and launch commands, test modes, fixtures and debugging.
Follow [tools/AGENTS.md](../tools/AGENTS.md) for generator coverage and Python
test commands, and the [coverage guide](../tools/claude/CLAUDE_COVERAGE_INSTRUCTIONS.md)
when measuring native coverage. This guide owns coverage selection and reporting.

## Choose test coverage

- **Inspect existing coverage first.** Read the affected implementation,
  callers, tests and build definitions. Extend the test that owns the behavior;
  add coverage for distinct regressions where useful. Preserve existing test
  names, filters, assertions and platform conditions unless the change requires
  updating them.
- **Use focused checks.** Prefer deterministic readiness signals over sleeps.
  Weigh runtime, compute and peak disk costs against coverage gained; avoid
  redundant tests and unjustified platform or configuration matrices.
- **Separate validation levels.** Syntax checks, generated-output comparisons,
  compilation, native runtime tests and distribution checks establish different
  things. Documentation-only changes need link, anchor and whitespace checks,
  without a native rebuild.

## Run tests

- **Use the owning workflow.** Follow the references above for commands and
  setup. Build affected native targets in the configured output directory and
  exercise relevant browser styles and platform paths. For API changes, apply
  [API compatibility coverage](api_versioning.md#test-coverage). For Chromium
  updates, follow the [update validation](chromium_update.md).
- **Check the environment and outputs.** Confirm working directory, source and
  build identity, test discovery, required desktop session and runtime libraries.
  Follow checkout instructions for execution permissions; when tests require
  execution outside an agent sandbox, request that mode from the outset.
  Check exit statuses and verify that the selected tests actually ran.
- **Exercise tooling directly.** Check affected options, errors and generated
  output, plus the path that consumes it. Mocked tools and simulated targets
  do not establish native platform support.
- **Keep runs isolated.** Coordinate shared outputs and caches with active
  work. Use task-owned runtime profiles where needed and remove them after
  their last consumer. Check space before large downloads or additional builds.

## Report results

Record commands, exit statuses, source/build identity, CEF and Chromium versions,
operating system, architecture, configuration and toolchain. State observed
behavior and test counts. Distinguish passed, failed, skipped, blocked and
not-run checks. Recheck sandbox or display failures in the required host
environment before treating them as product defects. Compilation does not
establish runtime behavior, and success on one platform does not qualify others.
