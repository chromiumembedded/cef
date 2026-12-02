# Execution plan guidance

Use this guide when writing a plan that another contributor or agent will
execute, review and resume across sessions. Follow the applicable checkout
instructions, [contribution guidance](../CONTRIBUTING.md) and [AI
policy](../AI_POLICY.md). Keep task-specific plans, machine inventories,
execution logs and review records in ignored local storage such as `tmp/`.
Public guides describe reusable workflows and verified product behavior.

## Put resumption and current status first

Begin with a short resumption guide and a current-status block. Give an exact
startup prompt, for example:

> Read the first ~90 lines of `tmp/example-plan.md` and continue execution.

Choose a line budget that includes the essential handoff information and check
that it still fits after edits. Those opening lines must identify:

- The objective, execution boundary and important constraints.
- The active phase, next concrete step and unresolved blockers.
- Planning readiness, pending human decisions and recorded interface approvals.
- Completed checks, their evidence and work that has not run.
- Existing source changes and the snapshots covered by prior reviews.
- Relevant logs, artifacts and any processes still running.
- Where to read the active phase, standing rules and acceptance criteria.

On resumption, inspect checkout status and existing evidence before continuing.
Reuse completed checks only while their evidence and inputs remain valid.
Reconcile ownership, unfinished changes, active workers/processes and handoffs
before reassigning work; transfer ownership explicitly rather than assuming a
worker stopped. Date the status block and update it with the cursor and
evidence references before each handoff; include exact commands and diagnostics
for interrupted work.

## Define scope, baseline and completion

State the intended result and observable completion criteria. Separate required
local coverage from optional compatibility matrices, future work and excluded
platforms or tools. Identify the source revision and relevant toolchain,
dependency and artifact identities; distinguish initial observations from
current verification.

Name the existing working implementation that owns shared behavior. Resolve
unintended inconsistencies against that baseline and record intentional
differences with their reasons. Platform-specific mechanisms do not by
themselves justify different public contracts. Preserve support outside the
validation matrix without claiming to have tested it.

Make the execution boundary explicit. For a local-only plan, permit local
edits, builds, tests, reviews and artifact creation while excluding pushes,
uploads, publication and CI triggers. List any additional exclusions, such as
secret retrieval or notarization requests. Dependency downloads are distinct
from uploads. Future CI commands are reference material, not authorized local
actions or completion requirements.

Resolve routine choices from repository guidance, implementation and available
tools. Record defaults instead of leaving avoidable alternatives throughout the
plan. Distinguish missing prerequisites and unknown test results from decisions
requiring discussion.

Keep feature scope within what was approved during planning. Before adding or
expanding features, obtain follow-up human approval and update the plan's
scope, acceptance criteria and validation steps. A reviewer suggestion or a
newly discovered opportunity does not authorize that expansion. Pause the
proposed expansion while continuing independent approved work.

In-scope bug fixes, tests, documentation and routine implementation adjustments
needed to deliver the approved behavior may proceed without renewed scope
approval. The separate human approval requirement for public API, ABI or build
interface changes still applies, including when a bug fix requires one. Flag
unrelated defects and proposed enhancements separately rather than folding them
into execution.

## Require human approval for public interface changes

