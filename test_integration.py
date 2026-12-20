import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import database
from design_ai.example import example


class Integration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        redirect = patch.object(database, "DATABASE_PATH",Path(temp.name)/"tests.db")
        redirect.start()
        self.addCleanup(redirect.stop)
        import app
        scope=patch.dict(app.app.config, FOCUS=None)
        scope.start()
        self.addCleanup(scope.stop)
        database.init_db()
        self.web=app.app.test_client()
        self.assertEqual(self.web.get("/").status_code,200)
        with self.web.session_transaction() as session:
            self.token=session["csrf"]
        project={k:k for k in app.PROJECT_FIELDS}
        self.assertEqual(self.post("/review",project).status_code,200)
        self.assertEqual(self.post("/projects",project).status_code,303)
        self.path="/projects/1"
        self.url=self.path+"/designs"
        self.rule=dict(rule_code="BR-03",rule_type="operational",statement="Prevent double borrowing.",
            source="explicit requirement",source_detail="constraint_rule",affected_components="Borrowings",
            rationale="Protect loans.",design_effect="Track active loans.",implementation="Unique index")
        q=dict(question="Which loans?",why_it_matters="Define active",options=["Active","All"])
        with patch("app.request_rules",return_value=dict(rules=[self.rule],questions=[q])):
            self.assertEqual(self.post(self.path+"/generate").status_code,303)
        self.assertEqual(self.post(self.path+"/questions/1/answer",{"choice":"1"}).status_code,303)
        with patch("design_ai.web.generate") as gen:
            self.assertEqual(self.post(self.url).status_code,409)
            gen.assert_not_called()
        with patch("app.request_rules",return_value=dict(rules=[self.rule],questions=[])):
            self.assertEqual(self.post(self.path+"/refine").status_code,303)
        self.design=example()[1]

    def post(self,path,data=None):
        return self.web.post(path,data={"_csrf":self.token,**(data or {})})

    def test_end_to_end(self):
        self.assertIn(b"Generate database design", self.web.get(self.path).data)
        with patch("design_ai.web.generate",return_value=self.design):
            for i in (1,2):
                res=self.post(self.url)
                self.assertEqual(res.status_code,303,res.data)
                self.assertIn(b"uq_active_copy", self.web.get(res.location).data)
                self.assertEqual(self.web.get(res.location+"/json").json,self.design.model_dump())
        with closing(database.get_connection()) as db:
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(),[])
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            for table, in db.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                self.assertGreater(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0],0,table)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entities").fetchone()[0],14)
        self.assertIn(b"Open version 2",self.web.get(self.path).data)
        self.assertEqual(self.web.get("/projects/2/designs/1").status_code,404)
        database.save_clarification_answer(1,1,"Different")
        self.assertIn(b"requirements have changed",self.web.get(self.url+"/1").data)

    def test_stale(self):
        def change(payload):
            database.save_clarification_answer(1,1,"Different")
            return self.design
        with patch("design_ai.web.generate",side_effect=change):
            self.assertEqual(self.post(self.url).status_code,409)
        self.empty()

    def empty(self):
        with closing(database.get_connection()) as db:
            for table in ("database_designs","entities","design_rule_snapshots","design_exports"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],0)

    def test_late_failure(self):
        with closing(database.get_connection()) as db, db:
            db.execute("""CREATE TRIGGER fail BEFORE INSERT ON design_exports
                BEGIN SELECT RAISE(ABORT,'test rollback'); END""")
        with self.assertLogs("app",level="ERROR"), patch("design_ai.web.generate",return_value=self.design):
            self.assertEqual(self.post(self.url).status_code,409)
        self.empty()

    def test_form_and_demo(self):
        self.assertEqual(self.web.post(self.url).status_code,400)
        self.assertEqual(self.web.get("/example").status_code,404)
        self.assertNotIn(b"paid AI",self.web.get(self.path).data)
        self.empty()

    def test_focus(self):
        import app
        database.save_project({k:"Other workspace" for k in app.PROJECT_FIELDS})
        with patch.dict(app.app.config,FOCUS=1):
            page=self.web.get("/").data
            self.assertNotIn(b"Other workspace",page)
            self.assertIn(b"/projects/1",page)
            self.assertEqual(self.web.get("/projects/2").status_code,404)
            self.assertEqual(self.web.get("/projects/2/designs/1/json").status_code,404)
            self.assertEqual(self.post("/projects").status_code,404)
            self.assertEqual(self.web.get(self.path).status_code,200)
        self.assertIn(b"Other workspace",self.web.get("/").data)

    def test_ambiguous_error(self):
        with self.assertLogs("app",level="WARNING"), patch("design_ai.web.generate",side_effect=ValueError("Wrong endpoints for fk_borrowings_copies")):
            res=self.post(self.url)
            self.assertEqual(res.status_code,422)
            self.assertIn(b"Return to project",res.data)
            self.assertNotIn(b"fk_borrowings_copies",res.data)
        self.empty()

    def stored(self):
        with patch("design_ai.web.generate",return_value=self.design):
            return self.post(self.url).location

    def test_normal_forms(self):
        url=self.stored()
        with patch("design_ai.web.generate") as gen:
            for e in self.design.entities:
                for level in range(4):
                    r=self.web.get(f"{url}?view=normalize&table={e.name}&level={level}")
                    self.assertEqual(r.status_code,200)
                    self.assertIn(b"Keys and dependencies",r.data)
            gen.assert_not_called()
        self.assertEqual(self.web.get(url+"?view=normalize&table=no_such_table").status_code,404)
        self.assertEqual(self.web.get(url+"?view=normalize&level=4").status_code,404)

    def test_partial_and_transitive(self):
        from design_ai.normalization import lesson
        for table,remove in [('book_authors',2),('borrowings',3)]:
            before=lesson(self.design,table,remove-1)
            self.assertTrue(before['active'])
            self.assertFalse(before['checks'][remove-1])
            after=lesson(self.design,table,remove)
            self.assertEqual(after['checks'],[True]*3)
            self.assertEqual(after['active'],[])
            for link in before['active']:
                for row in before['rows']:
                    matches=[r for r in link['rows'] if tuple(row[c] for c in link['det'])==r[:-1]]
                    self.assertEqual(len(matches),1)
                    self.assertEqual(matches[0][-1],row[link['alias']])

    def test_diagrams(self):
        from xml.etree import ElementTree as ET
        url=self.stored()
        for mode,nodes,edges in [('logical',6,6),('physical',7,7)]:
            self.assertEqual(self.web.get(url+'?view=diagram&mode='+mode).status_code,200)
            data=self.web.get(url+'?view=drawio&mode='+mode)
            root=ET.fromstring(data.data)
            ids={n.get('id') for n in root.findall(".//mxCell[@vertex='1']")}
            links=root.findall(".//mxCell[@edge='1']")
            self.assertEqual(len(ids),nodes)
            self.assertEqual(len(links),edges)
            for edge in links:
                self.assertIn(edge.get('source'),ids)
                self.assertIn(edge.get('target'),ids)
        self.assertEqual(self.web.get('/projects/2/designs/1?view=drawio').status_code,404)

    def test_navigation(self):
        self.assertIn(b'aria-disabled="true"',self.web.get(self.path).data)
        url=self.stored()
        self.assertIn(b'?view=normalize',self.web.get(self.path).data)
        self.assertIn(b'?view=diagram',self.web.get(url).data)

    def test_sql_report_bundle(self):
        import io, zipfile
        path=self.stored()
        with patch("design_ai.web.generate") as gen:
            self.assertIn(b'PostgreSQL script',self.web.get(path+'?view=sql').data)
            self.assertIn(b'CREATE TABLE',self.web.get(path+'?view=script').data)
            self.assertIn(b'PROMPT 3',self.web.get(path+'?view=report').data)
            archive=zipfile.ZipFile(io.BytesIO(self.web.get(path+'?view=bundle').data))
            self.assertIsNone(archive.testzip())
            self.assertTrue({'physical.drawio','logical.drawio','postgres.sql','report.html','requirements.json','review.json'}<=set(archive.namelist()))
            gen.assert_not_called()

    def test_schema_versions(self):
        path=self.stored()
        with closing(database.get_connection()) as db,db:
            db.execute("UPDATE design_exports SET schema_version=1")
        self.assertIn(b'uq_active_copy',self.web.get(path).data)
        with closing(database.get_connection()) as db,db:
            db.execute("UPDATE design_exports SET schema_version=99")
        self.assertIn(b'Archived version',self.web.get(path).data)

    def test_archive_restore(self):
        self.post(self.path+'/manage',{'action':'archive'})
        self.assertNotIn(b'Open project',self.web.get('/').data)
        self.assertIn(b'Open project',self.web.get('/?archive=1').data)
        self.post(self.path+'/manage',{'action':'restore'})
        self.assertIn(b'Open project',self.web.get('/').data)

    def test_classification(self):
        from design_ai.review import classify
        r=classify(dict(self.rule,rule_code='br-03'),True)
        self.assertEqual((r['rule_type'],r['rule_code']),('O','BR-03'))
        for field in ('source','rule_type','rule_code'):
            with self.assertRaises(ValueError):classify({**self.rule,field:'unknown'},True)
        self.assertEqual(database.get_clarification_questions(1)[0]['related_br'],'BR-03')

    def test_spelling_variants(self):
        from design_ai.review import classify
        for value,expected in [(' e ','E'),('Constraint','C'),('R (Relationship)','R'),
                               ('Attribute (A)','A'),(['R'],'R'),('E — Entity','E')]:
            self.assertEqual(classify({**self.rule,'component':value},True)['component'],expected)

    def test_ambiguous_component_preserves_design(self):
        path=self.stored()
        before=database.get_business_rules(1)
        with patch('app.request_rules',return_value=dict(rules=[dict(self.rule,component='E, R')],questions=[])):
            res=self.post(self.path+'/refine')
        self.assertEqual(res.status_code,422)
        self.assertIn(b'BR-03',res.data)
        self.assertEqual(database.get_business_rules(1),before)
        self.assertEqual(self.web.get(path+'/json').json,self.design.model_dump())

    def test_refine_with_component_label(self):
        with patch('app.request_rules',return_value=dict(rules=[dict(self.rule,component='Constraint (C)')],questions=[])):
            self.assertEqual(self.post(self.path+'/refine').status_code,303)
        self.assertEqual(database.get_business_rules(1)[0]['component'],'C')

    def test_rules_request_contract(self):
        import app,json
        from openai import OpenAI,DefaultHttpxClient
        if DefaultHttpxClient.__mro__[1].__module__.startswith('httpx2'):
            import httpx2 as http
        else:
            import httpx as http
        def reply(req):
            fmt=json.loads(req.content)['text']['format']
            self.assertEqual(fmt['type'],'json_schema')
            self.assertTrue(fmt['strict'])
            item=fmt['schema']['properties']['rules']['items']
            self.assertIn('component',item['required'])
            self.assertEqual(set(item['properties']['component']['enum']),set('ERAC'))
            rule={k:self.rule[k] for k in item['required']}
            content=dict(type='output_text',text=json.dumps(dict(rules=[rule],questions=[])),annotations=[])
            message=dict(type='message',id='msg_1',role='assistant',status='completed',content=[content])
            return http.Response(200,json=dict(id='resp_test',object='response',created_at=1234567890,
                status='completed',model='offline',output=[message]))
        transport=http.MockTransport(reply)
        with OpenAI(api_key='offline',http_client=DefaultHttpxClient(transport=transport,trust_env=False)) as client:
            with patch.dict('os.environ',OPENAI_API_KEY='offline'),patch.object(app,'OpenAI',return_value=client):
                self.assertEqual(self.post(self.path+'/refine').status_code,303)

    def test_snapshot_navigation_and_comparison(self):
        first=self.stored()
        self.assertEqual(self.post(self.path+"/questions/1/answer",{"choice":"2"}).status_code,303)
        with patch("app.request_rules",return_value=dict(rules=[self.rule],questions=[])):
            self.assertEqual(self.post(self.path+"/refine").status_code,303)
        second=self.stored()
        self.assertNotEqual(first,second)
        for url in (first,second):
            for view in ("questions","brief","rules","compare"):
                page=self.web.get(url+"?view="+view)
                self.assertEqual(page.status_code,200)
                self.assertIn((url+"?view=questions").encode(),page.data)
                self.assertIn(b"Read-only",page.data)
                self.assertNotIn(b"Save answer",page.data)
        self.assertIn(b"<p>Active</p>",self.web.get(first+"?view=questions").data)
        self.assertIn(b"<p>All</p>",self.web.get(second+"?view=questions").data)
        self.assertIn(b"Changed",self.web.get(second+"?view=compare").data)
        self.assertEqual(self.web.get(first+"?view=compare&other=999").status_code,404)

    def test_brief_editor(self):
        import app
        values={k:"Updated "+k for k in app.PROJECT_FIELDS}
        self.assertIn(b"Edit as new project",self.web.get(self.path+"/edit").data)
        self.assertEqual(self.post(self.path+"/edit",values).status_code,409)
        self.assertEqual(database.get_project(1)["domain"],"domain")
        self.post("/projects",values)
        values["domain"]="New domain"
        self.assertEqual(self.post("/projects/2/edit",values).status_code,303)
        self.assertEqual(database.get_project(2)["domain"],"New domain")
        self.assertEqual(self.post("/projects/2/edit",{}).status_code,400)

    def single_book_fixture(self):
        from types import SimpleNamespace as NS
        def entity(name,cols):
            attrs=[NS(name=c,nullable=c=="returned_date",default_value=None,
                      data_type="DATE" if c=="returned_date" else "BIGINT") for c in cols]
            return NS(name=name,attributes=attrs,keys=[NS(name=name+"_pk",columns=[cols[0]],kind="PRIMARY")])
        fk=NS(child="borrowings",parent="books",parent_key="books_pk",child_columns=["book_id"],
              name="fk_books",on_delete="NO ACTION",on_update="NO ACTION")
        d=NS(entities=[entity("books",["book_id"]),entity("borrowings",["borrowing_id","book_id","member_id","returned_date"])],
             foreign_keys=[fk],constraints=[],indexes=[],roles=[])
        return d,dict(clarifications=[dict(answer="Only one copy exists per book, so a separate copies table is unnecessary."),
                                      dict(answer="Only active borrowings should be restricted.")])

    def test_single_book_sql(self):
        from design_ai.sql import compile_sql
        d,inputs=self.single_book_fixture()
        self.assertNotIn("forma_one_active_book",compile_sql(d)[0])
        self.assertIn("ON borrowings(book_id) WHERE returned_date IS NULL",compile_sql(d,inputs)[0])
        c=self.design.constraints[0]
        c.condition="returned_date IS NULL"
        c.attributes[0].column="book_id"
        d.constraints=[c]
        self.assertEqual(compile_sql(d,inputs)[0].count("CREATE UNIQUE INDEX"),1)
        c.condition=None
        c.method="TABLE_CONSTRAINT"
        self.assertIn("forma_one_active_book",compile_sql(d,inputs)[0])
