"""NAS health/copy incident notifications; no remount, backup or deletion.

Every NAS I/O probe runs in a bounded subprocess with a per-target flock so
an uninterruptible CIFS call cannot accumulate one new blocked probe/minute.
Notification state is independent of backup results and the daily report.
"""
import argparse
import datetime as dt
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path


def stamp():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='seconds')


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def save(path, value):
    p = Path(path); tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(p)


def transition(old, ok, detail, now, failures=3, recoveries=2):
    s = dict(old)
    s.update(last_checked=stamp(), detail=detail, ok=ok)
    if ok:
        s['failures'] = 0; s['successes'] = s.get('successes', 0) + 1
        if s.get('notified') and s['successes'] >= recoveries and now >= s.get('retry_at', 0):
            return s, 'recovery'
        if not s.get('notified'):
            s.pop('retry_at', None)
    else:
        s['successes'] = 0; s['failures'] = s.get('failures', 0) + 1
        if not s.get('notified') and s['failures'] >= failures and now >= s.get('retry_at', 0):
            return s, 'failure'
    return s, None


def ack(s, event, success, now):
    s['last_send_ok'] = success
    if success:
        s['notified'] = event == 'failure'
        s['last_sent'] = stamp(); s.pop('retry_at', None)
    else:
        s['retry_at'] = now + 300


