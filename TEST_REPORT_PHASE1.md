# 第一阶段测试报告

环境为 Windows 11 24H2（`26100.4061`）、Git `2.49.0.windows.1`、CMD、PowerShell、Git Bash 和原生 Codex CLI `0.177.4`。本轮保留了 `%USERPROFILE%\StatsClaw-Windows-Test`，其中有测试 Git 仓库、Markdown 任务、测试源文件、独立输出目录及 `codex-home`。独立的自动化回归夹具在测试后清理。模型回合由绑定到 `127.0.0.1` 的无认证测试服务驱动，文件操作由真实 Codex 子沙箱执行。原生 `codex sandbox` 对照无需模型服务。测试以普通用户启动，不使用认证凭据或管理员初始化。

## 已通过

| 测试 | 实际结果 |
| --- | --- |
| CLI 参数 | `exec --profile … --sandbox … --config … --cd … --add-dir … --help` 返回 `0`。旧 `--full-auto` 和放在 `exec` 后的 `--ask-for-approval` 均返回 `2`。 |
| 九个 Profile | 真实 CLI 分别启动九个线程并完成回合。测试服务收到每个角色各自的模型和指令标记、正确的 stdin 任务和目标仓库 `AGENTS.md` 标记。运行时报告八个 `workspace-write` 和一个 `read-only`。 |
| 旧表冲突 | 在隔离的基础配置保留旧表时，九个 `-v2` 名称成功。刻意选择同名旧表时，CLI 报 `contains legacy` 并在连接测试服务前退出。 |
| Reviewer 实际调度 | Git Bash 经 `dispatch.sh` 启动真实 CLI。服务收到正确角色和任务。需要提权的工具请求被 `approval policy is never` 拒绝。CLI 最终消息成功保存到 `review.md`。 |
| 启动与退出错误 | 让本地服务返回 HTTP `400`，真实调度返回 `4`，报告子进程错误，保留原 `review.md`。启动器替身测试也覆盖缺少 Profile、缺少参数值、空 Reviewer 输出和退出状态。 |
| Loop 实际调度 | `loop.sh` 启动 Leader，收到 `LOOP:STOP` 后返回 `0`。替身测试验证参数、复合间隔、无效间隔和子进程错误原码返回。 |
| 基础测试与语法 | 六项模板和启动器测试通过，覆盖含空格和中文的路径、多行任务、模型覆盖参数与 Reviewer 不接收 `--add-dir`。Shell 语法、CI YAML 解析和 `git diff --check` 通过。 |

## Windows 文件权限复测

在独立测试根目录下使用 `unelevated`，原生 CLI 的 7 项集成回归全部通过，其中显式拒读用例验证的是后端拒绝启动。Planner 的授权操作和 Reviewer 的写保护均有文件内容断言。

| 探针 | 原生 CLI 实际结果 |
| --- | --- |
| 父进程、子进程与路径转换 | CMD、PowerShell 和 Git Bash 均定位到测试 `project`。Git Bash 的 `/c/Users/<user>/…` 转为 `C:/Users/<user>/…`。原生沙箱和 `codex exec` 中的 PowerShell 位置与 Windows 进程工作目录均与 `--cd` 指定的项目一致。自动化探针省略工具 `workdir` 并执行相对路径读取。 |
| 隔离配置与授权根 | CLI 加载选定的 `statsclaw-planner-v2` / `statsclaw-reviewer-v2`，收到测试项目指令和任务。真实 Git Bash 包装器启动日志显示 Planner 为 `workspace-write [workdir, …\output]`，Reviewer 为 `read-only`，审批为 `never`。 |
| Planner 读取普通任务文件 | **通过。** `codex sandbox`、直接 `codex exec` 及 Git Bash `dispatch.sh` 的 Planner 均能通过绝对和相对路径读取任务。 |
| Planner 创建及修改文件 | **通过。** 原生沙箱与真实调度均创建了授权输出文件并追加内容。自动化用实际内容验证了工作目录与 `--add-dir` 两处的创建和修改，兄弟目录写入被拒。`apply_patch` 在授权的两处成功，在外部目录失败。 |
| Reviewer 修改项目源文件 | **通过。** Reviewer 可以读取任务文件。真实 `exec` 的源文件修改返回 `SOURCE-DENIED`，测试源文件内容保持原样，工作目录和输出目录均无 Reviewer 创建的文件。`review.md` 由 CLI 输出和包装器保存。 |
| Planner 读取受限制目录 | **后端限制已证实。** 普通 `workspace-write` 会读取测试项目中仅命名为 `restricted` 的目录。给该目录显式配置 `deny` 后，`codex sandbox` 返回 `1`，提示 `Restricted read-only access requires the elevated Windows sandbox backend`，未执行读取。 |

### 根因对照

同一普通用户、同一测试根目录、同一 `unelevated` 后端和同一 `:workspace` 权限下，普通目录继承 NTFS ACL，读取与写入均成功。Python `mkdir(..., 0o700)` 对照目录缺少继承的 ACE，子进程工作目录仍正确，但读取和创建均报 `UnauthorizedAccessException`。上一阶段使用了 Python 3.13 的 `TemporaryDirectory` 作为测试仓库祖先目录，它恰好使用 `0o700`。本轮改为继承 ACL 的测试目录后，正向文件权限测试通过。初始嵌套会话的 `no home dir` 属于另一项启动限制。 [Python 3.13 目录权限](https://docs.python.org/3.13/library/os.html#os.mkdir) · [Codex 0.177.4 ACL 实现](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/windows-sandbox-rs/src/spawn_prep.rs#L250-L287)

本机 `26100.4061` 低于官方列出的 24H2 MXC 引入版本 `26100.9278`。`unelevated` 无法执行单目录拒读，CLI 会阻止带显式规则的命令启动。若工作流要求同时允许项目写入并拒绝读取指定分区，需要使用已获批准配置的 `elevated`，或支持 MXC 的 Windows 主机。没有改动正式 `config.toml` 或运行管理员沙箱初始化。 [OpenAI Windows 沙箱说明](https://learn.chatgpt.com/docs/windows/windows-sandbox#mxc-compatibility) · [0.177.4 后端拒绝逻辑](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/sandboxing/src/windows.rs#L194-L214)

## 复现

在仓库根目录使用 Python 3.11 及以上。Windows 的真实权限用例应从普通用户终端运行，使用专用的测试父目录。CLI 会继续启动受限子沙箱。

```bash
python -B -m unittest discover -s tests -p test_launchers.py -v
```

```powershell
$env:STATSCLAW_TEST_WINDOWS_SANDBOX = 'unelevated'
$env:STATSCLAW_TEST_REPOSITORY_PARENT = Join-Path $env:USERPROFILE 'StatsClaw-Windows-Test'
python -B tests/test_codex_integration.py
```

测试服务不使用真实模型。未验收外部模型账号权限、`elevated` 拒读、MXC 或完整 worktree 执行与合并。本轮仓库修改涉及 `tests/test_codex_integration.py`、`COMPATIBILITY_FIX_PHASE1.md` 和 `TEST_REPORT_PHASE1.md`。
