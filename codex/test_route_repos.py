"""Local-only synthetic sender, route and watcher checks. No real mailbox calls."""
import json, unittest, tempfile
from pathlib import Path
from datetime import timedelta
from unittest.mock import patch
import doorbell as d
from test_wake import Mailbox
import test_doorbell as f
from copy import deepcopy

LOG='example-owner/beta-logistics'
PRIMARY='example-owner/beta-app'
PROPOSAL='proposal-branch'
BR='main'
TID='11111111-1111-4111-8111-111111111111'
HID='22222222-2222-4222-8222-222222222222'
NOW=d.timestamp('2026-12-17T03:00:00Z')
class Check(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        config={'routes':{
            'beta':{'sender':'beta','thread':TID,'not_before':'2026-12-17T02:00:00Z','repo':PRIMARY,
                    'folder':str(self.root),'additional_repos':{LOG:['main']}},
            'hub':{'sender':'hub','thread':HID,'not_before':'2026-12-17T02:00:00Z','repo':'example-owner/hub',
                   'folder':str(self.root)}}}
        self.config=self.root/'desktop-route.json'
        self.config.write_text(json.dumps(config))
        self.routes=d.DesktopRoute.load(self.root)
        self.r=next(x for x in self.routes if x.project=='beta')
        self.assertEqual(self.r.thread,TID)
        self.m=Mailbox()
        self.sent=[]
        self.state='idle'
    def mail(self,n,repo=LOG,branch='',sender='beta',project='beta',kind='task',needs='agent',reply='',out=False,closed=False,tid=TID,body='SYNTHETIC ONLY'):
        a,b=('codex',sender) if out else (sender,'codex')
        mid=f'XMSG-20261217-{a.upper()}-{n}'
        fields=f'id={mid} from={a} to={b} kind={kind} needs={needs} project={project}'
        if repo: fields+=' repo='+repo
        if branch: fields+=' branch='+branch
        if reply: fields+=' reply_to='+reply
        if out: fields+=' reply-to=session_'+tid
        row=dict(f.issue(n),state='closed' if closed else 'open',title=mid+' fixture',created_at=d.iso(NOW),
                 labels=[{'name':'xmsg:to-'+b}],body='<!-- xmsg v=2 '+fields+' -->\n'+body)
        self.m.issues[n]=row
        return row
    def route(self,row):
        return self.r.select(self.m,row,d.parse(row))
    def poll(self):
        def queue(thread,n):
            self.sent.append((thread,n))
            return 'queued',str(d.UUID(int=n))
        w=d.Watcher(self.root,self.m,lambda *_:self.fail('worker'),clock=lambda:NOW,wait=lambda _:None,
              alert=lambda *_:None,protocol_sha=f.DIGEST,projects={'hub','beta','codex'},
              desktop_routes=self.routes,desktop_queue=queue,desktop_activity=lambda *_:self.state)
        self.assertEqual('ok',w.run())
    def test_one(self):
        self.mail(301,branch=BR)
        self.poll(); self.poll()
        self.assertEqual([(TID,301)],self.sent)
    def test_proposal_not_enabled_in_main_release(self):
        self.assertEqual(self.r.branches_for(LOG),('main',))
        self.assertEqual(self.r.branches_for(PRIMARY),('main',))
        self.mail(300,branch='main',closed=True)
        task=self.mail(301,branch=PROPOSAL,reply='XMSG-20261217-BETA-300')
        self.assertEqual(self.route(task)[1],'desktop_branch_mismatch')
        result=self.mail(302,branch=PROPOSAL,kind='result',reply='XMSG-20261217-CODEX-305')
        self.mail(305,branch=PROPOSAL,out=True,kind='question',closed=True)
        self.assertEqual(self.route(result)[1],'desktop_branch_mismatch')
    def test_exact_scopes(self):
        for repo,branch in [(PRIMARY,''),(PRIMARY,'main'),(LOG,''),(LOG,'main'),(LOG.upper(),BR)]:
            with self.subTest(repo=repo,branch=branch):
                self.setUp()
                self.mail(301,repo,branch)
                self.poll();self.poll()
                self.assertEqual([(TID,301)],self.sent)
    def test_results(self):
        for repo,branch in [(PRIMARY,''),(PRIMARY,'main'),(LOG,''),(LOG,'main'),(LOG,BR)]:
            with self.subTest(repo=repo,branch=branch):
                self.setUp()
                self.mail(300,repo,branch,out=True,kind='question',closed=True)
                self.mail(301,repo,branch,kind='result',reply='XMSG-20261217-CODEX-300')
                self.poll();self.poll()
                self.assertEqual([(TID,301)],self.sent)
    def test_mismatch(self):
        for repo,branch,cause in [('',BR,'scope_missing'),('none','','desktop_repo_mismatch'),(LOG+'-other','','desktop_repo_mismatch'),(LOG,PROPOSAL,'desktop_branch_mismatch'),(LOG,'Main','desktop_branch_mismatch'),(LOG,BR+'x','desktop_branch_mismatch'),(PRIMARY,PROPOSAL,'desktop_branch_mismatch')]:
            self.assertEqual(self.route(self.mail(302,repo,branch)),(self.r,cause))
        self.assertEqual(self.route(self.mail(302,project='hub'))[1],'desktop_project_mismatch')
    def test_followup(self):
        parent=self.mail(300,branch='main',closed=True)
        task=self.mail(301,branch=BR,reply='XMSG-20261217-BETA-300')
        self.assertEqual(self.route(task),(self.r,None))
        self.poll();self.poll()
        self.assertEqual([(TID,301)],self.sent)
        task['body']=task['body'].replace('kind=task','kind=result')
        self.assertEqual(self.route(task)[1],'desktop_unbound_reply')
        task['body']=task['body'].replace('kind=result','kind=task')
        parent['labels'].append({'name':d.HUMAN_LABEL})
        self.assertEqual(self.route(task)[1],'desktop_unbound_reply')
        parent['labels'].pop()
        parent['body']=parent['body'].replace(LOG,PRIMARY)
        self.assertEqual(self.route(task)[1],'desktop_unbound_reply')
    def test_result_linkage(self):
        r=self.mail(301,branch=BR,kind='result',reply='XMSG-20261217-CODEX-300')
        self.assertEqual(self.route(r)[1],'desktop_unbound_reply')
        self.mail(300,PRIMARY,'main',out=True,kind='question',closed=True)
        self.assertEqual(self.route(r)[1],'desktop_reply_scope_mismatch')
        self.mail(300,LOG,PROPOSAL,out=True,kind='question',closed=True)
        self.assertEqual(self.route(r)[1],'desktop_reply_scope_mismatch')
        self.mail(300,LOG,BR,out=True,tid=HID,kind='question',closed=True)
        self.assertEqual(self.route(r)[1],'desktop_unbound_reply')
        original=self.mail(300,LOG,BR,out=True,kind='question',closed=True)
        self.m.issues[302]=dict(original,number=302)
        self.assertEqual(self.route(r)[1],'desktop_unbound_reply')
    def test_sensitive_hold(self):
        self.mail(300,branch='main',closed=True)
        for t in ['API_KEY=synthetic-value','x'*12001]:
            task=self.mail(301,branch=BR,reply='XMSG-20261217-BETA-300',body=t)
            self.assertEqual(self.route(task)[1],'input_requires_review')
        task=self.mail(301,branch=BR,reply='XMSG-20261217-BETA-300',body='review config.toml')
        self.assertIsNone(self.route(task)[1])
        self.assertIsNone(self.route(self.mail(302,needs='human')))
        r=self.mail(302)
        r['labels'].append({'name':d.HUMAN_LABEL})
        self.assertIsNone(self.route(r))
    def test_old_and_claimed(self):
        row=self.mail(301)
        row['created_at']=d.iso(self.r.not_before-timedelta(seconds=1))
        self.assertIsNone(self.route(row))
        self.mail(301)
        self.m.comments[301]=[dict(f.done(301),body='<!-- xmsg-done id=XMSG-20261217-BETA-301 by=CODEX result=inline -->')]
        self.poll()
        self.assertEqual([],self.sent)
    def test_busy_and_other_project(self):
        self.mail(301,branch=BR)
        self.mail(302,repo='example-owner/hub',project='hub',sender='hub')
        self.state='busy';self.poll()
        self.assertFalse(self.sent)
        self.state='idle';self.poll();self.poll()
        self.assertEqual([(TID,301),(HID,302)],self.sent)
    def test_bad_configuration(self):
        cfg=json.loads(self.config.read_bytes())
        for bad in [{LOG:[]},{LOG:['*']},{LOG:'main'},{PRIMARY:['main']},{LOG:['main','main']},{LOG:['main'],LOG.upper():['main']},{'owner/*':['main']}]:
            c=deepcopy(cfg)
            c['routes']['beta']['additional_repos']=bad
            (self.root/'desktop-route.json').write_text(json.dumps(c))
            with self.assertRaises(d.DoorbellError): d.DesktopRoute.load(self.root)
    def test_fixed_notice(self):
        with patch.object(d,'codex_binary',return_value='codex.exe'),patch.object(d.subprocess,'run') as run:
            run.return_value.returncode=1
            run.return_value.stdout=""
            d.queue_desktop_notice(TID,301)
            args=run.call_args.args[0]
            self.assertEqual(args[1:5],['queue','--thread',TID,'--message'])
            self.assertIn('Mailbox issue #301.',args[5])
            self.assertNotIn('SYNTHETIC',str(args))



