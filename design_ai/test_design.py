import unittest
import json
from unittest.mock import Mock
from .example import example
from .schema import Design
from .generate import generate
from .validation import validate
from .preview import view


class Tests(unittest.TestCase):
    def setUp(self):
        self.payload, self.design = example()
        self.data = self.design.model_dump()

    def reject(self):
        with self.assertRaises(ValueError):
            validate(self.data, self.payload)

    def test_round_trip(self):
        self.assertEqual(Design.model_validate_json(self.design.model_dump_json()),self.design)
        self.assertEqual(len(self.design.entities),7)

    def test_extra_field(self):
        self.data["sql"]="unexpected"
        self.reject()

    def test_duplicate(self):
        self.data["entities"].append(self.data["entities"][0])
        self.reject()

    def test_nullable_pk(self):
        self.data["entities"][0]["attributes"][0]["nullable"]=True
        self.reject()

    def test_junction(self):
        self.data["foreign_keys"].pop(0)
        self.reject()

    def test_fk_count(self):
        self.data["foreign_keys"][0]["child_columns"]=[]
        self.reject()

    def test_fk_type(self):
        self.data["entities"][1]["attributes"][0]["data_type"]="DATE"
        self.reject()

    def test_unknown_rule(self):
        self.data["constraints"][0]["rules"][0]["rule_code"]="BR-999"
        self.reject()

    def test_bad_index(self):
        self.data["indexes"][0]["columns"][0]["column"]="typo"
        self.reject()

    def test_step(self):
        self.data["operations"][0]["steps"][0]["entity"]="missing"
        self.reject()

    def test_privilege(self):
        self.data["roles"][0]["permissions"][0]["privilege"]="ALL"
        self.reject()

    def test_report(self):
        self.data["reports"][0]["attributes"][0]["column"]="missing"
        self.reject()

    def test_read_only_fixture(self):
        self.assertEqual({p.privilege for p in self.design.roles[1].permissions},{"SELECT"})

    def test_escape(self):
        self.design.summary="<script>alert(1)</script>"
        self.assertNotIn("<script>",view(self.design,"Offline"))

    def test_mock(self):
        client=Mock()
        client.responses.parse.return_value=Mock(status="completed",output_parsed=self.design)
        self.assertEqual(generate(self.payload,client),self.design)
        self.assertFalse(client.responses.parse.call_args.kwargs["store"])

    def test_truncated(self):
        client=Mock()
        client.responses.parse.return_value=Mock(status="incomplete",output_parsed=None)
        with self.assertRaises(ValueError):
            generate(self.payload,client)

    def test_strict_schema(self):
        schema=Design.model_json_schema()
        for model in [schema,*schema["$defs"].values()]:
            self.assertFalse(model["additionalProperties"])
            self.assertEqual(set(model["required"]),set(model["properties"]))

    def test_sdk_offline(self):
        from openai import OpenAI, DefaultHttpxClient
        if DefaultHttpxClient.__mro__[1].__module__.startswith("httpx2"):
            import httpx2 as http
        else:
            import httpx as http

        def reply(req):
            self.assertTrue(json.loads(req.content)["text"]["format"]["strict"])
            content = dict(type="output_text",text=self.design.model_dump_json(),annotations=[])
            message = dict(type="message",id="msg_1",role="assistant",status="completed",content=[content])
            return http.Response(200,json=dict(id="resp_test",object="response",created_at=1234567890,
                status="completed",model="offline",output=[message]))
        transport = http.MockTransport(reply)
        with OpenAI(api_key="offline",http_client=DefaultHttpxClient(
                transport=transport,trust_env=False)) as client:
            self.assertEqual(generate(self.payload,client),self.design)

