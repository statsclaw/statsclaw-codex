# Windows 配置与 Probit 工作流实测

2026-12-16 · Windows 11 · 分支 `fix/codex-0.177.4-compat`

**配置通过，Probit 数值验证通过，自动工作树交接失败。** 即使调度命令返回 0，也要核实目标仓库是否收到产物。本轮保留了真实失败记录，在独立实验目录接续测试。没有将人工接续计为自动通过。

## 测试范围

- 本轮源代码交付使用单个 [setup.cmd](setup.cmd)，并更新 [README.md](README.md) 和 [AGENTS.md](AGENTS.md) 的 Windows 使用说明。取消的安装管理平台未纳入交付。第一阶段的角色配置、调度脚本和历史测试报告保留。
- 系统使用原生 Codex CLI 0.177.4、Git for Windows 2.49.0.windows.1 和 Git Bash。计量示例使用 Python 3.13.12 标准库，配置脚本无需 Python。
- 模型测试在用户已登录的独立 `CODEX_HOME` 中进行。CLI 报告模型 `gpt-6.3-astra`、提供方 `openai`、审批策略 `never`。Windows 沙箱保持 `unelevated`。出现 WebSocket 超时后，CLI 自动回退到 HTTPS。没有复制登录文件、调整全局配置或放宽沙箱。
- 使用无远程地址的临时 Git 项目，初始提交为 `5309a97`，仅含实验指令。无真实论文或用户数据。未向课题组仓库提交、推送或发布。

## Windows 配置

| 操作 | 实测结果 |
|---|---|
| CMD 执行 `setup.cmd`，指定含中文和空格的新 `CODEX_HOME` | 生成 9 份 `statsclaw-<role>-v2.config.toml`，逐份 SHA-256 与对应模板一致 |
| PowerShell 7.7 执行 `.\setup.cmd`，使用临时用户主目录，取消 `CODEX_HOME` 变量 | 在该用户的 `.codex` 下生成 9 份，预置 `config.toml` 哈希不变 |
| 指定含中文和空格的 `STATSCLAW_CODEX_DATA` | 创建 `workspace` 和 `worktrees` 两个子目录 |
| 为 Builder 增加自定义模型后重跑 | 提示差异，保留原文件，哈希不变。其余 8 份同名文件也保留 |
| 发现差异后执行 `.\setup.cmd start` 并输入 `N` | 已修正取消分支的退出码，实测返回 1，未进入模型会话 |
| Windows PowerShell 5.1.26100.4061 新装，以及从其他工作目录运行含中文、空格路径的 LF 换行脚本 | 两种情形均创建 9 份配置 |
| 分别让测试进程找不到 Codex CLI、Git for Windows | 返回 1，未创建目标配置目录 |
| 在非临时目录的独立登录环境运行 | 保留已有 Planner、Reviewer，补齐另外 7 份。调用各角色前复核了全部 9 份的哈希 |

针对 `setup.cmd start`，在两个未登录的临时环境中用 Windows 终端做了对照。空目录中 CLI 报告 `Ignoring --add-dir`，认为当前权限不允许增加可写目录并退出 1。测试进程在另一临时环境预设 `[windows] sandbox = "unelevated"` 后，CLI 显示正确的目标目录并进入登录选择界面，随即取消。配置脚本本身不写入该设置。临时目录还触发了 CLI 不在系统临时路径创建辅助程序的警告。实际模型调用使用非临时登录目录。

角色测试由外部测试进程设置相同的路径变量，并调用原版 Bash 调度器。未验证登录后的交互式 Leader 自主编排。

## 实验和隔离方式

测试调用形式如下。角色名依次替换为 planner、并行的 builder 和 simulator、tester、scriber、reviewer。

```bash
bash scripts/dispatch.sh <role> <run_dir> --target-repo <synthetic_project> --task "<role task>"
```

Planner 输出 `comprehension.md`，给出 `FULLY UNDERSTOOD`，并生成三份规格。测试进程分别分发 `spec.md`、`sim-spec.md`、`test-spec.md`，每个输入目录仅含本角色的规格及公共任务说明等材料。Builder 和 Simulator 使用不同工作树，均从同一初始提交出发。Tester 在目标项目中运行，具备工作区写权限。Scriber 和 Reviewer 需要跨流程证据。此处验证的是输入分发、工作目录及产物归属，无法据此证明系统强制禁止跨目录读取。

### 工作树交接失败

1. 首次并行执行 `PROBIT-01` 和重跑 `PROBIT-02` 时，Builder 与 Simulator 都成功写出文件，但 Git 暂存失败。典型错误如下。

   ```text
   fatal: Unable to create '.../project/.git/worktrees/builder-PROBIT-02/index.lock': Permission denied
   dispatch: WARNING — teammate committed no new changes in worktree
   ```

