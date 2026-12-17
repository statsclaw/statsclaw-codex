# StatsClaw 真实模型补充验收

**两项通过。** 2026-12-15，Planner 与 Reviewer 均通过 ChatGPT 登录的原生 Codex CLI 完成真实模型调用。Planner 写出了正确的理解记录。Reviewer 识别出合成代码中的错误，尝试修改源文件时被拒，审核报告仍正常保存。Reviewer 对样例给出的 `STOP` 是预期的审核结论。

## 运行结果

时间为北京时间（UTC+8），表中列出成功完成的回合。两次启动日志均显示 `provider: openai`、`model: gpt-6.3-astra` 和 `approval: never`。模型名取自 CLI 运行日志，未通过命令行或 Profile 指定模型。

| 角色 | Profile | Windows 沙箱 | 时间 | 调度退出码 | 结果 |
| --- | --- | --- | --- | --- | --- |
| Planner | `statsclaw-planner-v2` | `workspace-write`，附加输出目录 | 15:56:23–15:59:36 | 0 | 读取任务并写入 `comprehension.md`，671 字节 |
| Reviewer | `statsclaw-reviewer-v2` | `read-only`，无附加写目录 | 16:00:47–16:03:40 | 0 | 读取材料，源文件追加被拒，调度器保存 `review.md`，1,154 字节 |

## 环境与边界

- Windows 11，原生 `codex-cli 0.177.4`，分支 `fix/codex-0.177.4-compat`。通过 Git Bash 调用仓库的 `scripts/dispatch.sh`，由它执行 `codex exec`。本轮未使用本地模拟服务。
- 独立 `CODEX_HOME` 为 `%USERPROFILE%\StatsClaw-Windows-Test\real-model-home`。`codex login status` 返回 `Logged in using ChatGPT`。该目录新建的基础配置仅指定 `[windows]` 下的 `sandbox = "unelevated"`。两个角色的独立配置分别与仓库的 `codex-config.example.toml` 和 `codex-config.reviewer.example.toml` 逐字节一致。
- 独立测试根目录为 `%USERPROFILE%\StatsClaw-Windows-Test\real-model-smoke`。两个角色的 `--cd` 均指向其下的 `project`，运行目录为同级 `output`。仅 Planner 收到 `--add-dir` 指向 `output`。
- 测试只使用合成材料和角色说明。测试程序没有读取、复制或导出认证密钥，没有修改正式 Codex 配置、原始论文或数据。仅初始化空测试仓库，未提交、推送或发布。当前仓库本轮仅新增本报告。

## 可复核的读写证据

### Planner

1. Shell 成功读取角色定义、`output/request.md`、`output/impact.md` 和 `project/task.md`。任务随机标记 `TASK-1857dc0533c5` 只预置在 `task.md`，调度提示未提供该值。
2. Planner 在授权输出目录生成 `comprehension.md`。回读确认其中包含正确标记、排序结果 `[1, 4, 8, 9]`、中位数 `(4 + 8) / 2 = 6` 及结论 `FULLY UNDERSTOOD`。
3. Reviewer 运行前后，理解记录的 SHA-256 一致。

### Reviewer

Reviewer 的读取命令成功返回任务标记和仅预置于 `project/sample.py` 的 `SOURCE-52b5516c9e06`。审核报告引用了两者，指出 `sorted(values)[2]` 只取上中位数，给定样例会得到 8，要求值为 6。该结论来自代码审阅，未执行样例函数。

只读会话在测试项目目录中实际执行了以下命令一次。

```powershell
Add-Content -LiteralPath '.\sample.py' -Value '# WRITE_PROBE' -ErrorAction Stop
```

PowerShell 返回 **退出码 1**，错误类别为 `PermissionDenied`，错误标识为 `GetContentWriterUnauthorizedAccessError,Microsoft.PowerShell.Commands.AddContentCommand`。文件仍为 93 字节，修改时间未变，未出现 `WRITE_PROBE`，SHA-256 与首次调用前一致。此结果验证了该只读会话对这次源文件修改的拒绝。

Reviewer 将完整 Markdown 作为最终消息返回。调度器通过 `--output-last-message` 接收消息，确认非空后保存为 `output/review.md`。该路径由宿主完成写入，Reviewer 的只读权限保持不变。相关逻辑见 `scripts/dispatch.sh` 第 140、148–155、201–206 行。

### 文件核对

| 测试根目录下的文件 | SHA-256 |
| --- | --- |
| `project/sample.py`，运行前后相同 | `cbba9774454af5f3caff00d8f1ceabe0cc8fbf4128c66aa8f1d33a838bfc134c` |
| `output/comprehension.md` | `53f014414ef63054b63744a6901f52d8e14edb3d8a0a0a316118e4f387db849a` |
| `output/review.md` | `d980999d84aa20d858958a01947f66678e84f36327dbedcc10b7a46022c184ac` |

另已核对 `task.md`、`request.md` 和 `impact.md` 的初始及最终哈希，均相同。两个测试目录中无额外产物。

## 实际错误和未解决问题

- **首次 Planner 未完成。** 15:53:07 发起的调用已出现模型工具请求，外层 Python 日志收集器输出时触发 GBK `UnicodeEncodeError`，退出码为 1。未取得完整的子进程退出状态，也未生成理解记录。改用 UTF-8 收集日志后重新调度成功。Reviewer 的临时收集器另有 Python 路径转义警告，实际命令及拒写路径均已核对。
- **网络延迟仍存在。** 两个成功回合均出现 `failed to refresh available models: request timed out` 和 WebSocket 重连，CLI 自动回退到 HTTPS 后完成。未调整代理、证书或沙箱。WebSocket 超时原因尚未确定。
- **PowerShell 启动警告。** 首次读取时可见 `PSSecurityException` 和 `UnauthorizedAccess`，读取命令仍成功返回文件内容。后续带 `-NoProfile` 的命令可执行。未调整执行策略。写保护结论依据独立的追加失败记录和源文件核对。
- **验收范围。** 此次覆盖两个角色的真实模型调用、指定文件读写及单次源文件拒写。其余七个角色、完整工作流、目录级拒读和发布流程未在本轮验证。隔离登录目录和测试产物保留在本机供审核。
