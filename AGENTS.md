# StatsClaw-Codex — Agent Teams Framework for OpenAI Codex CLI

**StatsClaw-Codex** is the OpenAI Codex CLI port of [StatsClaw](https://github.com/statsclaw/statsclaw). It implements every capability of the upstream Claude Code plugin — the 9-agent workflow, the three-pipeline (code / test / simulation) isolation model, the brain knowledge system, issue patrol, simulation studies, workspace sync — on top of Codex CLI conventions (`AGENTS.md`, `CODEX_HOME`, role overlays, `codex exec` sub-invocation).

> Codex CLI reads this file automatically on session start. All protocol skills, agent definitions, profiles, and templates referenced below are loaded on demand.

@skills/statsclaw-protocol/SKILL.md

---

## Codex-Specific Execution Model

StatsClaw on Claude Code relies on the `Agent` tool for sub-agent dispatch, `AskUserQuestion` for pauses, and `Skill` for protocol loading. Codex CLI exposes a different surface, so the equivalent primitives are:

| StatsClaw-on-Claude | StatsClaw-on-Codex |
| --- | --- |
| `Agent` tool (dispatch teammate) | `scripts/dispatch.sh <role> <run_dir> [--worktree]` in legacy mode, or native `spawn_agent` with `agent_type="statsclaw-<role>"` |
| `isolation: "worktree"` frontmatter | Legacy dispatch creates and merges Git worktrees. Native dispatch uses the execution environment already available to the Leader. |
| `AskUserQuestion` | Leader prints a numbered-options question in markdown and pauses the session — the user replies in the next turn |
| `Skill` tool (invoke skill) | Reference the skill's SKILL.md path in the prompt; the model loads it via file read |
| `ExitPlanMode` | Not required — Codex does not have plan mode; leader prints the plan and proceeds on user approval |
| Plugin-mode `${CLAUDE_PLUGIN_ROOT}` | `${STATSCLAW_CODEX_ROOT}` (set by `setup.cmd start-native` or `setup.cmd start`) |
| Plugin-mode `${CLAUDE_PLUGIN_DATA}` | `${STATSCLAW_CODEX_DATA}` (defaults to `~/.codex/data/statsclaw/`) |
| `~/.claude/settings.json` `agent: leader` | `$CODEX_HOME/statsclaw-leader-v2.config.toml` |
| Claude Code slash commands | Plugin skills invoked with `$<name>` after explicit enablement |

**Native mode** is selected by `setup.cmd start-native`. The Leader is the interactive root thread. Spawn a named `statsclaw-<role>` subagent per assignment. Use `fork_turns="none"` when exposed by the tool, or `fork_context=false` with the V1 tool. Supply the framework path, role inputs, writable paths, and expected artifacts. Wait for real results before applying the workflow gates. The Reviewer returns its full review in its final message, and the Leader saves it as `review.md`.

Native subagents inherit the parent sandbox. The Reviewer follows read-only instructions, and pipeline rules separate the inputs the Leader sends. Native dispatch shares filesystem access and has no automatic worktree creation, merge-back or cleanup. Follow the [isolation skill](skills/isolation/SKILL.md) when a task requires stronger guarantees.

**Legacy mode** uses `scripts/dispatch.sh`. The wrapper:

1. Reads `profile` and `isolation` from `agents/<role>.md`. The selected profile overlay or an explicit `--model` supplies any role-specific model.
2. If `isolation: worktree`, creates a git worktree at `${STATSCLAW_CODEX_DATA}/worktrees/<role>-<request-id>/` and `cd`s into it.
3. Invokes `codex exec` with the selected profile, absolute `--cd`, and the role sandbox. The prompt is passed through stdin and references the agent instructions. Reviewer returns its Markdown through the CLI's final-message output while its session stays read-only.
4. For a worktree, verifies the writer commit and integrates it into the original target branch under a repository-level lock. When parallel writers have diverged, the dispatcher can create a merge commit. It removes the worktree only after confirming integration and checking for uncommitted files. Failed worktrees and dispatch logs stay available for recovery.
5. Returns the teammate's final artifact path(s) to the leader.

Use the selected dispatch mode wherever a workflow or skill calls for a teammate. In native mode, interpret `dispatch.sh` examples in older skills as legacy examples and apply the native dispatch rules above. The workflow gates and role responsibilities apply in both modes.

---

## Installation

On Windows, run the checkout's `setup.cmd start-native` from the target project. It installs the native roles into `CODEX_HOME/agents` and starts Leader. `setup.cmd native` installs the roles without starting a session. For legacy Bash mode, use `setup.cmd` to configure the role overlays and `setup.cmd start` to launch. See the [README](README.md).

---

## Entry Point

When a Codex session starts with this `AGENTS.md` loaded, the active agent is **leader**. The leader's full contract is in `agents/leader.md`; the orchestration protocol, hard gates, state model, signal handling, workflow catalog, and dispatch rules live in `skills/statsclaw-protocol/SKILL.md` (imported above).

Read `agents/leader.md` before doing anything. Then follow the **Mandatory Execution Protocol** in the protocol skill — it applies verbatim with the Codex adaptations listed above.

---

## Workflow Catalog (Codex Edition)

Identical to upstream StatsClaw. See `skills/statsclaw-protocol/SKILL.md` for the full catalog.

| # | Name | Trigger | Agent Sequence |
| --- | --- | --- | --- |
| 1 | Code Change | Code modification | `leader → planner → builder → tester → scriber → [distiller]? → reviewer` |
| 2 | Code + Ship | Code modification + push | `leader → planner → builder → tester → scriber → [distiller]? → reviewer → shipper` |
| 3 | Docs Only | Documentation-only changes | `leader → planner → scriber → reviewer` |
| 4 | Issue Patrol | Scan + fix multiple issues | `leader → /patrol → per issue: planner → builder → tester → scriber → [distiller]? → reviewer → shipper` |
| 5 | Single Issue | Fix one named issue | `leader → planner → builder → tester → scriber → [distiller]? → reviewer → shipper` |
| 6 | Validation | Run tests only | `leader → tester` |
| 7 | Ship Only | Push reviewed changes | `leader → reviewer → shipper` |
| 8 | Review Only | Assess without shipping | `leader → reviewer` |
| 9 | Scheduled Loop | Recurring execution | `leader → /loop → inner workflow` |
| 10 | Simplified | Small routine change (user confirms) | `leader → builder → tester → shipper?` |
| 11 | Simulation Study | New estimator + Monte Carlo evaluation | `leader → planner → [builder ∥ simulator] → tester → scriber → [distiller]? → reviewer → shipper?` |
| 12 | Simulation Only | Monte Carlo study on existing estimator | `leader → planner → simulator → tester → scriber → [distiller]? → reviewer → shipper?` |
| 13 | Contribute | User-invoked knowledge contribution (`/contribute`) | `leader → distiller → ASK USER → shipper (brain upload only)` |

---

## Simple Prompt Interface

Users should never need to learn framework terminology. Leader parses natural language (any language) and routes to the correct workflow automatically.

| User types | What happens |
| --- | --- |
| `patrol fect issues on cfe` | Scans open issues in xuyiqing/fect, fixes on `cfe` branch, pushes PRs, replies to issues |
| `fix fect issue #42` | Runs full workflow to fix issue #42, pushes fix, comments on the issue |
| `monitor fect issues every 30min` | Recurring patrol with 30-minute interval |
| `simulate the finite-sample properties` | Runs Monte Carlo simulation study (workflow 11 or 12) |
| `enable brain` | Enables Brain mode — agents read shared knowledge, noteworthy discoveries offered for contribution |
| `ship it` | Pushes current changes and creates PR |
| `/contribute` | Summarizes session lessons, extracts reusable knowledge, submits to the shared brain (with user consent) |

Routing is semantic — see `agents/leader.md` → Simple Prompt Routing for the full intent-detection table.

---

## Brain System

StatsClaw-Codex uses the same upstream brain: [`statsclaw/brain`](https://github.com/statsclaw/brain) (curated knowledge) and [`statsclaw/brain-seedbank`](https://github.com/statsclaw/brain-seedbank) (contribution staging). The protocol is platform-agnostic — contributions from Codex users and Claude Code users populate the same knowledge base.

See `skills/brain-sync/SKILL.md` for the full contract and `skills/contribute/SKILL.md` for the user-invoked `/contribute` flow.

---

## Runtime Layout

Identical to upstream. All runtime state lives inside the workspace repo, organized per target repository, under `${STATSCLAW_CODEX_DATA}/workspace/<repo-name>/`. Nothing is created in the user's project directory in plugin mode.

```text
${STATSCLAW_CODEX_DATA}/
├── <target-repo>/                    # target repo checkout (clone mode only)
├── brain/                            # statsclaw/brain clone (brain mode only)
├── brain-seedbank/                   # statsclaw/brain-seedbank clone (brain mode only)
├── worktrees/                        # transient worktrees for writer teammates
└── workspace/                        # workspace repo (GitHub)
    └── <repo-name>/
        ├── context.md
        ├── CHANGELOG.md
        ├── HANDOFF.md
        ├── ref/
        ├── runs/
        │   └── <request-id>/
        │       ├── credentials.md
        │       ├── request.md
        │       ├── status.md
        │       ├── impact.md
        │       ├── comprehension.md
        │       ├── spec.md
        │       ├── test-spec.md
        │       ├── sim-spec.md
        │       ├── implementation.md
        │       ├── simulation.md
        │       ├── audit.md
        │       ├── ARCHITECTURE.md
        │       ├── log-entry.md
        │       ├── docs.md
        │       ├── brain-contributions.md
        │       ├── review.md
        │       ├── shipper.md
        │       ├── mailbox.md
        │       └── locks/
        ├── logs/
        └── tmp/
```

---

## Principles

All principles from upstream StatsClaw apply verbatim:

- **Credentials first, work second.**
- **Team Leader dispatches, never does.**
- **Multi-pipeline, fully isolated.**
- **Planner first, always.**
- **Adversarial verification by design.**
- **Hard gates, not soft advice.**
- **Worktree isolation for writers.**
- **Ship actions are explicit.**
- **Surgical scope.**
- **Clean target repos.**
- **One runtime, one location.**
- **Writers parallel, tester after.**
- **Tolerance integrity is absolute.**
- **Collective knowledge, individual consent.**

---

## References

- Upstream: https://github.com/statsclaw/statsclaw
- Brain: https://github.com/statsclaw/brain
- Brain Seedbank: https://github.com/statsclaw/brain-seedbank
- OpenAI Codex CLI: https://github.com/openai/codex
- Codex `AGENTS.md` spec: https://agents.md
