"""Offline teaching fixture. No project data, database or network required."""
from .validation import validate

def example():
    payload = {"target_dbms":"PostgreSQL","business_rules":[{"rule_code":"BR-03"}]}
    d = dict(summary="Offline library example · physical copies, authorship and fulfillment",
             entities=[], relationships=[], foreign_keys=[], constraints=[], indexes=[],
             operations=[], roles=[], reports=[])
    def entity(name, purpose, key, **fields):
        attrs = [dict(name=n,data_type=t.rstrip("?"),nullable=t.endswith("?"),
                      default_value=None,description=n.replace("_"," "),rationale=purpose)
                 for n,t in fields.items()]
        d["entities"].append(dict(name=name,description=purpose,rationale=purpose,
            attributes=attrs, keys=[dict(name="pk_"+name,kind="PRIMARY",columns=key,
                                         rationale="Identifies each record.")]))
    entity("members","Identify borrowers",["member_id"],member_id="INTEGER",email="TEXT")
    entity("books","Catalog titles",["book_id"],book_id="INTEGER",title="TEXT")
    entity("authors","Record authors",["author_id"],author_id="INTEGER",author_name="TEXT")
    entity("book_authors","Associate authors and books",["book_id","author_id"],book_id="INTEGER",author_id="INTEGER")
    entity("book_copies","Track individual copies",["copy_id"],copy_id="INTEGER",book_id="INTEGER")
    entity("borrowings","Preserve loan history",["borrowing_id"],borrowing_id="INTEGER",
           member_id="INTEGER",copy_id="INTEGER",borrowing_date="DATE",due_date="DATE",return_date="DATE?")
    entity("reservations","Track requests and pickups",["reservation_id"],reservation_id="INTEGER",
           member_id="INTEGER",copy_id="INTEGER",created_at="TIMESTAMP",picked_up_at="TIMESTAMP?",status="TEXT")
    def relation(source, target, name, junction=False):
        d["relationships"].append(dict(name=name,source=source,target=target,source_min=0 if junction else 1,
            source_max="N" if junction else "1",target_min=0,target_max="N",description=name,rationale=name))
        child = "book_authors" if junction else target
        for parent in ([source,target] if junction else [source]):
            column = {"books":"book_id","authors":"author_id","members":"member_id","book_copies":"copy_id"}[parent]
            d["foreign_keys"].append(dict(name="fk_"+child+"_"+parent,relationship=name,child=child,
                child_columns=[column],parent=parent,parent_key="pk_"+parent,on_delete="RESTRICT",
                on_update="CASCADE",rationale="Preserve "+name))
    relation("books","authors","Authorship",True)
    relation("books","book_copies","Copies of title")
    for child in ("borrowings","reservations"):
        relation("members",child,"Member "+child)
        relation("book_copies",child,"Copy "+child)
    d["constraints"]=[dict(name="uq_active_copy",entity="borrowings",kind="UNIQUE",
        method="PARTIAL_UNIQUE_INDEX",condition="return_date IS NULL",description="One active loan per copy",
        rationale="Preserve completed loans.",attributes=[dict(column="copy_id",role="KEY"),
        dict(column="return_date",role="CONDITION")],rules=[dict(rule_code="BR-03",justification="Prevents double borrowing.")])]
    d["indexes"]=[dict(name="idx_member_due",entity="borrowings",method="BTREE",
        columns=[dict(column=c,direction="ASC") for c in ("member_id","due_date")],
        condition=None,description="Loans by member and due date",rationale="Find member loans efficiently.")]
    d["operations"]=[dict(name="Borrow a book",description="Issue copy",preconditions="Copy available",
        postconditions="Loan recorded",requires_transaction=True,rationale="Coordinate checks and insert",
        steps=[dict(entity=t,action=a,description=s) for t,a,s in [
            ("members","SELECT","Verify member"),("book_copies","SELECT","Verify copy"),
            ("borrowings","SELECT","Check active loans"),("borrowings","INSERT","Issue loan")]])]
    for name, verbs in [("Admin",["SELECT","INSERT","UPDATE","DELETE"]),("Volunteer",["SELECT"])]:
        d["roles"].append(dict(name=name,description="Manage data" if name=="Admin" else "Read only",
            rationale="Library access policy",permissions=[dict(entity=e["name"],privilege=v,justification="Library access policy")
                for e in d["entities"] for v in verbs]))
    d["reports"]=[dict(name="Reservation fulfillment",description="Time from request to pickup",
        calculation="Average elapsed hours from created_at to picked_up_at",
        filter_condition="status = 'FULFILLED' AND picked_up_at IS NOT NULL",grouping=None,
        output_unit="hours",rationale="Exclude cancelled, expired and pending requests.",
        attributes=[dict(entity="reservations",column=c,role=r) for c,r in [
          ("created_at","INPUT"),("picked_up_at","INPUT"),("status","FILTER"),("picked_up_at","FILTER")]])]
    return payload,validate(d,payload)
