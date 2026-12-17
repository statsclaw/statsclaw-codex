# Windows Git 工作树修复报告

分支 `fix/codex-0.177.4-compat` · Windows 11 · Codex CLI 0.177.4 · Git for Windows 2.49.0.windows.1

本轮解决了写入角色无法暂存和提交，以及调度器在提交缺失时清理工作树并返回成功的问题。真实 Builder、Simulator 和 Scriber 在沙箱中完成了本地提交，调度器将三个提交集成到隔离仓库。真实 Git 故障测试验证了失败现场保留。逐项证据见 [WORKTREE_TEST_REPORT.md](WORKTREE_TEST_REPORT.md)。

## 根因

Git 链接工作树中的 `.git` 是指针文件。它指向主仓库 `.git/worktrees/<worktree-id>`，该目录存放当前工作树的索引、HEAD 和其他管理文件。`git add` 要在索引旁创建 `index.lock`。提交还需要向共享 `objects` 和该角色的分支引用及 reflog 写入。

本机验证中，在工作树源文件旁新建文件和读取 `git status` 均成功，Git 创建 `index.lock` 时返回 128。同一普通用户直接运行 Git，在同类工作树成功暂存并提交。在 Codex `unelevated` 沙箱中，通过 `:workspace` 派生权限明确开放所需元数据后，真实暂存和提交也成功。这个对照将拒绝定位到沙箱对链接工作树 Git 元数据的保护。OpenAI 文档也说明默认 `workspace-write` 会保护 `.git` 文件和它指向的目录。[Codex 沙箱受保护路径](https://learn.chatgpt.com/docs/agent-approvals-security#protected-paths-in-writable-roots)

## 修复

| 环节 | 行为 |
|---|---|
| 子会话权限 | Windows 通过 Git Bash 启动写入工作树角色时，为单次 `codex exec` 派生 `:workspace` 权限。额外可写路径为该角色当前工作树的 Git 元数据、共享 `objects`、`refs/heads/statsclaw/<role>` 和对应的 `logs/refs/heads/statsclaw/<role>`。工作目录和运行目录沿用原有方式传入。九个角色 TOML 和用户 Codex 配置保持原样。 |
| 工作树创建 | 记录原分支完整引用和起始提交，使用新分支创建工作树。若相同路径存在，返回非零并指出保留现场的位置。 |
| 子进程与日志 | 写入工作树会话的输出记入运行目录中的 `.dispatch-<role>.*` 文件。子进程退出非零时原样传递该退出码。调度器自身发现提交或集成失败时返回 5。 |
| 合并前核验 | 确认角色仍在其工作分支、有基于原起点的新提交、文件树存在净变化且无普通未提交改动。父调度器对仓库的集成步骤加锁，复查原分支和目标工作区状态。 |
| 本地集成 | 优先快进。Builder 与 Simulator 从同一基点并行启动而产生分叉时，可创建普通合并提交。发生冲突时尝试中止本次合并，保留角色工作树、提交、未提交文件和日志，并返回非零。 |
| 清理 | 确认角色提交已进入目标分支后检查工作树，包括被忽略的文件。只在确认干净时执行普通 `git worktree remove`，随后以 `git branch -d` 清理已合并分支。清理失败会记录警告，已成功集成的退出码仍为 0。 |

本轮仅处理自动调度路径。恢复时可先用 `git worktree list`、`git status` 和 `git log` 检查现场。旧版手动辅助脚本的 `clean` 和 `clean-all` 是显式丢弃操作，恢复期间请保留工作树。重跑同一个角色时，可用新运行 ID 保留原现场。

## 本轮文件

| 文件 | 用途 |
|---|---|
| [scripts/dispatch.sh](scripts/dispatch.sh) | 角色 Git 权限、合并验证和失败保留 |
| [tests/test_worktree_dispatch.py](tests/test_worktree_dispatch.py) | 对真实 Git 复现失败并检查保留行为 |
| [README.md](README.md)、[AGENTS.md](AGENTS.md) | 更新集成与恢复说明 |
| [WORKTREE_FIX_REPORT.md](WORKTREE_FIX_REPORT.md)、[WORKTREE_TEST_REPORT.md](WORKTREE_TEST_REPORT.md) | 根因、实现与证据 |

Probit、Monte Carlo、数值容差和角色定义未改。本轮提交仅发生在无远程的隔离测试仓库。工作目录的 Fork 未提交、推送或发布，原有测试产物保留。

## 剩余限制

- Git 在三个真实会话中报告 `packed-refs.lock` 被拒绝。各次 `git commit` 均返回 0，提交对象、目标分支可达性和文件内容均已核实。在本轮测试中维持该路径的保护。
- 分支引用和 reflog 的权限粒度是角色目录。同一角色的不同运行共享该目录。对象库是同一目标仓库的共享存储。本轮验证了其他角色的工作树元数据、目标分支所在的通用引用目录、仓库配置所在根目录和测试外部目录仍受保护。
- 父调度器需要在其既有权限下创建工作树和合并。本轮从有权写入无远程测试仓库的普通 Windows 进程启动调度器，并在 Codex 子会话中验证原生沙箱。交互式 Leader 内再启动父调度器、其他沙箱实现及完整 Probit 工作流均超出本轮复验范围。