def probe(target, state_dir):
    import fcntl
    with open(Path(state_dir) / ('probe-' + target['id'] + '.lock'), 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {'ok': False, 'reason': 'previous_probe_still_waiting_for_io'}
        p = Path(target['mount'])
        if p.is_symlink():
            return {'ok': False, 'reason': 'mountpoint_is_symlink'}
        r = subprocess.run(['findmnt', '-J', '-M', str(p), '-o', 'SOURCE,FSTYPE'], capture_output=True, text=True, timeout=3)
        if r.returncode:
            return {'ok': False, 'reason': 'unmounted'}
        fs = json.loads(r.stdout).get('filesystems', [])
        if len(fs) != 1 or fs[0]['fstype'] not in ('cifs', 'smb3') or fs[0]['source'] != target['source']:
            return {'ok': False, 'reason': 'unexpected_mount'}
        try:
            with socket.create_connection((target['host'], 445), timeout=2):
                pass
        except OSError:
            return {'ok': False, 'reason': 'smb445_unreachable'}
        space = os.statvfs(p)
        return {'ok': True, 'reason': 'mounted_smb_metadata_ok', 'free_bytes': space.f_bavail * space.f_frsize}


def bounded_probe(config_path, target, timeout=10):
    cmd = [sys.executable, str(Path(__file__).resolve()), '--config', str(config_path), '--probe', target['id']]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        out, _ = p.communicate(timeout=timeout)
        if p.returncode:
            return {'ok': False, 'reason': 'probe_error'}
        return json.loads(out)
    except subprocess.TimeoutExpired:
        p.kill()  # Do not wait indefinitely for a process in kernel D state.
        return {'ok': False, 'reason': 'cifs_io_probe_timeout'}
    except (ValueError, OSError):
        return {'ok': False, 'reason': 'invalid_probe_response'}


def copy_checks(snapshot, now, max_age=1800):
    sampled = dt.datetime.fromisoformat(snapshot['sampled']).timestamp()
    if not -60 <= now - sampled <= max_age:
        return {'collector:snapshot': (False, '采集快照过期，无法确认副本状态')}
    result = {'collector:snapshot': (True, '采集快照已更新')}
    for a in snapshot.get('assets', []):
        ex = a.get('execution') or {}
        targets = ex.get('targets') or {}
        observer = ex.get('observer') or {}
        # A backup still running has no final transfer result yet.
        if ex.get('status') in ('running', 'collecting') or str(observer.get('task_state')) == '4':
            continue
        run = ex.get('run')
        if not run or not isinstance(targets, dict):
            continue
        for target, status in targets.items():
            if type(status) is not bool:
                continue
            # A verified published repair supersedes the original failed copy.
            published = any(c.get('target') == target and c.get('run') == run and c.get('status') == 'receipt_found'
                            for c in a.get('copies', []))
            ok = status or published
            result['copy:' + str(a['id']) + ':' + target] = (
                ok, a.get('name', str(a['id'])) + '；批次=' + str(run) + '；目标=' + target +
                ('；副本已发布' if ok else '；副本未完成（不等同于NAS掉线）'))
    return result


def send(webhook_config, message):
    from urllib.request import Request, urlopen
    c = load(webhook_config)
    if c.get('Enabled') is not True:
        return False
    url = str(c.get('WebhookUrl', '')).strip()
    if not url.startswith('https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key='):
        return False
    data = json.dumps({'msgtype': 'text', 'text': {'content': message}}, ensure_ascii=False).encode('utf-8')
    try:
        with urlopen(Request(url, data, {'Content-Type': 'application/json'}), timeout=8) as response:
            return json.loads(response.read(65536)).get('errcode') == 0
    except Exception:
        return False  # Do not log URLs, keys, tokens or exception bodies.


def run(c, config_path, deliver=True):
    state_path = Path(c['state_dir']) / 'state.json'
    state = load(state_path) if state_path.exists() else {'incidents': {}}
    now = time.time(); checks = {}; probes = {}
    for t in c['targets']:
        r = bounded_probe(config_path, t); probes[t['id']] = r
        reasons = {'unmounted': '挂载不存在', 'unexpected_mount': '挂载来源或类型不匹配',
                   'mountpoint_is_symlink': '挂载路径异常', 'smb445_unreachable': 'SMB445连接失败',
                   'cifs_io_probe_timeout': '文件系统响应超时（不能直接认定掉线）',
                   'previous_probe_still_waiting_for_io': '上次文件系统探测仍在等待I/O',
                   'mounted_smb_metadata_ok': '挂载、SMB连接及空间查询正常',
                   'probe_error': '探测执行失败', 'invalid_probe_response': '探测返回不完整'}
        checks['nas:' + t['id']] = (r['ok'], t['id'] + ' ' + t['host'] + ' ' + t['mount'] + '；' + reasons.get(r['reason'], r['reason']))
    try:
        checks.update(copy_checks(load(c['snapshot']), now, c.get('snapshot_max_age_seconds', 1800)))
    except (OSError, ValueError, KeyError, TypeError):
        checks['collector:snapshot'] = (False, '采集快照不可用，无法确认副本状态')
    events = []; attempted = 0
    for key, (ok, detail) in checks.items():
        s, event = transition(state['incidents'].get(key, {}), ok, detail, now,
                              c.get('failure_threshold', 3), c.get('recovery_threshold', 2))
        if event:
            message = '【核心备份' + ('异常' if event == 'failure' else '恢复') + '】\n' + detail + '\n时间：' + stamp() + '\n详情：' + c['details_url']
            should_send = deliver and attempted < c.get('max_notifications_per_run', 2)
            sent = send(c['webhook_config'], message) if should_send else False
            if should_send:
                attempted += 1
                ack(s, event, sent, now)
            events.append({'key': key, 'event': event, 'sent': sent, 'deferred': deliver and not should_send, 'detail': detail})
        state['incidents'][key] = s
        # Persist each acknowledgement before another network request: a later
        # timeout must not cause earlier successful messages to be resent.
        if deliver:
            save(state_path, state)
    state.update(sampled=stamp(), probes=probes, events=events, delivery_enabled=deliver)
    save(state_path, state)
    with open(Path(c['state_dir']) / 'events.jsonl', 'a', encoding='utf-8') as f:
        for event in events:
            f.write(json.dumps(dict(event, sampled=state['sampled']), ensure_ascii=False) + '\n')
    print(json.dumps({'sampled': state['sampled'], 'checks': len(checks), 'events': events}, ensure_ascii=False))
    return state


def main():
    p = argparse.ArgumentParser(); p.add_argument('--config', required=True)
    p.add_argument('--probe'); p.add_argument('--no-send', action='store_true'); p.add_argument('--test-send', action='store_true')
    a = p.parse_args(); c = load(a.config)
    os.umask(0o077); Path(c['state_dir']).mkdir(parents=True, exist_ok=True, mode=0o700)
    if a.probe:
        t = next(t for t in c['targets'] if t['id'] == a.probe)
        try:
            print(json.dumps(probe(t, c['state_dir'])))
        except Exception:
            print(json.dumps({'ok': False, 'reason': 'probe_error'}))
        return 0
    import fcntl
    with open(Path(c['state_dir']) / 'monitor.lock', 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('MONITOR_ALREADY_RUNNING'); return 0
        if a.test_send:
            ok = send(c['webhook_config'], '【核心备份告警联通测试】\nNAS监控已部署：每分钟检查，连续3次异常通知一次，连续2次正常后恢复通知；副本未完成单独告警。此消息为测试，不表示NAS发生故障。\n时间：' + stamp())
            save(Path(c['state_dir']) / 'webhook-test.json', {'sampled': stamp(), 'ok': ok})
            print('WEBHOOK_TEST_OK' if ok else 'WEBHOOK_TEST_FAILED'); return 0 if ok else 1
        run(c, a.config, deliver=not a.no_send)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
