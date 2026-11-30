import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from retention_cycles import plan, apply_cycle, inventory


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.mount = Path(self.temp.name).resolve(); self.root = self.mount / 'asset'; self.root.mkdir()
        self.target = {'mount': str(self.mount), 'id': 'test', 'source': '//test/share'}

    def create(self, date, owner='core-distributor-v1'):
        p = self.root / date / ('run-'+date); p.mkdir(parents=True)
        (p/'data').write_bytes(b'abc')
        r = dict(owner=owner, asset='asset', date=date, run=p.name, files={'data': {'size': 3}})
        (p/'complete.json').write_text(json.dumps(r)); return p

    def test_recent_five_not_five_calendar_days(self):
        for d in ['2026-01-01','2026-02-01','2026-03-01','2026-04-01','2026-05-01','2026-06-01']:
            self.create(d)
        r = plan(self.root, 'asset', 5)
        self.assertEqual([x['date'] for x in r['candidates']], ['2026-01-01'])
        self.assertEqual(len(plan(self.root,'asset',15)['candidates']), 0)

    def test_partial_protects_entire_date(self):
        p=self.create('2026-01-01'); (p.parent/'.bad.partial').mkdir()
        self.assertEqual(plan(self.root,'asset',1)['complete_cycles'],0)

    def test_extra_file_protected(self):
        p=self.create('2026-01-01'); (p/'extra').write_text('preserve')
        self.assertEqual(plan(self.root,'asset',1)['complete_cycles'],0)

    def test_size_mismatch_protected(self):
        p=self.create('2026-01-01'); (p/'data').write_bytes(b'a')
        self.assertEqual(plan(self.root,'asset',1)['complete_cycles'],0)

    def test_unknown_owner_protected(self):
        self.create('2026-01-01','foreign')
        self.assertEqual(plan(self.root,'asset',1)['complete_cycles'],0)

    def test_identity_mismatch(self):
        p=self.create('2026-01-01'); r=json.loads((p/'complete.json').read_text()); r['asset']='wrong'
        (p/'complete.json').write_text(json.dumps(r))
        self.assertEqual(plan(self.root,'asset',1)['complete_cycles'],0)

    def test_changed_after_plan_preserved(self):
        p=self.create('2026-01-01'); self.create('2026-02-01')
        r=plan(self.root,'asset',1); (p/'data').write_bytes(b'changed')
        with self.assertRaises(ValueError):apply_cycle(r['candidates'][0],'asset',self.target,lambda t:None)
        self.assertTrue((p/'complete.json').exists())

    def test_apply_only_old_complete_cycle(self):
        p=self.create('2026-01-01'); q=self.create('2026-02-01')
        d=plan(self.root,'asset',1)['candidates'][0]
        apply_cycle(d,'asset',self.target,lambda t:None)
        self.assertFalse(p.parent.exists()); self.assertTrue(q.exists())

    def test_mount_guard_failure_preserves(self):
        p=self.create('2026-01-01'); self.create('2026-02-01')
        def fail(t):raise ValueError('not mounted')
        with self.assertRaises(ValueError):apply_cycle(plan(self.root,'asset',1)['candidates'][0],'asset',self.target,fail)
        self.assertTrue((p/'data').exists())

    def test_future_and_today_protected_from_deletion(self):
        self.create('2026-01-01'); self.create('2026-01-02'); self.create('2026-01-03')
        r=plan(self.root,'asset',1,dt.date(2026,1,2))
        self.assertEqual(r['candidates'],[]); self.assertEqual(len(r['protected']),1)

    def test_crm_flat_cycle(self):
        p=self.root/'2026-01-01';p.mkdir();(p/'db.bak').write_bytes(b'abc')
        (p/'complete.json').write_text(json.dumps(dict(owner='crm-direct-v1',asset='asset',date=p.name,file='db.bak',bytes=3,verification='SQL CHECKSUM and RESTORE VERIFYONLY')))
        self.assertEqual(plan(self.root,'asset',1)['complete_cycles'],1)

    def test_published_gitlab_pending_md5_counts_without_md5(self):
        p=self.create('2026-01-01');r=json.loads((p/'complete.json').read_text());r['verification']='pending_md5'
        (p/'complete.json').unlink();(p/'pending.json').write_text(json.dumps(r))
        self.assertEqual(plan(self.root,'asset',1)['complete_cycles'],1)

    def test_foreign_pending_receipt_rejected(self):
        p=self.create('2026-01-01','harbor-ops-v1');r=json.loads((p/'complete.json').read_text());r['verification']='pending_md5'
        (p/'complete.json').unlink();(p/'pending.json').write_text(json.dumps(r))
        self.assertEqual(plan(self.root,'asset',1)['complete_cycles'],0)

    def test_flat_bundle_logical_run(self):
        p=self.root/'2026-01-01';p.mkdir();(p/'db.bak').write_bytes(b'abc')
        (p/'complete.json').write_text(json.dumps(dict(owner='dse-standard-adapter-v1',asset='asset',date=p.name,run='DSE20260101',files={'db.bak':{'size':3}})))
        self.assertEqual(plan(self.root,'asset',1)['complete_cycles'],1)

    def test_nexus_archives(self):
        p=self.create('2026-01-01');(p/'complete.json').unlink()
        r=dict(Owner='nexus-direct-v1',Asset='asset',Date='2026-01-01',Run=p.name,Format='pax-tar-v2',Verification='size_and_writer_sha256',Archives=[dict(Name='data',Bytes=3)])
        (p/'backup-result.json').write_text(json.dumps(r))
        self.assertEqual(inventory(p,'asset','2026-01-01')['files'],{'data':3})

    def test_svn_zero_lock_files_and_nested_directories(self):
        p=self.create('2026-01-01');(p/'data').unlink();(p/'complete.json').unlink()
        (p/'repo'/'db').mkdir(parents=True);(p/'repo'/'db'/'write-lock').write_bytes(b'')
        r=dict(Owner='svn-hotcopy-v2',Asset='asset',Date='2026-01-01',Run=p.name,Status='hotcopy_verified',SmallTest=False,Repositories=[{'Repository':'repo'}],Directories=['repo','repo\\db'],Files=[dict(Name='repo\\db\\write-lock',Bytes=0)])
        (p/'hotcopy-result.json').write_text(json.dumps(r));self.create('2026-02-01')
        apply_cycle(plan(self.root,'asset',1)['candidates'][0],'asset',self.target,lambda t:None)
        self.assertFalse(p.exists())

    def test_traversal(self):
        p=self.create('2026-01-01');r=json.loads((p/'complete.json').read_text());r['files']={'../data':{'size':3}}
        (p/'complete.json').write_text(json.dumps(r))
        self.assertEqual(plan(self.root,'asset',1)['complete_cycles'],0)

    def test_two_runs_one_date_one_cycle(self):
        p=self.create('2026-01-01');q=p.parent/'second';q.mkdir();(q/'data').write_bytes(b'abc')
        r=json.loads((p/'complete.json').read_text());r['run']='second';(q/'complete.json').write_text(json.dumps(r))
        self.assertEqual(plan(self.root,'asset',1)['complete_cycles'],1)

    @unittest.skipIf(__import__('os').name=='nt','Windows symlink requires privilege')
    def test_link_protected(self):
        p=self.create('2026-01-01');(p/'link').symlink_to(p/'data')
        self.assertEqual(plan(self.root,'asset',1)['complete_cycles'],0)


if __name__=='__main__':unittest.main()
