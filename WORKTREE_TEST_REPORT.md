# Windows Git 工作树验收报告

**本轮针对性验收通过。** 验收使用 Windows 11、原生 Codex CLI 0.177.4、Git for Windows 2.49.0.windows.1 和 Git Bash。三个真实模型会话使用 `gpt-6.3-astra`，角色加载各自原有的 `statsclaw-<role>-v2` Profile。全部 Git 写操作限于独立的无远程测试仓库。

## 1. 权限诊断

诊断根目录为 `%USERPROFILE%\StatsClaw-Windows-Test\worktree-20261217`。以下路径均相对于该目录。`git rev-parse --git-dir` 和 `git rev-parse --git-common-dir` 实际返回 Windows 绝对路径。锁路径通过 `git rev-parse --path-format=absolute --git-path index.lock` 得出。

| 角色 | 工作树路径 | `--git-dir` | `--git-common-dir` |
|---|---|---|---|
| Builder | `builder worktree` | `repo with space/.git/worktrees/builder-worktree` | `repo with space/.git` |
| Simulator | `simulator worktree` | `repo with space/.git/worktrees/simulator-worktree` | `repo with space/.git` |
| Scriber | `scriber worktree` | `repo with space/.git/worktrees/scriber-worktree` | `repo with space/.git` |

三者的 `index.lock` 都位于各自的 `--git-dir` 目录中，工作树文件和 Git 索引由不同路径承载。对照如下。

| Windows 权限实验 | 实际观察 |
|---|---|
| 默认 `:workspace` | 能创建 `sample.txt`。`git --no-optional-locks status --short` 返回 `?? sample.txt`。`git add` 因 `index.lock: Permission denied` 返回 128。 |
| 通过旧式 `sandbox_workspace_write.writable_roots` 指定 Git 路径 | 单独加入各角色的 `git-dir` 或同时加入所需对象、引用和 reflog 目录，仍然在 `index.lock` 处返回 128。 |
| 普通 Windows 用户的对照执行 | 同一 Builder 工作树的 `git add` 和 `git commit` 成功，提交为 `c525ca1`。 |
| `:workspace` 派生权限，精确指定 Git 写入目录 | 暂存和提交成功，诊断提交为 `d4c44ea` 和 `96cfa85`。配置目录下的探测文件、通用分支引用目录下的探测文件、其他工作树元数据以及工作区之外的探测文件均无法写入。 |

诊断日志包括 `default-workspace.log`、`per-worktree-workspace.log`、`minimal-plus-shared-storage-workspace.log`、`exact-permissions-file.log` 和 `permissions-scope.log`。修复和权限范围见 [WORKTREE_FIX_REPORT.md](WORKTREE_FIX_REPORT.md)。

## 2. 真实角色与真实 Git

测试从普通 Windows 进程启动 `scripts/dispatch.sh`，使用已登录的隔离 Codex 环境。每个角色只处理一个合成文本文件。Builder 与 Simulator 并行，各自从 `086312d` 创建工作树。Scriber 在二者集成后运行。三个会话均记录了自己的工作目录、Git 元数据路径及命令退出码。

| 验收项 | 观察结果 |
|---|---|
| Builder 暂存与提交 | `git status`、`git add`、`git commit` 均返回 0，提交 `cde31f3`，包含 `builder-fixture.txt`。 |
| Simulator 暂存与提交 | 三项 Git 命令均返回 0，提交 `ba448c1`，包含 `simulator-fixture.txt`。 |
| Builder 和 Simulator 正确集成 | Simulator 先快进。Builder 并行分支随后由 `ort` 完成三方合并。`884e9ea` 的两个父提交为 `ba448c1` 与 `cde31f3`，目标工作区含两个文件。 |
| Scriber 暂存与提交 | 三项 Git 命令均返回 0。提交 `89b8b2d` 快进至 `main`，包含 `scriber-fixture.txt`。 |
| 集成及清理核验 | `main` 的 HEAD 为 `89b8b2d`，三次角色提交均可达。三个文件内容与任务完全一致。目标仓库状态干净，仅剩主工作树。三个调度退出码均为 0。 |

三个真实会话的日志中仍有 `packed-refs.lock: Permission denied`。各次提交均返回 0，没有放开该共享锁文件。合并由父调度器执行，子会话保留 Windows 沙箱。原始证据保存在隔离根目录下的 `dispatch real/runs/<role>/ACCEPT-1`，每个角色包括 `git-result.txt` 和 `.dispatch-<role>.*`。

## 3. 失败保留与退出码

通过 [test_worktree_dispatch.py](tests/test_worktree_dispatch.py) 使用真实 Git、确定性的 Codex 测试替身和新的临时仓库。测试替身控制子进程行为，触发的提交、冲突、锁和清理操作全部由本机 Git 执行。

| 用例 | 调度退出码 | 实际保留或集成结果 |
|---|---:|---|
| `pre-commit` 拒绝提交，模拟模型仍退出 0 | 5 | 原分支不动，保留工作树、暂存的 `output.txt` 和失败日志。用同一个 ID 重试也返回 5，并保留原现场。 |
| 同一文件的真实三方合并冲突 | 5 | 记录 `CONFLICT`，中止本次合并。保留角色提交、工作树和未提交的忽略文件 `ignored.txt`，目标保留自己的内容且状态干净。 |
| 子进程写出文件后返回 73 | 73 | 保留未跟踪的 `output.txt`、工作树和日志。目标分支不动。 |
| 已提交一部分，另有普通未提交文件 | 5 | 合并前停止，保留提交、额外文件和日志。 |
| `git commit --allow-empty` 成功但文件树无净变化 | 5 | 不集成空提交，保留分支及工作树。 |
| Git 锁定工作树，故意让清理失败 | 0 | 有效提交已经集成，工作树留存，日志明确记录清理失败。 |
| 正常提交、合并和清理 | 0 | 提交文件进入目标，随后移除干净的工作树和已合并分支。 |

最终工作树回归 **7/7 通过**。启动器和角色配置的现有回归 **6/6 通过**。Git Bash `bash -n` 和本轮文件的 `git diff --check` 通过。复跑命令如下。

```powershell
python -B -m unittest discover -s tests -p test_worktree_dispatch.py -v
python -B -m unittest discover -s tests -p test_launchers.py -v
```

日志 `final-test_worktree_dispatch.py.log` 将每个测试映射到其保留的 `final-failure-fixtures` 路径。实际提交失败现场为 `statsclaw git 682rlx8z`，实际合并冲突现场为 `statsclaw git sj4lc1uq`。二者均保留 `REQUEST-1` 下的调度日志和 `data/worktrees/builder-REQUEST-1`。

本轮范围限于工作树。原 Probit 的估计器、模拟程序、容差和 Review 结果保持原状。交互式 Leader 端到端运行及其他 Windows 沙箱实现在本轮未复验。
