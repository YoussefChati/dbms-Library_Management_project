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
        with patch("design_ai.web.generate",return_value=self.design):
            self.assertEqual(self.post(self.url).status_code,409)
        self.empty()

    def test_form_and_demo(self):
        self.assertEqual(self.web.post(self.url).status_code,400)
        self.assertIn(b"Offline example",self.web.get("/example").data)
        self.empty()
