# Contributing to CEF

CEF is a volunteer-driven open source project. Contributions of all kinds are
welcome — bug reports, feature requests, code changes, unit tests, and
documentation improvements. All contributions are made under the
[BSD license](LICENSE.txt).

Please use the [question issue
template](https://github.com/chromiumembedded/cef/issues/new?template=question.md)
for general usage questions.

## Reporting Issues

Search for [existing issues](https://github.com/chromiumembedded/cef/issues)
before creating new ones. Each issue should:

* Include the CEF revision or binary distribution version.
* Include your OS and compiler version.
* For bugs, provide detailed steps to reproduce the problem.
* For features, describe why the feature is beneficial.

Vote for issues that are important to you. This helps with development
prioritization.

Report security vulnerabilities privately via
[GitHub Security Advisories](https://github.com/chromiumembedded/cef/security).
Do not file security issues in the public issue tracker.

## Development Setup

See the [Branches and Building](https://chromiumembedded.github.io/cef/branches_and_building)
page for instructions on downloading and building CEF source code. The
[Master Build Quick-Start](https://chromiumembedded.github.io/cef/master_build_quick_start)
guide covers the fastest path to a working build.

Use the [plan guidance](docs/plan-guidance.md) for work that needs an execution
plan or a handoff across sessions, and the [review guidance](docs/review-guidance.md)
for independent assessment. The [contributor guides](docs/README.md#contributor-guides)
index the supporting workflows.

## Submitting Changes

Create or find an appropriate issue for each distinct bug, feature, or change.
For large or architectural changes, discuss the approach in the issue before
starting work. Then submit a
[pull request](https://chromiumembedded.github.io/cef/contributing_with_git).

### Branch Targets

Submit changes against the current
[CEF master branch](https://github.com/chromiumembedded/cef/tree/master)
unless explicitly fixing a bug that only occurs in a release branch.

### Code Style

Follow the style of existing CEF source files. CEF uses the
[Chromium C++ style guide](https://chromium.googlesource.com/chromium/src/+/master/styleguide/c++/c++.md).
Follow the existing [formatting instructions](docs/contributing_with_git.md#coding-style)
and inspect the resulting diff. Markdown is checked manually under the
documentation guidance below.

### Code Changes

- **Approve public contracts first.** Changes to public C++ or C APIs, ABI,
  command-line options, build configuration contracts or documented behavior
  require explicit human approval of the contract, compatibility impact and
  validation plan before implementation. Resolve known changes during planning
  and record the decision. An earlier explicit request for that specific change
  can supply approval; general task authorization, plan acceptance and automated
  review do not substitute for it. Pause affected work for newly discovered
  changes and obtain renewed approval if the contract changes. Follow
  [API versioning](docs/api_versioning.md) for compatibility requirements.
- **Preserve platform behavior.** Keep shared code portable and preserve
  entrypoints, helper processes, thread requirements and object ownership.
  Trace callback and process changes through libcef, wrappers and client tests
  using the [architecture](docs/architecture.md) and
  [libcef guidance](tools/claude/CLAUDE_LIBCEF_INSTRUCTIONS.md).
- **Make failures actionable.** Explain what failed and include the affected
  file, operation or expected value. Preserve useful underlying errors, suggest
  recovery where possible and return a nonzero exit status from failing tools.
- **Preserve attribution.** Follow neighboring files' CEF copyright and BSD
  license headers. Use the creation year for new files; preserve upstream years
  and third-party notices. Keep shebangs and XML declarations first. Strict
  JSON, binaries and verbatim license texts retain attribution in accompanying
  licenses or upstream metadata. Source templates must retain appropriate
  headers in their outputs. Preserve vendored licenses and notices.
- **Edit maintained inputs.** Avoid hand-editing generated bindings, build
  outputs, caches or packaged copies. Follow the
  [translator documentation](tools/translator.README.txt) and
  [generator requirements](tools/AGENTS.md). Persist Chromium source changes in
  the owning CEF patches using the [patch workflow](tools/gpt/GPT_PATCH_INSTRUCTIONS.md).
  Follow the [Chromium update process](docs/chromium_update.md) for version updates.
- **Keep local artifacts untracked.** Exclude runtime profiles and generated
  outputs. Use ignored `tmp/` for task-local plans, logs and review records.
  Preserve unrelated working-tree changes and stage explicit paths.

### Commit Messages

Use an imperative one-line summary, such as "Fix crash in X", followed by a
blank line and a longer description of the problem, relevant context and
resulting behavior. Keep message lines within 72 columns for easier log viewing.

```text
Summary of change (one line)

Longer description of the change: why it is made, relevant context if
it is part of a series, previous behavior, and newly introduced
differences, as appropriate.
```

The imperative requirement applies only to the summary. Use present tense
in the body for the resulting behavior and test coverage, and past tense
for previous behavior.

Describe validation in past tense, reporting the checks actually performed
by the implementing contributor and their outcomes. Keep checks not run,
untested platforms, outstanding qualification and reviewer activity in
validation or review reports, outside the commit message.

Normally end the first line with `(fixes #x)` when the change resolves an issue
or `(see #x)` for related context in the CEF issue tracker. Put incidental issue
references in the body when they relate to only part of a larger commit.
Include meaningful validation and any required trailers, such as `Assisted-by`
under [AI_POLICY.md](AI_POLICY.md).

### Tests

Include new or modified unit tests as appropriate to the functionality. Bug
fixes should include a test that would have caught the bug. Follow the
[testing guide](docs/testing.md) for coverage selection, execution references
and reporting requirements.

### Keep Changes Focused

Each pull request should address a single concern. Do not bundle unrelated
refactoring, cosmetic changes, or feature work into the same submission.

## Documentation

- Keep checked-in Markdown useful to people using or developing CEF. Omit agent
  bookkeeping and review history. Keep internal CI details, endpoints,
  credentials and operational instructions in their owning repositories; use
  portable commands and neutral examples in public guides.
- Give each topic one authoritative location. Keep implementation details in
  comments beside the code and substantial runnable examples in maintained
  source files; link to them from guides. Extend existing guides under `docs/`,
  `tools/claude/` and `tools/gpt/`, keep the README as the overview and link
  upstream references. When consolidating, preserve unique facts and update
  links to moved content and heading anchors.
- Explain prerequisites, readiness checks, commands, expected outputs and next
  steps. Distinguish source-build, binary-distribution consumer and application
  runtime requirements. Describe automatic setup as automatic.
- Put the common, platform-neutral workflow first, followed by options, edge
  cases and labeled platform-specific instructions. State requirements near
  the start, once per guide, and qualify platform support explicitly.
- Use descriptive headings and one idea per paragraph. Use numbered lists for
  ordered steps, bullets for parallel facts and tables for comparisons. Keep
  explanations and command examples concise.
- Write plain, direct sentences. Define terms on first use and use them
  consistently. Use present tense for behavior, state availability separately
  and distinguish requirements, options and untested assumptions.
- Update documentation with the behavior it describes; TODOs do not replace
  instructions for delivered functionality. Verify commands, defaults, outputs
  and limitations against the implementation, and check links and whitespace.
  Documentation-only changes do not require a native rebuild.
- Wrap Markdown consistently with surrounding prose; the source formatter does
  not process Markdown.

## AI Policy

The use of AI and LLM tools is permitted under the conditions described in
[AI_POLICY.md](AI_POLICY.md).
