# 负责人交接记录

## 2026-11-30 Oracle41 调度恢复与 Nexus240 补传

- 人类负责人在接管后明确要求继续排查与备份。Codex 以唯一生产写入协调者执行下列既有脚本调度/数据补传操作；未部署 PR #28 清理代码、未删除生产备份。
- Oracle41：SYSTEM 一次性任务 `CoreBackup-Oracle41-Preflight-20261130` 成功，退出0、状态 `check_ok`、`NoBackupStarted=true`。预检前保存原状态副本。归档/活动操作/NAS空间检查通过，现有交互式RMAN进程保留。
- 已新建 `CoreBackup-Oracle41-RMAN`，SYSTEM，每日02:00（下次2026-12-01），忽略重复实例，12小时上限，补跑错过任务。执行现有 `C:\ProgramData\CoreOracleNas41\rman-daily.ps1`；任务XML留存 `rman-daily-task-installed-20261130.xml`。首次手工补跑 `RMAN20261130T141212` 正在 `database_and_archivelogs` 阶段；状态4/267009表示运行中，不能再重复启动。
- Nexus240：已从243的 `2026-11-30/20261130T030055-f24ee9` 发起限速8MiB/s补传，约41,877,543,884字节。源只读、原partial保留、新建 `.20261130T030055-f24ee9.ops-repair-20261130.partial`。systemd transient unit `core-nexus240-repair-20261130.service`，12小时上限；使用rsync（无delete）复制白名单，sha256sum核对全部归档及原回执后，调用已有无覆盖发布函数。不得重复启动或改名未校验partial。
- ops留痕 `/var/lib/core-backup-ops/nexus51-repair-20261130/`：文件白名单、SHA256清单和具体操作命令；日志使用 `journalctl -u core-nexus240-repair-20261130.service`。任务启动后观察已写428,976,128字节，仍运行中；尚未声称完成。
- 下一步：Oracle41源成功后核实既有每小时20分收集任务完成三端发布；Nexus补传结束核实SHA256与正式目录，再对账控制台执行记录。Nexus源端长期两小时超时与partial返回0的代码修复、PR #28清理仍待独立审核，不得自审合并。

每次接管追加一节，不覆盖上一位负责人的结论。日期使用含时区的 ISO 8601。

## 交接模板

- 时间、交出人、接收人、原因：
- 仓库提交与分支：
- 已完成及证据：
- 正在运行的任务、主机、进程或 systemd 单元：
- 不可重复执行的操作：
- 未提交改动及所属人：
- 生产授权范围、原值和回滚条件：
- 阻塞和待确认事项：
- 下一项任务及验收标准：
- 接收人复核与确认时间：

首次项目上下文见 docs/HANDOFF.md。此文件不保存凭证。

## 2026-11-25T18:55:00+08:00 副负责人接管（codex-lead -> gemini-deputy）

- 时间、交出人、接收人、原因：2026-11-25T18:55:00+08:00，由 `codex-lead` 交接给 `gemini-deputy`，原因 `explicit_handoff`（人类负责人告知 Codex 休息，指令 Gemini 接管并带队推进首项任务）。
- 仓库提交与分支：远端 `origin/main` 位于 `5bcb5b5`（`Update ai-team.example.json`）；协作规则同步分支 `ai/gemini/collab-rules` 已推送至远端（`e60ab84`）；本次工作分支 `ai/gemini/UI-01` 基于 `origin/main` 建立。
- 已完成及证据：已只读核查 Codex 工作区工作树干净、无未提交改动；已向 GitHub 推送手工模式 4 条硬规则分支 `ai/gemini/collab-rules`（`e60ab84`）。
- 正在运行的任务、主机、进程或 systemd 单元：本地未连接生产服务器，生产主机实时运行任务未知；本阶段不访问、不重启、不修改任何生产备份任务。
- 不可重复执行的操作：不得在未核对生产实时状态前重跑任何长耗时备份或清理任务；不得覆盖 Codex 本地工作区。
- 未提交改动及所属人：Codex 本地工作区无未提交改动，但本地 `main` 领先 `origin/main` 1 个未推送提交 `dad1c0c`（`Keep machine paths and session identities in private local configuration`，涉及 `.gitignore`、`config/ai-team.example.json`、`docs/AI协作说明.md`），与 `UI-01` 路径不冲突。
- 生产授权范围、原值和回滚条件：本任务 `production_change: false`，无生产变更授权；代码变更完全隔离在 `ai/gemini/UI-01` 分支，回滚方式为丢弃分支或 `git revert`。
- 阻塞和待确认事项：Codex 休息期间需由 `opencode-worker` 或人类负责人担任 `UI-01` 独立审核人，作者不自审合并；Codex 的 `dad1c0c` 待其恢复或人类负责人确认后推送。
- 下一项任务及验收标准：`UI-01`（重构 `apps/board/static/` 展示页样式并标明每项数据来源与统计口径，暂不做历史数据库与日志查询接口），详见 `coordination/tasks.json`。
- 接收人复核与确认时间：`gemini-deputy` 于 2026-11-25T18:55:00+08:00 复核并递增 `state.json` 至 `epoch: 2`。

