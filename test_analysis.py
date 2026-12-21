import unittest,tempfile,json,io,zipfile
from unittest.mock import patch
from pathlib import Path
import database, system_analysis as sa
from design_ai.example import example

class Analysis(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path=patch.object(database,"DATABASE_PATH",Path(tmp.name)/"sample.db")
        path.start()
        self.addCleanup(path.stop)
        import app
        database.init_db()
        self.web=app.app.test_client()
        self.web.get('/')
        with self.web.session_transaction() as s: self.csrf=s['csrf']
        self.project=dict(domain='Library Management (books, authors)',primary_entity='Members',constraint_rule='Prevent double borrowing.',advanced_feature='Loan index',access_control='Admin full access',reporting='Fulfillment time',common_tasks='Record loans')
        database.save_project(self.project)
        self.a=sa.draft(self.project)
        self.r=dict(rule_code='BR-03',rule_type='operational',statement='Prevent double borrowing.',
                    source='explicit requirement',source_detail='constraint_rule',affected_components='Borrowings',
                    rationale='Protect loans.',design_effect='Track active loans.',implementation='Unique index')
    def post(self,url,**kw):
        return self.web.post('/projects/1/'+url,data={'_csrf':self.csrf,**kw})
    def save(self,n):
        return self.post('analysis',body=json.dumps(self.a,sort_keys=True),revision=n)
    def test_analysis_to_snapshot(self):
        self.a['cases'][0]['Normal Flow']='Check the reference CARDTEAM'
        self.assertEqual(self.save(0).status_code,303)
        with patch('app.request_rules',return_value=dict(rules=[self.r],questions=[])) as send:
            self.assertEqual(self.post('generate').status_code,303)
            self.assertIn('CARDTEAM',send.call_args.args[0])
            self.a['description']='Revised statement 184'
            self.assertEqual(self.save(1).status_code,303)
            with patch('design_ai.web.generate') as gen:
                self.assertEqual(self.post('designs').status_code,409)
                gen.assert_not_called()
            self.assertEqual(self.post('refine').status_code,303)
            self.assertIn('Revised statement 184',send.call_args.args[0])
        with patch('design_ai.web.generate',return_value=example()[1]):
            res=self.post('designs')
            self.assertEqual(res.status_code,303)
        self.a['description']='Newer change 305'
        self.save(2)
        for view in ('analysis','report'):
            data=self.web.get(res.location+'?view='+view).data
            self.assertIn(b'Revised statement 184',data)
            self.assertNotIn(b'Newer change 305',data)
        with zipfile.ZipFile(io.BytesIO(self.web.get(res.location+'?view=bundle').data)) as z:
            self.assertIn(b'CARDTEAM',z.read('analysis.json'))
            self.assertIn(b'CARDTEAM',z.read('analysis/UC-01.puml'))
    def test_stale(self):
        self.save(0)
        self.assertEqual(self.save(0).status_code,409)
    def test_coverage(self):
        self.a['cases']=self.a['cases'][:1]
        self.assertEqual(self.save(0).status_code,400)
    def test_generic(self):
        a=sa.draft({**self.project,'domain':'Cinema tickets','primary_entity':'Films'})
        sa.validate(a)
        self.assertEqual(len(a['cases'][0]),20)
        self.assertNotIn('Volunteer',[r['Actor'] for r in a['actors']])
    def test_local(self):
        with patch('app.request_rules') as send:
            res=self.web.get('/projects/1/analysis')
            self.assertIn(b'Key features and functionalities',res.data)
            self.assertEqual(self.save(0).status_code,303)
            send.assert_not_called()
