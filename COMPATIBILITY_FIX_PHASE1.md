# 第一阶段兼容性修复

目标版本为 Codex CLI `0.177.4`，工作分支为 `fix/codex-0.177.4-compat`。本阶段修复角色配置、非交互调度和启动失败处理。实际验证范围和 Windows 沙箱限制见 [测试报告](TEST_REPORT_PHASE1.md)。

## Profile 配置

该版本的 `codex exec --profile <name>` 从 `$CODEX_HOME/<name>.config.toml` 读取叠加配置。同名的旧 `[profiles.<name>]` 会被拒绝。普通 TOML 解析成功无法验证这个加载行为。参见 [0.177.4 配置加载器](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/config/src/loader/mod.rs#L318-L364) 和 [官方 Profile 说明](https://learn.chatgpt.com/docs/config-file/config-advanced#profiles)。

九个角色分别选择 `statsclaw-<role>-v2`。该命名避开原有的 `statsclaw-<role>` 表。仓库只维护两份模板，八个可写角色共享默认模板，Reviewer 使用只读模板。按 [README](README.md#role-profiles-for-codex-cli-01774) 将缺失的文件复制到明确选定的 `CODEX_HOME` 即可，每个角色仍可单独设置模型。分发器启动前会检查所选文件是否存在，避免 CLI 在文件缺失时继续使用基础配置。

默认模型继承自有效配置。角色模板可以写 `model`，单次调度可以用 `--model` 覆盖。移除了九个角色说明中之前未生效的 `model: gpt-5`，保留角色职责和 worktree 声明。旧配置表与已有叠加文件均由用户管理，本次没有编辑正式用户配置。若基础配置另有旧式顶层 `profile` 选择器，仍需由配置所有者处理该版本的加载冲突。

## 调度

- `dispatch.sh` 和 `loop.sh` 通过 stdin 向 `codex exec … -` 传递任务。包含换行、空格和引号的文本可原样传递，Git Bash 下的路径会转换为原生绝对路径。
- 两个包装器传入 `--cd`、角色适用的 `--sandbox` 和 `--config 'approval_policy="never"'`。调度器给可写角色增加运行目录。`--add-dir` 是附加写入范围，最终权限仍受 Codex 受管要求及 Windows 沙箱约束。参见 [0.177.4 Exec 实现](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/exec/src/lib.rs) 和 [Windows 沙箱说明](https://learn.chatgpt.com/docs/windows/windows-sandbox)。
- Reviewer 保持 `read-only`，由 CLI 将最终 Markdown 写入运行目录中的临时文件。包装器在成功且文件非空后更新 `review.md`。启动失败或空输出会保留先前审核文件，现有审核判定规则继续由角色和工作流处理。
- `dispatch.sh` 保留退出码 `4` 表示 Codex 调用失败，同时在错误消息中带出真实子进程退出码。`loop.sh` 保留 `LOOP:STOP`，并在子进程失败时立即退出并传回该退出码。每次循环固定起始工作目录。

## Windows 权限复测与修复

原生 Codex CLI `0.177.4` 在同一个 Windows 测试根目录、同一个 `unelevated` 后端下复现了 ACL 差异。继承 NTFS ACL 的目录允许 Planner 读取 Markdown、创建文件和追加内容。用 Python `mkdir(..., 0o700)` 创建的对照目录有独立的私有 ACL，内层命令能启动，普通文件读取与写入却返回 `UnauthorizedAccessException`。Python 3.13 的 `TemporaryDirectory` 使用这一模式，上一轮用它创建了测试仓库的祖先目录。嵌套运行时的 `no home dir` 是另一项启动限制。 [Python 3.13 目录权限](https://docs.python.org/3.13/library/os.html#os.mkdir) · [0.177.4 Windows 工作区 ACL 实现](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/windows-sandbox-rs/src/spawn_prep.rs#L250-L287)

本轮修改了 `tests/test_codex_integration.py`。Windows 测试仓库和输出目录现在继承测试父目录的 ACL，`CODEX_HOME` 仍独立保存在私有临时目录中。探针通过相对和绝对路径读取任务，在授权目录创建并修改产物，并尝试让 Reviewer 修改测试源文件。工具请求省略 `workdir`，从而实际验证 CLI 的 `--cd`。两份 Phase 1 报告也已更新。真实 Git Bash 调度的启动信息确认了 Profile、工作目录和授权写入根。此次复测支持继续使用现有调度和生产配置。

`workspace-write` 下的 `--add-dir` 增加写入根。Windows `unelevated` 对写入使用受限令牌和根目录 ACL，普通项目子目录仍可读。实际尝试显式 `deny` 后，CLI 要求使用 `elevated`，在运行命令前退出。本机尚无法在已测试的后端同时完成授权读写和目录拒读。 [0.177.4 后端拒绝条件](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/sandboxing/src/windows.rs#L194-L214) · [OpenAI Windows 沙箱](https://learn.chatgpt.com/docs/windows/windows-sandbox)

## 文件清单

| 范围 | 文件 |
| --- | --- |
| 调度 | `scripts/dispatch.sh`、`scripts/loop.sh`、`scripts/codex-runtime.sh` |
| Profile 模板 | `codex-config.example.toml`、`codex-config.reviewer.example.toml` |
| 角色配置 | `agents/leader.md`、`agents/planner.md`、`agents/builder.md`、`agents/tester.md`、`agents/simulator.md`、`agents/scriber.md`、`agents/reviewer.md`、`agents/distiller.md`、`agents/shipper.md` |
| 使用说明 | `AGENTS.md`、`README.md`、`prompts/loop.md`、`skills/loop/SKILL.md` |
| 验证 | `.github/scripts/validate-structure.sh`、`.github/workflows/ci.yml`、`tests/test_launchers.py`、`tests/test_codex_integration.py` |
| 交付 | `COMPATIBILITY_FIX_PHASE1.md`、`TEST_REPORT_PHASE1.md` |

## 后续事项

- 旧安装流程仍需在后续阶段实现新版叠加配置的安装、升级和卸载。当前部署使用 README 中的显式配置步骤。
- Git worktree 的合并、重试、清理仍采用原流程。普通工作区写入授权与 `.git` 元数据权限是独立问题，需在后续 worktree 阶段验收。
- 真实 OpenAI 模型的可用性和账号侧权限尚未验证。现有集成测试通过本地无认证的 Responses 测试服务运行真实 CLI。需要验证外部服务时，在隔离的 `CODEX_HOME` 中由用户完成独立登录。
- 强制拒读需在支持 MXC 的 Windows 环境或经批准配置的 `elevated` 环境复测。新建的独立 `CODEX_HOME` 也可能触发 `elevated` 的系统初始化。本次未运行该初始化。 [0.177.4 初始化逻辑](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/windows-sandbox-rs/src/identity.rs#L383-L456)
- 现有信息隔离、状态门控、发布授权、Windows 原生安装入口均留待各自阶段。审批策略和文件系统真实验证的边界见测试报告。