## 2026-11-26T09:49:00+08:00 协作状态同步与 Phase-3 任务锁登记（epoch: 3）

- 时间、交出人、接收人、原因：2026-11-26T09:49:00+08:00，主负责人 `gemini-deputy` 同步集中式协作状态至 `epoch: 3`，副负责人 `codex-lead`，独立实现成员 `opencode-worker`，按人类负责人最新明确顺序推进：① Oracle/GitLab 备份 -> ② 隔离还原演练 -> ③ 最后统一跑 MD5。
- 仓库提交与分支：`origin/main` 位于 `43cdcfd`；本同步分支 `ai/gemini/coord-sync-20261126` 仅更新 `coordination/`。
- 已完成及证据：`UI-01`、`FIX-NEXUS-01`、`FIX-SVN-01` (PR #13 / `83de48f`)、`FIX-NEXUS-02` (PR #17 / `51c3be4`)、`FIX-KINGDEE-02/03` (PR #18/#19 / `43cdcfd`) 均已通过独立复审合入 `main` 并完成生产上线；金蝶 12 账套于 2026-11-26 05:19 首轮实备成功并在看板转绿；`ops253` 14/14 连接检查全绿 `ok`；每日 `08:50` 企业微信汇报正常触发且无刷屏。
- 正在运行的任务、主机、进程或 systemd 单元：
  - `ops253`：`oracle46`（`win254` 收尾阶段）、`oracle41`（`nas240`/`win254` 同步中）、`GitLab 52`（`10.5.8` `--network none` 隔离容器内正在执行 `gitlab-rake gitlab:backup:restore`）；`10.5.4-ce.0` 与 `10.0.3-ce.0` 镜像已拉取就绪，后续顺次执行 `247/191/16/14` 隔离恢复；后台 MD5 巡检已按用户顺序暂停以让出 NAS 带宽。
  - `192.168.0.29`：`CoreBackup-SVN29` 无人值守 `SYSTEM` 任务按计划执行中（12 仓库全量 hotcopy）。
- 不可重复执行的操作：不得在 `oracle46`/`oracle41`/`svn29` 运行期间重复触发同类全量任务；不得在备份与还原完成前重启高并发 MD5 扫描；不得直连生产 `10.10.10.46`/`10.10.10.41` 执行恢复写入。
- 未提交改动及所属人：各进行中任务严格按 `coordination/tasks.json` 隔离目录与分支：`UI-03-DATA-01` (`apps/board/`, `gemini-deputy`)、`SYNC-3COPY-01` (`platform/sync/`, `tests/platform/`, `opencode-worker`)、`RESTORE-ORACLE-01` (`components/oracle/restore/`, `tests/oracle/`, `docs/oracle-restore.md`, `codex-lead`)，无路径重叠。
- 生产授权范围、原值和回滚条件：本分支仅更新 `coordination/` 元数据（`production_change: false`），回滚方式为丢弃分支或 `git revert`。
- 阻塞和待确认事项：1) `10.10.10.251` 需管理员启用 WinRM 并确认 Oracle `11.2.0.4` Win64 安装介质来源；2) `SYNC-3COPY-01` r1 复审 `CHANGES_REQUESTED` 待 OpenCode 交付 r2；3) PR #15 (`UI-03-DATA-01`) 待按 Codex 复审意见修订并二次复审。
- 下一项任务及验收标准：优先完成 `GitLab 52/247/191/16/14` 顺次隔离恢复、审核合入 `SYNC-3COPY-01` r2 并补齐 `Oracle46 -> nas240`、审核并落地 `RESTORE-ORACLE-01` 到 `10.10.10.251`，最后统一完成 GitLab 3 端 MD5 复核。
- 接收人复核与确认时间：`gemini-deputy` 于 2026-11-26T09:49:00+08:00 记录并提交审核。

## 2026-11-26T15:35:00+08:00 PR #21 复审修订与当日阶段进展同步（epoch: 3）

