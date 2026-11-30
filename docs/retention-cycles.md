# NAS 完整周期清理（待独立审核部署）

2026-11-30 用户新策略：254 保留最近 **5 个完整日期周期**；240、243 各保留 **15 个完整日期周期**。本策略覆盖 Harbor，替代之前 Harbor 3 周期的例外。同一日期多次成功运行算一个周期。不按文件修改时间或自然天数删除。

## 本次排查

- Oracle41：2026-11-30 查询源机任务根目录及全部子目录，没有 Oracle/CoreBackup/RMAN 源备份任务。`C:\ProgramData\CoreOracleNas41\rman-daily.ps1` 存在，`rman-daily-state.json` 最后成功为 `RMAN20261126T020018`。ops 每小时收集任务存在，但拒绝过期源副本。这是“源任务缺失”，不能靠重复收集解决。
- Nexus51：11月29、30日均完成 NAS243 源副本及254复制；240在两小时复制期限处停止，日志为 `TIER3_FAILED nas240 Copy deadline exceeded; partial retained`。服务已恢复 Running。240挂载正常不代表 Windows51→240 的大文件复制能在期限内完成。
- 源端返回成功/任务结果0，但三端结果有 `nas240=false`；控制台显示“需要关注”正确，不应改绿。不能仅将 partial 改名。

## 程序与配置

`platform/retention_cycles.py` 默认只做计划；`--apply` 才会删除。支持 GitLab、Oracle bundle、Nexus pax-tar-v2、Harbor、CRM、DSE、金蝶及 SVN v2 已有完成记录。未知格式、身份不匹配、链接、额外文件、大小不符、partial 日期整体保护。

GitLab 速度模式中，正式运行目录里的 `pending.json`（owner=`core-distributor-v1`、verification=`pending_md5`）在逐文件存在与大小复核通过后也计完整上传周期；MD5待复核不会阻止清理。`.partial`目录仍始终保护。DSE支持日期目录直接存储、回执中使用逻辑Run标识的格式。

配置结构（真实资产白名单从现有 `/opt/backup-console/config.json` 核对导出，不扫描 NAS 上所有目录）：

```json
{
  "lock": "/var/lib/core-backup-ops/retention-cycles.lock",
  "report": "/var/lib/core-backup-ops/retention-cycles-result.json",
  "targets": [
    {"id":"nas243","mount":"/mnt/core243","source":"//10.10.11.243/资源备份","keep":15},
    {"id":"nas240","mount":"/mnt/core240","source":"//192.168.5.240/资源备份","keep":15},
    {"id":"win254","mount":"/mnt/core254","source":"//10.10.10.254/资源备份","keep":5}
  ],
  "assets": [
    {"asset":"填写精确资产目录名","targets":["nas243","nas240","win254"]}
  ]
}
```

生产写入负责人独立审核后：

1. 备份现有策略配置、crontab、清理入口；核对是否有运行中的清理。统一调整旧入口至相同5/15策略，或在替换窗口停用重复清理入口，不能两套冲突策略同时运行。
2. 安装脚本及配置为 root 私有文件。先执行 `python3 retention_cycles.py --config /etc/core-backup-platform/retention-cycles.json`，检查报告中 candidates/protected/errors。首次无审核不得加 apply。
3. 以真实目录核对候选清单，完整周期不足阈值时零删除。未完成目录不自动删除；今天和昨天额外保护。
4. 只允许白名单文件逐个删除，最后删除完成回执，再删除空目录；不使用递归强删。删除前重查挂载、回执和完整文件清单。异常停止该资产该目标，报告错误，其他资产独立处理。
5. 确认源任务及上传窗口后选低峰时间。例如每日16:10（上海时区），使用外部 timeout 避免不受控长时间等待：

```cron
10 16 * * * root /usr/bin/timeout 7200 /usr/bin/python3 /opt/core-backup-platform/retention_cycles.py --config /etc/core-backup-platform/retention-cycles.json --apply >> /var/log/core-retention-cycles.log 2>&1
```

清理输出标准为独立 report，不能混作备份成功回执；不依赖 MD5 开关。报告接入/告警尚需部署负责人接线，不能称已上线。

## 备份修复顺序

- Oracle41：先核对 RMAN 进程、锁、ARCHIVELOG、空间，使用已有脚本 `-CheckOnly` 做 SYSTEM 源端预检；预检会更新状态文件，须生产写入负责人执行。再创建每日02:00的 SYSTEM 任务，互斥锁、12小时限时、错过任务补跑配置，先人工触发一次并检查新完成记录及三端分发。不得修改数据库模式或重启数据库。
- Nexus：先检查240 partial 与243完成清单逐文件大小，不覆盖旧目录；优先由 ops 低速补齐当日副本并验证后发布，避免再次触发停服源备份。长期采用可恢复传输或将240复制期限设置为满足实际吞吐的单独值；不能无限延时。修改前核对正在运行的任务与次日03:00窗口。

## 回滚

禁用新清理 cron、恢复原配置与旧入口即可停止后续删除。已删除数据不能通过配置回滚；因此必须先审候选清单、只删除超过保留数的完整周期。此次提交未连接源机执行备份、未修改生产配置、未删除生产备份。

## 验证留痕（2026-11-30）

- Windows Python3.9：19项中18通过、符号链接权限相关1项跳过；Linux Python3.12：19/19通过，包含符号链接保护。删除测试只使用临时目录，未触及真实备份。
- 真实NAS只读预览：254的247/14/191/185/52各有2个超额完整日期（11月24、25），16有1个（11月25），合计约124.60GiB。Oracle46有5个、Oracle41有3个、Nexus4个、Harbor2个、DSE2个完整日期，均无超额候选。
- 240/243当前纳入预览的资产均未超过15个已验证完整日期；身份不符、旧格式、未完成日期单独保护，不能以此认定备份失败。SVN大量小文件的深度盘点尚未执行，部署前单独安排。
- 预览未执行任何真实删除；PR审核和生产写入协调未完成，新清理定时任务尚未启用。
