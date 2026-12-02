# Repository guidance

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [AI_POLICY.md](AI_POLICY.md) before
changing code or documentation. Use the [contributor guides](docs/README.md#contributor-guides)
for planning, review and validation. Preserve unrelated working-tree changes
and stage explicit paths.

## Build orientation

This repository builds CEF from source inside a Chromium checkout, normally at
`chromium/src/cef`. Follow the [master build quick start](docs/master_build_quick_start.md)
and [branches and building](docs/branches_and_building.md) for setup, platform
requirements and build commands. Confirm whether a command expects the CEF
root or the parent Chromium source root before running it.

- Use the configured GN/Ninja output directory and affected targets. Source
  builds and binary-distribution consumer builds have different workflows.
- For Chromium updates, follow [the update process](docs/chromium_update.md).
  The [GPT guides](tools/gpt/README.md) provide concise patch and build repair
  workflows; [the detailed agent guides](tools/claude/README.md) cover testing,
  libcef, client development and other specialized work.
- Follow [coding and formatting guidance](docs/contributing_with_git.md#coding-style).
  Keep build instructions in their owning guides rather than duplicating them.

## Source map

- [include/](include) defines public APIs; [libcef/](libcef) implements them.
  Consult [architecture](docs/architecture.md) and [API versioning](docs/api_versioning.md)
  before changing interfaces or process behavior.
- [libcef_dll/](libcef_dll) implements the C/C++ boundary and client wrapper.
  Follow the [translator documentation](tools/translator.README.txt) for
  generated bindings; edit maintained inputs and preserve customized bodies.
- [tests/](tests) contains `cefclient`, `cefsimple`, `cefsimple_capi` and
  `ceftests`. Read applicable directory guidance before editing them.
- [patch/](patch) stores Chromium integration patches. Persist affected Chromium
  source changes using the [patch workflow](tools/gpt/GPT_PATCH_INSTRUCTIONS.md).
- [tools/](tools) contains generators, packaging and development utilities;
  [tools/AGENTS.md](tools/AGENTS.md) owns generator-specific requirements.
- [docs/](docs/README.md) owns public guides. Keep task-local plans, logs and
  review records in ignored `tmp/`.