class RelationshipTests(unittest.TestCase):
    def setUp(self):
        self.payload,self.design=example()
        self.fk=self.design.foreign_keys[4]
        self.fk.name="fk_borrowings_copies"
        self.fk.relationship="Copies of title"
        self.client=Mock()
        self.client.responses.parse.return_value=Mock(status="completed",output_parsed=self.design)

    def test_repair_wrong_endpoints(self):
        with self.assertRaisesRegex(ValueError,"Wrong endpoints for fk_borrowings_copies"):
            validate(self.design.model_dump(),self.payload)
        fixed=generate(self.payload,self.client)
        self.assertEqual(fixed.foreign_keys[4].relationship,"Copy borrowings")
        self.assertEqual(self.fk.relationship,"Copies of title")
        self.client.responses.parse.assert_called_once()

    def test_no_guess(self):
        r=next(r for r in self.design.relationships if r.name=="Copy borrowings")
        self.design.relationships.append(r.model_copy(update={"name":"Alternative"}))
        with self.assertRaisesRegex(ValueError,"Wrong endpoints"):
            generate(self.payload,self.client)

    def test_bad_column_still_blocked(self):
        self.fk.child_columns=["invalid_column"]
        with self.assertRaisesRegex(ValueError,"Unknown column"):
            generate(self.payload,self.client)

class Integrity(unittest.TestCase):
    def test_readonly(self):
        p,d=example()
        d.roles[1].permissions[0].privilege='INSERT'
        with self.assertRaisesRegex(ValueError,'Read-only'):validate(d.model_dump(),p)

    def test_mandatory(self):
        p,d=example()
        next(a for e in d.entities if e.name=='borrowings' for a in e.attributes if a.name=='copy_id').nullable=True
        with self.assertRaisesRegex(ValueError,'Mandatory'):validate(d.model_dump(),p)

    def test_pair(self):
        p,d=example()
        e=next(e for e in d.entities if e.name=='book_authors')
        e.keys[0].columns=['author_id']
        with self.assertRaisesRegex(ValueError,'Junction'): validate(d.model_dump(),p)

    def test_expression(self):
        from .sql import expression
        self.assertIsNone(expression('foo; DELETE FROM demo',{'foo'}))
        self.assertIsNone(expression('foo IS NOT NULL -- comment',{'foo'}))
        self.assertEqual(expression('foo IS NULL',{'foo'}),'"foo" IS NULL')

    def test_audit(self):
        from .generate import reconcile_links
        p,d=example()
        d.foreign_keys[4].relationship='bad'
        audit=[]
        reconcile_links(d,audit)
        self.assertEqual(len(audit),1)
        self.assertIn('bad',audit[0])

class BridgeTests(unittest.TestCase):
    def test_duplicate_authorship(self):
        from .generate import reconcile_links
        from .diagram import diagram
        p,d=example()
        d.relationships[0].name='books_have_authors'
        for f in d.foreign_keys[:2]:
            f.relationship=f.parent+'_links'
            d.relationships.append(d.relationships[1].model_copy(update=dict(
                name=f.relationship,source=f.parent,target=f.child)))
        with self.assertRaisesRegex(ValueError,'Relationship lacks foreign keys: books_have_authors'):
            validate(d.model_dump(),p)
        audit=[]
        clean=reconcile_links(d,audit)
        validate(clean.model_dump(),p)
        self.assertEqual(len(audit),4)
        self.assertEqual(len(d.relationships),8)
        self.assertEqual(len(clean.relationships),6)
        self.assertEqual(len(diagram(clean,{'business_rules':[]},True)['edges']),7)

    def test_missing_bridge_not_invented(self):
        from .generate import reconcile_links
        p,d=example()
        d.foreign_keys.pop(0)
        with self.assertRaisesRegex(ValueError,'Incomplete junction'):
            validate(reconcile_links(d).model_dump(),p)

    def test_conflicting_bridge_blocked(self):
        from .generate import reconcile_links
        p,d=example()
        d.relationships.append(d.relationships[0].model_copy(update={'name':'Other credits'}))
        with self.assertRaisesRegex(ValueError,'lacks foreign keys'):
            validate(reconcile_links(d).model_dump(),p)