Apply the [public interface approval
requirement](../CONTRIBUTING.md#code-changes). Record each proposed contract,
compatibility impact, validation plan and human decision. An earlier explicit
request for that specific change can supply approval. Approval checkboxes
record resolved decisions; they do not defer known decisions to execution.

A plan is ready only when its scope, acceptance criteria, known interface
approvals and significant-phase review gates are resolved. Keep pending
decisions visible in the opening status. If a new interface decision arises,
update the plan and approval record before resuming affected work; independent
approved work may continue.

## Organize concrete phases and checks

Order phases by their dependencies. For each significant phase, specify its
inputs, maintained files or interfaces affected, actions, validation commands,
expected results, outputs and review gate. Include failure and cleanup
behavior.

For parallel assignments, the models below are illustrative examples. Agents
may choose, adapt or combine approaches to suit the work, provided the plan
preserves the ownership, dependency, human approval, testing, independent
review, evidence and cleanup requirements in this guide. Document the chosen
approach. Compatibility does not authorize execution or delegation, guarantee
capacity or require concurrent execution; the plan must also work serially. Set
concurrency from host and agent capacity, allowing for coordination and
independent review.

Give each assignment a stable ID, owner, baseline, dependencies, permitted
edits, acceptance checks, test identities, build/test commands and evidence
location before dispatch. Include shared infrastructure, consumers and
integration in the work inventory. Keep one authoritative local ledger linking
assignments to their state, implementer, reviewer and handoff records. Record
blockers with their owner, affected dependents and exact unblock condition.
Continue eligible independent work; retry blocked work after a relevant change.

Release dependencies only after prerequisite checks and independent review
pass. Record deliveries against exact snapshots and reassess checks affected by
changed dependencies, consumers or conflict resolutions. Keep task gates
separate from final checks of the combined result, including affected
discovery, packaging and consumer paths. Never reclassify a failing required
check as optional.

Use checkboxes for concrete deliverables, implementation steps and verification
gates that can actually be completed. Ordinary bullets or prose express
standing rules, reference facts and recurring procedures. Do not turn every
instruction into a permanent unchecked task. Conditional tasks need an explicit
condition and a recorded not-applicable disposition when appropriate.

Turn [coverage selection](testing.md#choose-test-coverage) into
concrete plan steps: identify the existing test owner, proposed coverage,
discovery and setup checks, validation commands, cost trade-offs and remaining
limits. Schedule formatting, affected GN/Ninja builds, tooling checks and native
runtime checks as separate gates where applicable. Use the [build
instructions](master_build_quick_start.md) for platform commands rather than
maintaining another command inventory.

Commands must reflect the actual supported interfaces. Pass tool selections
through command-line options and configuration fields, including nested
consumers, rather than masking missing propagation with global environment
overrides. Verify effective configuration as well as argument construction.
When a plan introduces an approved interface, label commands using it as
pending that implementation and place them after its implementation and test
steps. Avoid setup that the workflow does not need, such as a Python virtual
environment when no Python packages are installed.

Record the host, desktop and library prerequisites for each check under
[testing guide](testing.md#run-tests). Use existing
dependency configuration and caches unless evidence justifies a change.

## Plans compatible with parallel worktrees

A plan is compatible with parallel worktrees when it divides into independently
buildable and testable workstreams with agreed interfaces and explicit
integration points. Each workstream uses its own checkout, branch and build
output directory, allowing its sources and generated outputs to evolve without
changing another workstream's validation
snapshot. Choose this model when prerequisites are stable and results can be
delivered as discrete changes.

Record each workstream's worktree, branch, base revision and delivery revision
in the assignment ledger. A tightly coupled sequence of shared-contract changes
still needs dependency coordination despite isolated edits.

Choose and document a coordination model. Separate worktrees isolate edits;
they do not determine how work is assigned or integrated. Options include:

- **Central coordinator:** one owner assigns workstreams, approves dependency
  readiness and schedules deliveries, with integration owned or delegated by
  that coordinator. This suits workstreams needing active scheduling.
- **Independent owners with an integrator:** owners work against agreed bases,
  contracts and acceptance criteria, then deliver reviewed changes to a named
  integrator. This suits stable boundaries with little day-to-day interaction.
- **Staged handoffs between owners:** each prerequisite owner delivers an
  approved revision that dependent owners explicitly incorporate before
  proceeding. Name an owner for each handoff and for final integration. This
  suits dependency chains with parallel branches between delivery gates.

For any model, record who assigns work, resolves cross-workstream questions,
releases dependencies and accepts deliveries. Define the shared status record,
reporting checkpoints and escalation path, including who contacts a blocked
owner and who may reassign work. Coordination can use a lead session, durable
handoff records or change requests; it need not rely on a continuously active
coordinator.

Name an integration owner and destination, delivery order and responsibility
for resolving conflicts. Identify overlapping source changes and contract
assumptions up front, even though the workstreams edit separate copies. Specify
how approved prerequisite changes reach dependent worktrees. Apply the phase
and integration gates defined above.

Worktrees can still share Git metadata, external caches, credentials and host
resources. Isolate outputs and coordinate operations that can interfere.

## Plans compatible with single worktree coordination

A plan is compatible with single worktree coordination when contributors or
agents can execute eligible tasks concurrently in one shared checkout through
disjoint source ownership, explicit dependency gates and coordinated access to
shared files and outputs. All contributors see the same working-tree changes;
validation therefore needs a stable snapshot agreed with other active writers.

Use one coordinator to own scheduling, the assignment ledger and dependency
release. Dispatch only dependency-independent tasks with disjoint write paths.
Requests for shared-file edits go through the coordinator. Track explicit
states such as pending, in progress, awaiting review, changes requested,
blocked and complete; preserve a blocked task's previous state for resumption.

Separate source ownership from output reservations. Give shared C++
interfaces, build configuration and common entrypoints one owner unless
ownership is explicitly transferred. Disjoint source files can still share
compiler, installer, test, staging or packaging outputs. Serialize operations
using shared outputs and reserve those paths for their full use, including
review and cleanup. Run checks against a stable source snapshot; reserve
affected source paths against edits during validation as needed. Never clean
another assignment's active output.

Record reservation owner, paths, operation, start time and process identity
when available. Coordination records are not operating-system locks: verify
actual agents and processes before releasing reservations, replacing workers or
cleaning outputs. A shared infrastructure failure pauses affected writers until
its repair is checked and reviewed.

## Keep evidence and claims precise

Record command, exit status, interpreter/toolchain, test counts,
source/artifact identity and evidence path for each verification gate. Keep
passing, failing, blocked, skipped and not-run results distinct. Check
discovery and unexpected skips; an aggregate success or zero-test invocation
does not establish coverage.

Distinguish syntax checks, mocked tests, compilation, native runtime execution,
packaging and signed-release qualification. A fallback check must state both
what it establishes and what remains untested. Link to the owning compatibility
guidance instead of duplicating its requirements.

For artifact handoffs, specify contents, inventories, checksums, provenance and
consumer prerequisites. Rehearse extraction and consumption from a separate
local directory without producer-only paths. Mark provisional candidates and
recreate final artifacts after relevant source or shipped documentation
changes. Preparing a handoff does not imply uploading it or qualifying future
CI.

## Require independent phase review

End each significant phase with an independent checkpoint following [review
guidance](review-guidance.md), which owns reviewer independence, coverage
assessment, findings and verdicts. Give the reviewer the exact snapshot,
acceptance criteria, diff, baseline references and validation evidence. Resolve
blocking findings, rerun affected checks and obtain approval of the resulting
snapshot before declaring the phase complete or releasing dependent work.

Limit repeated review/fix cycles. If the third independent review of a phase or
the same unresolved issue still requests changes, stop that loop and pause
dependent work. Record attempted fixes, recurring findings and evidence, then
obtain a broader independent architectural review of the approach, component
boundaries, assumptions and acceptance criteria. Do not reset the count by
renaming the phase, switching reviewers or splitting the same unresolved issue.

Resume only after that review establishes a concrete, bounded correction and
validation plan within the approved scope. Seek human input if the review
cannot resolve the issue, reviewers disagree on the contract, or the correction
exceeds approved scope or architecture. Human input may also be requested
immediately when the decision needs it; broader review cannot supply human
approval for scope or interface changes.

Save local review records with the reviewed identity, findings, dispositions
and verdict. Preserve earlier rounds for follow-up review.

## Budget disk space and clean up throughout

Check free space before large downloads, extractions, builds and packaging
operations. Estimate peak usage, including simultaneous archives, extracted
inputs and temporary copies, and choose a reserve appropriate to the host.
Split large phases when necessary without dropping required coverage.

Record each task-created artifact's owner, remaining consumers and cleanup
point in the plan rather than a redundant tracking file. Include worktrees,
builds, archives, test workspaces, app copies and profiles. Save logs and
reports outside disposable workspaces, preserving command failures when logging
through pipelines. Retain intermediates only while investigation, review or
another consumer needs them; export necessary evidence and remove them after
last use.

Planning documents, handoff notes, review records and evidence summaries may
remain for manual removal after completion. This allowance does not extend to
large temporary artifacts they reference.

Protect source, unrelated artifacts and user-owned caches. Verify ownership and
that no active process or mounted volume uses a path before removing it. Finish
with the required deliverables, concise evidence, explicitly justified retained
inputs and a final disk-usage report.

## Include documentation and final handoff

List documentation affected by the delivered behavior, including setup, public
interfaces, examples, tests, runtime layouts and platform qualification.
Apply [documentation guidance](../CONTRIBUTING.md#documentation) for content,
factual checks, links and formatting. Regenerate packaged documentation through
its owning tools, repack affected deliverables and verify that local plans,
logs and private operational details are excluded.

End with the final acceptance checks, independent review, artifact locations,
remaining limitations and cleanup checkpoint. Keep future or excluded work
clearly separate so a completed local plan has a concrete stopping point.
