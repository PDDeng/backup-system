# NAS即时告警

监控为独立追加任务，不修改源端备份、现有日报、清理策略或挂载。检查ops到243/240/254的精确CIFS挂载、SMB445连接及容量查询。容量查询用于可达性判断，不等于完整性校验或端到端写入测试。

- 每分钟运行一次，连续3次失败推送一次；连续2次正常后推送恢复。正常初始状态不发送。
- 失败持续期间不重复提醒。Webhook发送失败保留待发送状态，至少间隔5分钟重试；检查企业微信 `errcode=0`，不把HTTP200直接视为成功。
- 每轮最多发送2条，剩余事件下一轮处理；每次发送后立即持久化确认，避免后续网络超时导致前面已成功消息重复发送。
- 每个NAS探测子进程有10秒外部期限与独立文件锁。CIFS内核I/O卡住时不累积无限多个探测进程；提示响应超时，不直接称“NAS掉线”。
- 从新鲜的控制台快照单独识别副本未完成，不发送MD5待复核提醒。快照超过30分钟只提示采集异常，不据旧快照认定当前备份失败。正在运行的源端任务跳过副本失败判断。
- 同一批次正式目录出现有效完成记录后，已补齐副本覆盖原生产者失败结果，触发恢复；不同批次不覆盖。
- 通知复用 `/var/lib/backup-board-notify/daily-webhook.json`。不启用旧通用notify配置，避免恢复原有高频通知。

部署文件：

| 文件 | 用途 |
|---|---|
| `/opt/core-backup-platform/nas_alert.py` | 监控程序 |
| `/etc/core-backup-platform/nas-alert.json` | NAS列表、阈值、快照与Webhook配置路径 |
| `/etc/cron.d/core-nas-alert` | 每分钟任务 |
| `/var/lib/core-backup-ops/nas-alert/state.json` | 探测、连续次数与通知结果 |
| `/var/lib/core-backup-ops/nas-alert/events.jsonl` | 异常/恢复发送留痕 |
| `/var/lib/core-backup-ops/nas-alert/webhook-test.json` | 明确标注的测试推送结果 |
| `/var/log/core-nas-alert.log` | 执行日志 |

```cron
* * * * * root /usr/bin/timeout 55 /usr/bin/python3 /opt/core-backup-platform/nas_alert.py --config /etc/core-backup-platform/nas-alert.json >> /var/log/core-nas-alert.log 2>&1
```

验证：纯本机19项单测；源端/NAS不模拟掉线，不卸载挂载。`--no-send` 执行真实探测但不发送；`--test-send` 单独发送明确标注的联通测试，不伪造故障。测试送达只证明Webhook可达，阈值/去重/恢复链路由单测验证，未声称做过真实断线演练。

2026-11-30上线留痕：ops253部署程序版本 `01e9151`，Linux/Windows各19项测试通过。17:08:37明确标注的联通测试返回成功，结果保存在webhook-test.json。cron于17:09:01、17:10:02实际触发，三NAS健康、33项检查完成、无异常推送；没有为测试而卸载NAS或制造故障。本次人类负责人明确要求“现在补齐”后由Codex统一执行生产部署，代码仍提交独立审核，作者未自审合并。

回滚：将新cron移到禁用备份目录，不动原备份/日报；监控程序和状态可保留。禁止将Webhook配置内容写入日志或仓库。状态损坏时不自行清空以免重复告警，应修复原状态后恢复。