class PhysicalLegTests(unittest.TestCase):
    def setUp(self):
        self.p,self.d=example()
        self.d.relationships.pop(0)
        for f in self.d.foreign_keys[:2]:
            f.relationship=f.parent+'_book_authors'
            self.d.relationships.append(self.d.relationships[0].model_copy(update=dict(
                name=f.relationship,source=f.parent,target=f.child,source_max='N',target_max='N',
                source_min=1,target_min=0)))

    def test_actual_warning_and_diagrams(self):
        from .generate import reconcile_links
        from .diagram import diagram
        with self.assertRaisesRegex(ValueError,'Expected junction for books_book_authors'):
            validate(self.d.model_dump(),self.p)
        audit=[]
        fixed=reconcile_links(self.d,audit)
        validate(fixed.model_dump(),self.p)
        self.assertEqual(len(audit),2)
        self.assertEqual(self.d.relationships[-1].source_max,'N')
        self.assertEqual(len(diagram(fixed,{'business_rules':[]},True)['edges']),7)
        self.assertEqual(len(diagram(fixed,{'business_rules':[]},False)['edges']),6)

    def test_reverse(self):
        from .generate import reconcile_links
        r=self.d.relationships[-1]
        r.source,r.target=r.target,r.source
        r.source_min,r.target_min=0,1
        fixed=reconcile_links(self.d)
        validate(fixed.model_dump(),self.p)
        self.assertEqual(fixed.relationships[-1].target_min,0)

    def test_bad_junction_key(self):
        from .generate import reconcile_links
        next(e for e in self.d.entities if e.name=='book_authors').keys[0].columns=['author_id']
        with self.assertRaisesRegex(ValueError,'Expected junction'):
            validate(reconcile_links(self.d).model_dump(),self.p)

    def test_physical_and_logical(self):
        from .generate import reconcile_links
        self.d.relationships.append(example()[1].relationships[0])
        fixed=reconcile_links(self.d)
        validate(fixed.model_dump(),self.p)
        self.assertEqual([f.relationship for f in fixed.foreign_keys[:2]],['Authorship','Authorship'])


class PairMetadataTests(unittest.TestCase):
    def setUp(self):
        self.payload, self.design = example()
        self.pair = self.design.constraints[0].model_copy(deep=True)
        self.pair.name = "uq_book_authors_pair"
        self.pair.entity = "book_authors"
        self.pair.condition = None
        self.pair.method = "TABLE_CONSTRAINT"
        self.pair.attributes = []
        self.design.constraints.append(self.pair)

    def test_reproduces_then_repairs(self):
        from .generate import reconcile_links
        with self.assertRaisesRegex(ValueError, "Missing attributes for uq_book_authors_pair"):
            validate(self.design.model_dump(), self.payload)
        audit = []
        fixed = reconcile_links(self.design, audit)
        validate(fixed.model_dump(), self.payload)
        self.assertEqual([a.column for a in fixed.constraints[-1].attributes], ["book_id", "author_id"])
        self.assertTrue(any("uq_book_authors_pair" in line for line in audit))
        self.assertFalse(self.pair.attributes)

    def test_unrelated_unique_stays_invalid(self):
        from .generate import reconcile_links
        self.pair.name = "uq_book_authors_author"
        with self.assertRaisesRegex(ValueError, "Missing attributes"):
            validate(reconcile_links(self.design).model_dump(), self.payload)

    def test_partial_stays_invalid(self):
        from .generate import reconcile_links
        self.pair.method = "PARTIAL_UNIQUE_INDEX"
        self.pair.condition = "book_id > 0"
        self.assertFalse(reconcile_links(self.design).constraints[-1].attributes)

    def test_no_invention_without_both_references(self):
        from .generate import reconcile_links
        self.design.foreign_keys = [f for f in self.design.foreign_keys if f.child != "book_authors"]
        self.assertFalse(reconcile_links(self.design).constraints[-1].attributes)
