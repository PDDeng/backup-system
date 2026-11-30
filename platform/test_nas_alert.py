import datetime as dt
import unittest
import tempfile
import json
from pathlib import Path
from unittest.mock import patch
import nas_alert as m


class AlertTests(unittest.TestCase):
    def test_healthy_start_silent(self):
        s,e=m.transition({},True,'ok',0);self.assertIsNone(e)

    def test_three_failures(self):
        s={}
        for i in range(2):s,e=m.transition(s,False,'down',i);self.assertIsNone(e)
        s,e=m.transition(s,False,'down',3);self.assertEqual(e,'failure')

    def test_single_failure_recovers_silently(self):
        s,_=m.transition({},False,'down',0);s,e=m.transition(s,True,'ok',1)
        self.assertIsNone(e);self.assertEqual(s['failures'],0)

    def test_failure_deduplicated(self):
        s={'notified':True,'failures':3};s,e=m.transition(s,False,'down',100)
        self.assertIsNone(e)

    def test_recovery_requires_two(self):
        s,e=m.transition({'notified':True},True,'ok',1);self.assertIsNone(e)
        s,e=m.transition(s,True,'ok',2);self.assertEqual(e,'recovery')

    def test_successful_recovery_rearms(self):
        s={'notified':True};m.ack(s,'recovery',True,0)
        for i in range(3):s,e=m.transition(s,False,'new down',i)
        self.assertEqual(e,'failure')

    def test_send_failure_retry_backoff(self):
        s={'failures':3};m.ack(s,'failure',False,100)
        s,e=m.transition(s,False,'down',399);self.assertIsNone(e)
        s,e=m.transition(s,False,'down',400);self.assertEqual(e,'failure')

    def test_failed_alert_not_followed_by_false_recovery(self):
        s={'failures':3};m.ack(s,'failure',False,100)
        s,e=m.transition(s,True,'ok',110);self.assertIsNone(e)

    def snapshot(self):
        return {'sampled':dt.datetime.now(dt.timezone.utc).isoformat(),'assets':[{'id':'nexus51','name':'Nexus51','execution':{'status':'partial','run':'r1','targets':{'nas240':False,'nas243':True}},'copies':[]}]}

    def test_copy_partial_detected(self):
        r=m.copy_checks(self.snapshot(),m.time.time())
        self.assertFalse(r['copy:nexus51:nas240'][0]);self.assertTrue(r['copy:nexus51:nas243'][0])

    def test_published_repair_overrides_old_failure(self):
        s=self.snapshot();s['assets'][0]['copies']=[{'target':'nas240','run':'r1','status':'receipt_found'}]
        self.assertTrue(m.copy_checks(s,m.time.time())['copy:nexus51:nas240'][0])

    def test_different_run_does_not_override(self):
        s=self.snapshot();s['assets'][0]['copies']=[{'target':'nas240','run':'old','status':'receipt_found'}]
        self.assertFalse(m.copy_checks(s,m.time.time())['copy:nexus51:nas240'][0])

    def test_running_source_not_alerted_as_failed_copy(self):
        s=self.snapshot();s['assets'][0]['execution']['observer']={'task_state':'4'}
        self.assertNotIn('copy:nexus51:nas240',m.copy_checks(s,m.time.time()))

    def test_stale_snapshot_not_used_to_claim_failure(self):
        s=self.snapshot();s['sampled']='2020-01-01T00:00:00+00:00'
        self.assertEqual(list(m.copy_checks(s,m.time.time())),['collector:snapshot'])

    def test_unknown_target_not_assumed_failed(self):
        s=self.snapshot();s['assets'][0]['execution']['targets']['nas240']=None
        self.assertNotIn('copy:nexus51:nas240',m.copy_checks(s,m.time.time()))

    def test_disabled_webhook_no_network(self):
        with patch.object(m,'load',return_value={'Enabled':False}),patch('urllib.request.urlopen') as u:
            self.assertFalse(m.send('x','test'));u.assert_not_called()

    def test_invalid_endpoint_no_network(self):
        with patch.object(m,'load',return_value={'Enabled':True,'WebhookUrl':'http://invalid'}),patch('urllib.request.urlopen') as u:
            self.assertFalse(m.send('x','test'));u.assert_not_called()

    def test_webhook_rejection_not_success(self):
        class R:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,n):return b'{"errcode":40001}'
        with patch.object(m,'load',return_value={'Enabled':True,'WebhookUrl':'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test'}),patch('urllib.request.urlopen',return_value=R()):
            self.assertFalse(m.send('x','test'))

    def test_timeout_returns_without_waiting(self):
        with patch.object(m.subprocess,'Popen') as p:
            p.return_value.communicate.side_effect=m.subprocess.TimeoutExpired('probe',10)
            r=m.bounded_probe('x',{'id':'nas240'})
            self.assertEqual(r['reason'],'cifs_io_probe_timeout');p.return_value.kill.assert_called_once();p.return_value.wait.assert_not_called()

    def test_run_budget_and_persisted_deduplication(self):
        with tempfile.TemporaryDirectory() as root:
            state=Path(root)/'state.json'; snapshot=Path(root)/'snapshot.json'
            snapshot.write_text(json.dumps({'sampled':dt.datetime.now(dt.timezone.utc).isoformat(),'assets':[]}))
            state.write_text(json.dumps({'incidents':{'nas:'+str(i):{'failures':2} for i in range(3)}}))
            c={'state_dir':root,'snapshot':str(snapshot),'webhook_config':'unused','details_url':'http://example.invalid','targets':[{'id':str(i),'host':'host','mount':'/mnt/test'} for i in range(3)]}
            with patch.object(m,'bounded_probe',return_value={'ok':False,'reason':'unmounted'}),patch.object(m,'send',return_value=True) as send,patch('builtins.print'):
                r=m.run(c,'unused');self.assertEqual(send.call_count,2)
                self.assertTrue(r['events'][-1]['deferred'])
                m.run(c,'unused');self.assertEqual(send.call_count,3)
                m.run(c,'unused');self.assertEqual(send.call_count,3)


if __name__=='__main__':unittest.main()