2. 进程报告的可写范围包括各自的工作树和运行目录。失败的锁文件位于主项目的 Git 元数据目录。仅凭此错误不能进一步区分 Windows ACL 和沙箱内部规则。未尝试放宽权限。
3. [dispatch.sh 第 217–222 行](scripts/dispatch.sh#L217-L222) 在新增提交数为零时执行强制清理并返回 0。首次运行后项目仍只有初始文件。没有到达快进合并步骤，也无法据此评价并行合并是否成功。
4. 重跑期间，外部测试进程在清理前留存了三个指定的合成文件，逐个比对角色报告内的 SHA-256，按原字节放入测试项目。文件保持未提交状态。接续测试只验证这些产物及后续角色。此操作没有写入调度逻辑。

## Probit 数值验证

采用两组二项计数。组概率为 Φ(a + bx)，x 取 0 或 1，估计量为 a = Φ⁻¹(k₀/n₀)，b = Φ⁻¹(k₁/n₁) − a。输入 `(1, 4, 3, 4)` 得到截距 −0.6744897501960817、斜率 1.3489795003921634，预测概率分别为 0.25、0.75。

Builder 提供 `probit.py` 和 `test_probit.py`。并行时，Simulator 看不到 Builder 的工作树产物，先以临时内存函数检查 `simulate.py` 的流程。**以下结果均来自随后使用真实 `probit.fit` 的运行。** 在测试项目目录中，Tester 运行了这些命令，外部测试进程也独立复跑。

```bat
python -B -m unittest -v
python -B simulate.py
python -B simulate.py
```

- 4 项单元测试全部通过。Tester 另查正、零、负斜率以及 39 个无效输入，均符合预期。
- 单个随机数流 `random.Random(1774)`，每轮 200 次重复，每次按组依次生成 100 个概率为 0.25 的观测和 100 个概率为 0.75 的观测。每轮成功 200 次，失败 0 次。两轮标准输出逐字节相同。
- Tester 用 `erfc` 和二分法独立复算分位数。六个统计量与参考值的绝对差均小于 1e−10。外部进程另用 60 次二分复算，最大绝对差约为 5.55 × 10⁻¹⁷。

| 参数 | 偏差 | RMSE | 均值的 Monte Carlo 标准误 |
|---|---:|---:|---:|
| 截距 | −0.00443254 | 0.14056385 | 0.00995935 |
| 斜率 | −0.00273897 | 0.19754752 | 0.01400243 |

两项绝对偏差均低于 0.10，RMSE 均低于 0.30。单一样本量的小型实验只能验证该场景的正确性和可重复性。

| 复核对象 | SHA-256 |
|---|---|
| `probit.py` | `adf210115a1bff49d5d9669348351bcac95766b4e02d9b6247b6cd19bf36736e` |
| `test_probit.py` | `3c9a7bf0d2d02c610a3700ec3ef5bc70da8b4e1ecc9cb97c3bc5c42ec9f704a5` |
| `simulate.py` | `210e5a13f5294485726dd3e62831e3f202ec60f484c294f116a3a206299cb270` |
| Windows 原始 JSON 标准输出，含 CRLF | `01e7790b4ef870bef7d67e65b9b5dbdc4e88adfe53de52ab93a81cc5cd1864f9` |

## 角色执行记录与最终审核

下列时间来自本机调度日志，时区为 UTC+8。六个角色都通过真实模型调用，包含两次并行写入尝试。调度器的八次退出码均为 0。

| Profile | 时间 | 结果 |
|---|---|---|
| `statsclaw-planner-v2` | 11:20–11:23 | 完成推导、理解记录及三份规格 |
| `statsclaw-builder-v2` | 11:25–11:29，11:30–11:33 | 写出估计器和测试，独立工作树提交失败 |
| `statsclaw-simulator-v2` | 11:25–11:29，11:30–11:33 | 写出模拟程序并检查驱动逻辑，独立工作树提交失败 |
| `statsclaw-tester-v2` | 11:52–11:56 | 对核验后接续的代码执行真实测试、模拟与独立复算，生成 `audit.md` |
| `statsclaw-scriber-v2` | 11:59–12:02 | 生成说明、架构图及过程记录。Git 暂存返回 128，发出 `BLOCK` |
| `statsclaw-reviewer-v2` | 12:03–12:06 | 只读核查，返回数值 `PASS`、工作流 `STOP` |

Scriber 的新工作树仍从初始提交创建。测试进程提供三份已核验源码的副本供其阅读，在清理前留存文档，按 `docs.md` 所列哈希核对后将两份文档放回测试项目。`ARCHITECTURE.md` 的两个副本逐字节一致。项目里的五个产物均未提交。

Reviewer 在 `read-only` 下核对规格、实际源码、模拟结果、日志、哈希和 Git 状态。审核前后，目标项目根目录的文件清单和 SHA-256 一致。调度器将最终消息保存为 `review.md`。报告的 SHA-256 为 `fb424f55eb80f4c3d0aacfaf732eb3dc8c39329807ddbdb80012a63f0fac4651`。本次没有重复第一阶段的主动写入拒绝测试。

## 仍需解决

1. **工作树无法交付，且清理可能丢失未提交的产物。** 本轮按范围保留原有调度和合并逻辑。建议单独修复，优先在工作树存在未提交文件时保留现场并返回非零状态，再验证在现有安全边界内完成本地 Git 暂存、提交与集成的方式。
2. **首次启动取决于 Codex 的 Windows 沙箱初始化。** 新环境应先完成 Codex 自身的初始化。没有测试其他 CLI 版本。交互式 Leader 自动调度、系统级跨目录读隔离和并行快进合并都没有通过本轮验收。
3. **复验条件**为在全新无远程测试项目中重新执行六角色流程，取消外部文件留存与人工接续。必须检查目标项目中的实际提交、文件哈希和 Tester 输入，故障时确认返回非零且保留未提交产物。最后重新进行只读审核。

本机实验记录保留在 `%USERPROFILE%\StatsClaw-Windows-Test\probit-20261216`。其中 `project` 是合成项目，`run` 包含审核、测试及过程报告，`lanes` 保存各角色的输入和输出，`evidence` 保存留存副本。这些内容没有加入框架仓库。
