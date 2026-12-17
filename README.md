# StatsClaw-Codex

**The OpenAI Codex CLI port of [StatsClaw](https://github.com/statsclaw/statsclaw).**

StatsClaw-Codex adapts the nine StatsClaw roles and their planning, implementation, testing, simulation, documentation, and review workflows to native Codex subagents.

> **Windows 11 + Codex CLI 0.177.4** · [下载、配置与使用](#windows-quick-start) · [课题组 Fork](https://github.com/ZhouPeng12138/statsclaw-codex)

---

## What is StatsClaw?

StatsClaw defines **9 specialized AI agents** with separate responsibilities and input specifications.

| Agent | Role |
|:------|:-----|
| **Leader** | Orchestrates the workflow, dispatches agents, and checks the workflow gates |
| **Planner** | Reads your paper/formulas, executes deep comprehension protocol, produces specifications |
| **Builder** | Writes source code from `spec.md` (receives only its assigned specification) |
| **Tester** | Validates independently from `test-spec.md` (receives only its assigned specification) |
| **Simulator** | Runs Monte Carlo studies from `sim-spec.md` (receives only its assigned specification) |
| **Scriber** | Documents architecture, generates tutorials, maintains audit trail |
| **Distiller** | Extracts reusable knowledge for the shared brain (brain mode only) |
| **Reviewer** | Cross-checks all pipelines, audits tolerance integrity, issues ship/no-ship verdict |
| **Shipper** | Commits, pushes, opens PRs, handles package distribution |

The protocol assigns a different specification to each of the code, test and simulation pipelines. On Windows, keep the input folders separate. The sandbox tested here restricts writes but does not guarantee that agents cannot read other folders.

See the [upstream README](https://github.com/statsclaw/statsclaw#readme) for the original protocol.

---

## What's different on Codex?

| Upstream (Claude Code) | This port (Codex CLI) |
| --- | --- |
| `CLAUDE.md` | `AGENTS.md` |
| `Agent` tool for dispatch | Native `spawn_agent` with a `statsclaw-<role>` Custom Agent |
| Writer worktrees | Use separately provided worktrees when required by the task |
| `AskUserQuestion` tool | Leader prints a numbered-options markdown question and yields the turn |
| `Skill` tool | File-reference load of `skills/<name>/SKILL.md` |
| Role configuration | `$CODEX_HOME/agents/statsclaw-<role>.toml` |
| Claude Code slash commands | Codex skills under `skills/<name>/SKILL.md`, invoked with `$<name>` or natural language (Codex does not expose `~/.codex/prompts/` as user slash commands) |
| `${CLAUDE_PLUGIN_ROOT}` | `${STATSCLAW_CODEX_ROOT}` |
| `${CLAUDE_PLUGIN_DATA}` | `${STATSCLAW_CODEX_DATA}` (default `~/.codex/data/statsclaw/`) |

The original roles and workflow gates guide the native workflow. See the permissions and isolation limits below.

---

## Windows quick start

### 1. 下载

在 [课题组仓库](https://github.com/ZhouPeng12138/statsclaw-codex) 选择包含 `setup.cmd` 的版本，点击 **Code → Download ZIP**，解压整个目录。保留该目录，以下示例假设目录为 `D:\Tools\statsclaw-codex`。也可以在原生分支发布后通过 Git 获取。

```bat
git clone --branch codex/native-only https://github.com/ZhouPeng12138/statsclaw-codex.git D:\Tools\statsclaw-codex
```

需要 Windows 原生 Codex CLI 0.177.4（`codex.exe`）。启动入口直接调用 Codex。Git 和计量软件按任务需要准备。

### 2. 配置

在解压目录中打开 CMD 或 PowerShell。如果需要独立环境，先在当前窗口指定 `CODEX_HOME`，否则使用默认路径 `%USERPROFILE%\.codex`。CMD 示例为 `set "CODEX_HOME=D:\MyCodex"`，PowerShell 示例为 `$env:CODEX_HOME = 'D:\MyCodex'`。登录、配置和运行时请使用同一目录。

原生配置在 `$CODEX_HOME/agents` 下补齐九个 `statsclaw-<role>.toml`，角色继续读取框架中的 Markdown 指令和 Skills。同名文件内容不同时，脚本会提示并保留现有文件，然后退出。请勿复制登录文件。

**首次使用 Codex 或切换到新目录时**，先在同一窗口运行 `codex`，按 Codex 提示完成登录和 Windows 沙箱初始化，然后退出。可用 `codex login status` 确认登录。若启动时出现 `Ignoring --add-dir`，请检查当前环境是否允许工作区写入。脚本不会代替用户修改沙箱设置。

`setup.cmd` 写入原生角色目录，保留基础 `config.toml`、全局 `AGENTS.md`、系统 PATH 和插件市场配置。

### 3. 使用原生模式

进入要处理的本地 Git 项目。涉及写入角色时，请使用已有初始提交的项目，并先保存好自己的工作。以下示例中的两个路径按实际情况替换。

**CMD**

```bat
cd /d D:\Research\my-project
"D:\Tools\statsclaw-codex\setup.cmd"
```

**PowerShell**

```powershell
Set-Location D:\Research\my-project
& 'D:\Tools\statsclaw-codex\setup.cmd'
```

`setup.cmd` 安装角色并在当前项目中启动 Leader，并设置框架和数据路径。Leader 使用 Codex 自带的 `spawn_agent` 调用角色。已在 Windows 11 和 Codex CLI 0.177.4 上通过一次独立的原生 Probit 工作流验收。六个角色完成了规划、并行实现与模拟、测试、文档和审核。五项单元测试通过，两轮 Monte Carlo 每轮完成 200 次估计且零失败，Reviewer 最终判定为 `PASS`。

在会话中可以这样交代任务。

> 用 Python 实现含截距和二元解释变量的 Probit 模型。用固定种子做 200 次模拟，运行独立测试，编写说明并审核。只在本地工作，不推送、不发布。

> **原生模式的权限与隔离**　子 Agent 继承主会话的文件权限。独立对话隔离的是历史和任务输入，文件访问仍由共享沙箱控制。Reviewer 依照角色指令保持只读，其沙箱没有单独的强制只读权限。原生模式不会自动创建、合并或清理 Git 工作树。

下方插件技能快捷方式需要另行启用相应插件。

### User-facing skills (`$skill-name`)

| Skill | Purpose |
| --- | --- |
| `$patrol` | Scan + auto-fix open GitHub issues on a target repo (workflow 4) |
| `$simulate` | Monte Carlo simulation study for finite-sample properties (workflow 11/12) |
| `$ship-it` | Review + commit + push + open PR (workflow 7) |
| `$review` | Convergence check; issues a ship/no-ship verdict (workflow 8) |
| `$contribute` | Extract session knowledge and (with consent) PR it to `statsclaw/brain-seedbank` |
| `$brain` | Turn brain mode on/off or print status |
| `$loop` | 原生模式暂不支持定时执行。 |

All other skills in `skills/` are internal protocol files — they are loaded by the leader but cannot be triggered by user input (their descriptions are prefixed `[Internal protocol — leader-only …]`).

---

## Quick start

Tell Codex what you want, in any language:

```
work on https://github.com/your-org/your-package — resolve the open issues
```

Leader parses the prompt, detects the language, selects a workflow, verifies credentials, and starts working. It only pauses when it genuinely needs your input (HOLD signal).

### Common prompts

```
# Single issue
fix issue #42 in my-package

# Bulk issue patrol on a branch
patrol fect issues on cfe

# Simulation study (new estimator)
build the estimator from Xu (2025) and simulate its finite-sample properties

# Simulation study (existing estimator)
run a Monte Carlo study of coverage and power for my-package::foo

# Ship reviewed work
/ship-it

# Review without shipping
/review

# Contribute reusable knowledge
/contribute

# Toggle brain mode
/brain on
/brain status
/brain off
```

---

## Architecture

```
                      planner (bridge)
                     /    |          \
          spec.md   / test-spec.md    \  sim-spec.md
                   /      |            \
            builder ─ ─(parallel)─ ─ simulator
       (code pipeline)    |    (simulation pipeline)
                   \      |            /
      implementation.md   |   simulation.md
                    \     |          /
                     \    v         /
                       tester           <-- sequential, after merge-back
                    (test pipeline)
                         |
                      audit.md
                         |
                    scriber (recording)
                         |
                    distiller (brain mode only)
                         |
                    reviewer (convergence)
                         |
                       shipper
```

See `AGENTS.md` and `skills/statsclaw-protocol/SKILL.md` for the full catalog of workflows (1–13), hard gates, state model, signal handling, and dispatch rules.

---

## Runtime layout

The launcher prepares `workspace` under `${STATSCLAW_CODEX_DATA}`. Other entries depend on the workflow.

```text
~/.codex/data/statsclaw/
├── <target-repo>/              # cloned target repo (if not already on disk)
├── brain/                      # statsclaw/brain (brain mode only)
├── brain-seedbank/             # statsclaw/brain-seedbank (brain mode only)
└── workspace/                  # YOUR workspace repo (pushed to GitHub)
    └── <repo-name>/
        ├── context.md          # per-repo context + BrainMode setting
        ├── CHANGELOG.md        # timeline of all runs (pushed)
        ├── HANDOFF.md          # active handoff (pushed)
        ├── ref/                # reference docs for future work (pushed)
        └── runs/
            └── <request-id>/   # all per-run artifacts (request, spec, audit, review, ...)
```

---

## Shared brain

StatsClaw-Codex reads and contributes to the **same** shared brain as upstream:

| Repo | Purpose |
|:-----|:--------|
| [`statsclaw/brain`](https://github.com/statsclaw/brain) | Curated knowledge — agents read from here |
| [`statsclaw/brain-seedbank`](https://github.com/statsclaw/brain-seedbank) | Contribution staging — users submit PRs here |

Brain mode is **opt-in**. At session start, if `BrainMode` is unset, leader asks. If `"connected"`, agents read relevant entries at dispatch time and may propose new entries (via distiller) at workflow end. Every contribution is privacy-scrubbed and requires explicit per-entry user consent before upload.

Codex contributions and Claude Code contributions populate the same knowledge base — the community is unified across runtimes.

---

## Supported languages

| R | Python | Julia | Stata | TypeScript | Go | Rust | C | C++ |
|:-:|:------:|:-----:|:-----:|:----------:|:--:|:----:|:-:|:---:|

Profiles live in `profiles/` and define validation commands, idioms, and style rules per language.

---

## Relationship to upstream

This port tracks upstream [statsclaw/statsclaw](https://github.com/statsclaw/statsclaw) closely. When upstream updates:

- **Protocol changes** (new workflows, new gates, new agents) → ported here as fast as we can; open an issue if something seems out of sync.
- **Agent behaviour fixes** → usually a verbatim port of the text edits in upstream `agents/*.md`.
- **New profiles / templates** → copied verbatim (they are platform-agnostic).
- **Claude-specific tool changes** → map to native Codex subagent calls or the relevant skill instructions.

Contributions that touch the protocol should ideally land upstream first.

---

## Citation

If you use StatsClaw (any version) in your research or software development, please cite the upstream paper:

> Qin, Tianzhu and Yiqing Xu. 2026. "[StatsClaw: An AI-Collaborative Workflow for Statistical Software Development](https://bit.ly/statsclaw)."

```bibtex
@misc{qinxu2026statsclaw,
  title={StatsClaw: An AI-Collaborative Workflow for Statistical Software Development},
  author={Qin, Tianzhu and Xu, Yiqing},
  year={2026},
  howpublished={Mimeo, Stanford University},
  url={https://bit.ly/statsclaw}
}
```

---

## License

MIT. See [`LICENSE`](LICENSE).

---

## Links

- Upstream: https://github.com/statsclaw/statsclaw
- Brain: https://github.com/statsclaw/brain
- Brain seedbank: https://github.com/statsclaw/brain-seedbank
- OpenAI Codex CLI: https://github.com/openai/codex
- AGENTS.md spec: https://agents.md
