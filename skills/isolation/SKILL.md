---
name: isolation
description: "[Internal protocol — leader-only. Not a user-invocable skill.] Defines role-specific inputs, work surfaces and native permission limits."
---
# Shared Skill: Two-Pipeline Isolation Protocol

This protocol governs how teammates are isolated from each other in the two-pipeline architecture. There are two levels of isolation: **worktree isolation** (filesystem-level) and **pipeline isolation** (information-level).

---

## Native dispatch

Pass each role only its permitted input paths and start a fresh conversation. This separates the messages sent to Planner, Builder, Simulator and Tester. Native Codex subagents inherit the Leader's filesystem permissions. Reviewer follows read-only instructions, and Leader saves the returned review. These are workflow rules and do not establish a separate filesystem boundary.

When a workflow requires writer worktrees, confirm that separate worktrees are provided and identify who can integrate their changes. Native dispatch creates, merges and cleans up no worktrees. Raise HOLD if required worktree or permission guarantees are unavailable.

## Pipeline Isolation (Information-Level)

The two-pipeline architecture enforces strict information barriers between the code pipeline and the test pipeline:

### Code Pipeline (builder)
- **Receives**: `spec.md` (from planner), `request.md`, `impact.md`
- **Never receives**: `test-spec.md`, `sim-spec.md`, `audit.md`, `simulation.md`
- **Produces**: `implementation.md`, code changes, unit tests

### Test Pipeline (tester)
- **Receives**: `test-spec.md` (from planner), `request.md`, `impact.md`
- **Never receives**: `spec.md`, `sim-spec.md`, `implementation.md`, `simulation.md`
- **Produces**: `audit.md`, validation evidence

### Simulation Pipeline (simulator) — workflows 11, 12 only
- **Receives**: `sim-spec.md` (from planner), `request.md`, `impact.md`
- **Never receives**: `spec.md`, `test-spec.md`, `implementation.md`, `audit.md`
- **Produces**: `simulation.md`, DGP code, simulation harness code

### Bridge (planner)
- **Receives**: `request.md`, `impact.md`, target repo read access
- **Produces**: `spec.md`, `test-spec.md`, and `sim-spec.md` (simulation workflows only)
- **Ensures**: all specs are independently sufficient — none requires reading another

### Convergence Point (reviewer)
- **Receives**: ALL artifacts from ALL pipelines
- **Only agent that sees all sides**
- **Verifies**: convergence, isolation integrity, and cross-consistency across all pipelines

### Isolation Enforcement

Leader is responsible for enforcing pipeline isolation at dispatch time:

1. When dispatching builder: include `spec.md` in the prompt, NEVER mention `test-spec.md` or `sim-spec.md`
2. When dispatching tester: include `test-spec.md` in the prompt, NEVER mention `spec.md`, `sim-spec.md`, or `implementation.md`
3. When dispatching simulator: include `sim-spec.md` in the prompt, NEVER mention `spec.md`, `test-spec.md`, or `implementation.md`
4. When dispatching reviewer: include ALL artifacts — reviewer is the convergence point

**Why**: If builder knows what tests will be run, it can "teach to the test" — passing validation without actually satisfying the requirement. If tester knows how the code works, it can't provide truly independent verification. If simulator knows the implementation details, it can't provide independent evaluation of finite-sample properties. The multi-pipeline design ensures adversarial verification: all sides must independently converge on the same correct result.

---

## Worktree Isolation (Filesystem-Level)

If the task requires separate Git worktrees, assign a supplied worktree to each writing role:

- **builder** — implements code and test changes
- **simulator** — implements DGP and simulation harness code
- **scriber** — updates documentation, examples, tutorials, and vignettes

Separate worktrees separate the checkout contents. The inherited sandbox still determines which paths each native agent can access.

## When NOT to Use Worktree Isolation

Do **not** use worktree isolation for non-writing teammates:

- **tester** (runs validation commands on the merged checkout — see timing note below)
- **reviewer** (reviews the evidence chain, never writes to the target repo)
- **planner** (produces spec artifacts, does not modify target repo files)
- **shipper** (interacts with the remote via git/gh commands on the main checkout)

### Tester Timing: Sequential After Writers

Tester is dispatched **after all writing teammates finish and their changes are present in the validation checkout**:

1. **Writing phase**: Builder (and simulator, in simulation workflows) implement within their assigned paths. In simulation workflows, builder and simulator run in parallel.
2. **Integration**: Confirm the writer changes are available in the validation checkout. Use the agreed integration process for separately provided worktrees.
3. **Validation phase**: Leader dispatches tester. Tester runs its validation commands in the **validation checkout** containing all new code.

The key principle: **writers finish first, tester validates the integrated result.** This eliminates the race condition where tester might validate pre-change code.

---

## Write Surface Enforcement

Every writing teammate receives an explicit **write surface** in its dispatch prompt. The write surface lists the exact files and directories that the teammate is allowed to modify.

### Rules

1. A teammate may **only** create, edit, or delete files within its assigned write surface.
2. **No two writing teammates may have overlapping write surfaces.** If builder owns `src/` and scriber owns `docs/`, neither may touch the other's directory.
3. If a teammate discovers that it needs to modify a file outside its surface, it MUST NOT do so. Instead, it appends a message to `mailbox.md` describing the needed change and continues with its own surface.
4. Only **leader** may mutate `status.md` and files under `locks/` (at `.repos/workspace/<repo-name>/runs/<request-id>/locks/`). Teammates must never write to these paths.
5. Teammates may write their own output artifact (e.g., `implementation.md`, `docs.md`) to the run directory. This is always within their allowed surface.

### Overlap Detection

Leader is responsible for ensuring non-overlapping surfaces before dispatch. If a request requires two writers to touch the same file (e.g., builder and scriber both need to edit a README that contains code examples), leader must serialize them: dispatch the first writer, wait for completion, then dispatch the second with the updated state.

---

## Writer Handoff

1. Verify the role has returned its actual output paths and any HOLD or BLOCK signal.
2. Confirm that the changed files match the assigned write surface and are available in the next role's checkout.
3. If the task uses separate worktrees, wait for the agreed integration before dispatching Tester or Reviewer. Raise HOLD when required integration cannot be verified.

---

## Summary

| Teammate | Pipeline | Writes to target repo? | Use separate worktree? | Receives |
| --- | --- | --- | --- | --- |
| planner | Bridge | No | No | request.md, impact.md |
| builder | Code | Yes | If required and supplied | spec.md (NEVER test-spec.md or sim-spec.md) |
| tester | Test | No (runs commands) | No | test-spec.md (NEVER spec.md or sim-spec.md) |
| simulator | Simulation | Yes | If required and supplied | sim-spec.md (NEVER spec.md or test-spec.md) — workflows 11, 12 only |
| scriber (scriber) | All | Yes | If required and supplied | ALL artifacts (reads everything to produce process record) |
| scriber (implementer) | Docs | Yes | If required and supplied | spec.md (NEVER test-spec.md) — replaces builder in docs-only workflow |
| reviewer | Convergence | No (reviews only) | No | ALL artifacts |
| shipper | — | No (git/gh commands) | No | review.md, credentials.md |
| leader | Control | No (runtime only) | N/A | ALL artifacts |
