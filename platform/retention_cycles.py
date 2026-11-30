"""Receipt-whitelisted complete-date retention. Default is a read-only plan.

Deployment and --apply require independent review by the production writer.
Unknown receipts, partial dates, links, extra entries and size mismatches are
protected. No recursive deletion, source deletion or MD5 operation is used.
"""
import argparse
import datetime as dt
import json
import os
import re
import stat
from pathlib import Path

OWNERS = {'core-distributor-v1', 'oracle-logical-v1', 'oracle-rman-v1',
          'nexus-direct-v1', 'harbor-ops-v1', 'crm-direct-v1',
          'dse-standard-adapter-v1', 'kingdee-nas-v1', 'svn-hotcopy-v2'}
RECEIPTS = ('complete.json', 'backup-result.json', 'hotcopy-result.json', 'pending.json')


def member(value):
    if not isinstance(value, str) or not value or '\x00' in value:
        raise ValueError('Invalid member')
    value = value.replace('\\', '/')
    if value.startswith('/') or ':' in value or any(x in ('', '.', '..') for x in value.split('/')):
        raise ValueError('Unsafe member')
    return value


def inventory(run, asset, date, flat=False):
    if run.is_symlink() or not run.is_dir() or run.name.startswith('.') or '.partial' in run.name:
        raise ValueError('Unpublished or linked run')
    receipts = [n for n in RECEIPTS if (run / n).is_file()]
    if len(receipts) != 1:
        raise ValueError('Exactly one supported receipt required')
    receipt = receipts[0]
    rp = run / receipt
    if rp.is_symlink() or rp.stat().st_size > 32 * 1024 ** 2:
        raise ValueError('Linked or oversized receipt')
    r = json.loads(rp.read_text(encoding='utf-8-sig'))
    owner = r.get('owner', r.get('Owner'))
    if owner not in OWNERS or r.get('asset', r.get('Asset')) != asset or r.get('date', r.get('Date')) != date:
        raise ValueError('Unknown owner or identity mismatch')
    if receipt == 'pending.json' and (owner != 'core-distributor-v1' or r.get('verification') != 'pending_md5'):
        raise ValueError('Only published size-checked GitLab pending-MD5 receipts supported')
    if str(r.get('status', r.get('Status', ''))).lower() in ('failed', 'error', 'partial', 'running'):
        raise ValueError('Unsuccessful receipt')
    rid = r.get('run', r.get('Run'))
    if rid is not None and (not isinstance(rid, str) or member(rid) != rid or (not flat and rid != run.name)):
        raise ValueError('Run mismatch')
    files, dirs = {}, set()
    if owner == 'svn-hotcopy-v2':
        if r.get('Status') != 'hotcopy_verified' or r.get('SmallTest') is not False or not r.get('Repositories'):
            raise ValueError('SVN full verification missing')
        entries = r.get('Files')
        if not isinstance(entries, list):
            raise ValueError('SVN inventory missing')
        pairs = [(x['Name'], x['Bytes']) for x in entries]
        dirs = {member(x) for x in r['Directories']}
    elif owner == 'nexus-direct-v1':
        if r.get('Format') != 'pax-tar-v2' or r.get('Verification') != 'size_and_writer_sha256':
            raise ValueError('Nexus native receipt missing')
        pairs = [(x['Name'], x['Bytes']) for x in r['Archives']]
    elif owner == 'crm-direct-v1':
        if r.get('verification') != 'SQL CHECKSUM and RESTORE VERIFYONLY':
            raise ValueError('CRM verification missing')
        pairs = [(r['file'], r['bytes'])]
    elif isinstance(r.get('files'), dict):
        pairs = [(n, x['size']) for n, x in r['files'].items()]
    elif owner == 'kingdee-nas-v1' and isinstance(r.get('files'), list):
        pairs = [(x['name'], x['bytes']) for x in r['files']]
    else:
        raise ValueError('Unsupported inventory')
    if not pairs:
        raise ValueError('Empty inventory')
    for name, size in pairs:
        name = member(name)
        if name in files or name in RECEIPTS or type(size) is not int or size < 0 or (size == 0 and owner != 'svn-hotcopy-v2'):
            raise ValueError('Invalid/duplicate payload')
        files[name] = size
        parent = Path(name).parent
        while str(parent) != '.':
            dirs.add(parent.as_posix()); parent = parent.parent
    actual_files, actual_dirs = {}, set()
    for base, names, leaves in os.walk(run, followlinks=False):
        for name in names + leaves:
            p = Path(base) / name
            s = p.lstat()
            rel = p.relative_to(run).as_posix()
            if stat.S_ISLNK(s.st_mode):
                raise ValueError('Linked entry')
            if stat.S_ISDIR(s.st_mode):
                actual_dirs.add(rel)
            elif stat.S_ISREG(s.st_mode):
                actual_files[rel] = s.st_size
            else:
                raise ValueError('Special entry')
    expected = dict(files, **{receipt: rp.stat().st_size})
    if actual_files != expected or actual_dirs != dirs:
        raise ValueError('Extra/missing entries or size mismatch')
    return {'path': str(run), 'receipt': receipt, 'files': files,
            'directories': sorted(dirs, key=lambda x: (-x.count('/'), x)),
            'receipt_text': rp.read_text(encoding='utf-8-sig')}