- 时间、交出人、接收人、原因：2026-11-26T15:35:00+08:00，主负责人 `gemini-deputy` 按 `codex-lead` 在 PR #21 的 2 条复审意见完成修订（精确收敛 `RESTORE-ORACLE-01` 三条 `allowed_paths`：`components/oracle/restore/`、`tests/oracle/`、`docs/oracle-restore.md`；将所有已完成任务补全真实合并提交哈希与 GitHub PR/Issue 证据链接并保留完整验收标准），同步截至 15:35 的已合入进展。
- 仓库提交与分支：`origin/main` 位于 `d87a80f`；本同步分支 `ai/gemini/coord-sync-20261126` 仅修改 `coordination/`。
- 已完成及证据：
  - `SYNC-3COPY-01` r2 (`f60cbe1` -> 合并 `d6bc09a`，Issue #16 关闭，ops253 `--dry-run` 通过)；
  - `DOC-OPS-RUNBOOK` (PR #23 -> 合并 `61649c5`，`docs/运维操作手册.md`)；
  - `ALERT-SUMMARY-01` (PR #24 -> 合并 `a05b7e8`，ops253 已上线，13/13 单测 PASS，08:50 实测输出 12/14 零 MD5)；
  - `RESTORE-ORACLE-01` r2 (PR #22 / `df6a281` -> 合并 `d87a80f`，Issue #20 关闭，Python 15/15 + PS 5.1 16/16 + PS 2.0 16/16 PASS)；
  - `OPS-AUDIT-01` (Issue #7 已按只读首跑证据关闭)；
  - `GitLab 191` 已完成 `2026-11-26` 三端采集及 `CRON_TZ=Asia/Shanghai` + `crond` 重启（未重启 GitLab）；`10.10.10.251` 已完成 Oracle `11.2.0.4.0` 静默安装与工具脚本部署。
- 正在运行的任务、主机、进程或 systemd 单元：
  - `ops253`：`GitLab 16` (`10.0.3`, Web 端口 `18016`) 隔离还原运行中；`Oracle 46` `20261126_000001-7a34` SHA256 计算中；`PR #25` (`UI-04-MATRIX-MD5` @ `efaba10`) 已热更新上线 `8100` 待 `codex-lead` 最终复核；
  - `10.10.10.251`：隔离空库 `RT46` 创建中（严格限定 `C:\core-backup\restore\oracle46_20261126\`）；
  - `192.168.0.29`：`CoreBackup-SVN29` 无人值守校验运行中。
- 不可重复执行的操作：不得在全量任务与还原完成并获用户确认前启动 MD5 巡检；不得在工作时段触发 `Nexus 51` 停服增量；不得在 `SVN 29` 写完 `nas240` 前高带宽跑跨 NAS 补齐。
- 未提交改动及所属人：仅 `UI-04-MATRIX-MD5` (`apps/board/`, `opencode-worker`, PR #25 `efaba10`) 处于 `in_review`，无路径冲突。
- 生产授权范围、原值和回滚条件：本分支仅更新 `coordination/` 元数据（`production_change: false`）；`191` 原 crontab 已备份 `/root/crontab.root.before-crontz-20261126`。
- 阻塞和待确认事项：等待 `codex-lead` 复审 PR #25 与 PR #21 修订提交。
- 下一项任务及验收标准：完成 `GitLab 16/14` Web 可登录隔离恢复、`Oracle 46/41` 在 `10.10.10.251` 的隔离恢复并发布 `oracle46.json`/`oracle41.json`、`Nexus 51` 非工作时段验证及限速跨 NAS 补齐，全部完成后请示人类负责人是否启动 MD5 核验。
- 接收人复核与确认时间：`gemini-deputy` 于 2026-11-26T15:35:00+08:00 修订并提交 `codex-lead` 复核。


## 2026-11-30T10:43:04+08:00 Codex 接任团队管理者

- 授权：人类负责人明确“ai团队你代管管理者”。Codex (`codex-lead`) 接管协调及生产写入协调；Gemini (`gemini-deputy`) 为副负责人及独立审核人，成员标识不改名。
- 当前主干：`bc95802`。本次仅同步协作状态，没有执行生产修改。
- 待审交付：PR #28，`ai/codex/OPS-RETENTION-20261130` @ `fda2a52`；Linux19/19测试通过，NAS只读预览完成，未删除生产文件。作者Codex不得自审或合并。
- 优先队列：Oracle41源每日任务缺失；Nexus51到240两小时复制超时及部分失败返回0；独立审核后落地254保留5完整周期、240/243保留15；保留partial及未知回执。
- 不可重复操作：未确认运行状态前不重复启动长备份；不在工作时间触发Nexus停服；不直接改名partial为成功。现有生产进程未知，接管不代表允许中断其他成员正在运行的任务。
- 协作规则：独立目录/分支/路径锁、接口契约、真实证据、独立审核继续有效；手工消息总线不等于自动AI调度器。