def cycle(day, asset):
    if day.is_symlink() or not day.is_dir():
        raise ValueError('Linked/non-directory cycle')
    if any((day / n).exists() for n in RECEIPTS):
        return [inventory(day, asset, day.name, flat=True)]
    runs = list(day.iterdir())
    if not runs:
        raise ValueError('Empty cycle')
    return [inventory(run, asset, day.name) for run in runs]


def plan(root, asset, keep, today=None):
    if type(keep) is not int or keep < 1 or Path(asset).name != asset or member(asset) != asset:
        raise ValueError('Invalid asset or keep count')
    today = today or dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    if root.is_symlink() or not root.is_dir():
        raise ValueError('Asset root unavailable or linked')
    valid, protected = [], []
    for day in sorted(root.iterdir(), reverse=True):
        try:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day.name):
                raise ValueError('Not a date cycle')
            date = dt.date.fromisoformat(day.name)
            if date > today:
                raise ValueError('Future cycle')
            runs = cycle(day, asset)
            valid.append({'date': day.name, 'path': str(day), 'runs': runs,
                          'bytes': sum(sum(r['files'].values()) for r in runs)})
        except (ValueError, OSError, KeyError, TypeError) as e:
            protected.append({'path': str(day), 'reason': str(e)})
    # Never delete today's/yesterday's files even with a tiny keep value.
    candidates = [d for d in valid[keep:] if (today-dt.date.fromisoformat(d['date'])).days >= 2]
    return {'keep': keep, 'complete_cycles': len(valid), 'retained_dates': [x['date'] for x in valid[:keep]],
            'candidates': candidates, 'protected': protected}


def exact_mount(target):
    import subprocess
    fs = json.loads(subprocess.check_output(['findmnt', '-J', '-M', target['mount'], '-o', 'SOURCE,FSTYPE'], timeout=10))['filesystems']
    if len(fs) != 1 or fs[0]['fstype'] != 'cifs' or fs[0]['source'] != target['source']:
        raise ValueError('Exact CIFS mount required')


def apply_cycle(day, asset, target, guard=exact_mount):
    """Revalidate the entire cycle before unlinking only receipt-listed members.

    Receipt is removed last per run; a failed deletion cannot retain a false
    complete inventory. No rmtree or wildcard deletion is used.
    """
    guard(target)
    p = Path(day['path'])
    root = Path(target['mount']) / asset
    if p.parent != root or root.is_symlink() or p.is_symlink() or p.resolve() != p.absolute():
        raise ValueError('Deletion outside exact asset root')
    if cycle(p, asset) != day['runs']:
        raise ValueError('Cycle changed since plan')
    for r in day['runs']:
        run = Path(r['path'])
        for name in r['files']:
            guard(target); (run / name).unlink()
        for name in r['directories']:
            (run / name).rmdir()
        (run / r['receipt']).unlink()
        if run != p:
            run.rmdir()
    p.rmdir()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--config', required=True); p.add_argument('--apply', action='store_true')
    a = p.parse_args(); c = json.loads(Path(a.config).read_text(encoding='utf-8-sig'))
    import fcntl
    os.umask(0o077)
    with open(c['lock'], 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        report = {'sampled': dt.datetime.now(dt.timezone.utc).isoformat(), 'mode': 'apply' if a.apply else 'plan', 'results': [], 'errors': []}
        for target in c['targets']:
            for asset in c['assets']:
                if target['id'] not in asset['targets']:
                    continue
                try:
                    exact_mount(target)
                    r = plan(Path(target['mount']) / asset['asset'], asset['asset'], target['keep'])
                    r.update(asset=asset['asset'], target=target['id'], deleted=[])
                    if a.apply:
                        for d in r['candidates']:
                            apply_cycle(d, asset['asset'], target); r['deleted'].append(d['date'])
                    report['results'].append(r)
                except Exception as e:
                    report['errors'].append({'asset': asset['asset'], 'target': target['id'], 'error': str(e)})
        out = Path(c['report']); tmp = out.with_suffix('.tmp')
        tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8'); tmp.replace(out)
        print(json.dumps({'mode': report['mode'], 'pairs': len(report['results']), 'errors': len(report['errors']), 'deleted_cycles': sum(len(r['deleted']) for r in report['results'])}))
        return 1 if report['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
