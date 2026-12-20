"""Compile an inspected design to reviewable PostgreSQL. Never run generated SQL in Flask."""
import re
from .validation import TYPE

def q(name):
    if not re.fullmatch(r'[a-z][a-z0-9_]{0,62}',name):
        raise ValueError('Invalid physical identifier')
    return '"'+name+'"'

def columns(names):
    return '('+', '.join(map(q,names))+')'

def expression(text, fields):
    # Closed set of tokens. No functions, subqueries, comments or free-form SQL.
    words=set("AND OR NOT NULL TRUE FALSE IS IN BETWEEN LIKE CURRENT_DATE CURRENT_TIMESTAMP".split())
    tokens=[]
    rest=text.strip()
    while rest:
        token=re.match(r"'(?:[^'\\\n\r]|'')*'|::date\b|[a-zA-Z_][a-zA-Z_0-9]*|\d+(?:\.\d+)?|<>|!=|>=|<=|[(),=<>+*/-]",rest)
        if not token: return None
        s=token.group()
        if s in fields: s=q(s)
        elif s[0].isalpha() or s[0]=='_':
            if s.upper() not in words: return None
            s=s.upper()
        tokens.append(s)
        rest=rest[len(token.group()):].lstrip()
    return ' '.join(tokens) or None

def library(d):
    required={'members':'member_id full_name email','authors':'author_id full_name',
        'books':'book_id isbn title','copies':'copy_id book_id barcode copy_status',
        'book_authors':'book_id author_id',
        'borrowings':'borrowing_id member_id copy_id borrowed_at due_date returned_at',
        'reservations':'reservation_id member_id copy_id reserved_at picked_up_at reservation_status'}
    actual={e.name:{a.name for a in e.attributes} for e in d.entities}
    return all(set(fields.split())<=actual.get(t,set()) for t,fields in required.items())

def single_copy_policy(payload):
    answers={r["answer"].strip().casefold() for r in (payload or {}).get("clarifications",[]) if r.get("answer")}
    return {"only one copy exists per book, so a separate copies table is unnecessary.",
            "only active borrowings should be restricted."} <= answers


def compile_sql(d, payload=None):
    notes=[]
    fields={e.name:{a.name for a in e.attributes} for e in d.entities}
    keys={(e.name,k.name):k.columns for e in d.entities for k in e.keys}
    out=['-- Forma | PostgreSQL 16 | Run once in a fresh database as a role with CREATEROLE.',
         '-- Use a fresh cluster or distinct role names. Existing objects cause a safe failure.',
         'BEGIN;', 'CREATE SCHEMA forma;', 'SET LOCAL search_path = forma, pg_catalog;', "SET LOCAL TIME ZONE 'UTC';"]
    for e in d.entities:
        parts=[]
        for a in e.attributes:
            if not TYPE.fullmatch(a.data_type): raise ValueError('Invalid type')
            definition=q(a.name)+' '+a.data_type
            if a.default_value:
                val=expression(a.default_value,set())
                if val: definition+=' DEFAULT '+val
                else: notes.append('Review unsupported default for '+e.name+'.'+a.name)
            parts.append(definition+('' if a.nullable else ' NOT NULL'))
        for k in e.keys:
            parts.append('CONSTRAINT '+q(k.name)+(' PRIMARY KEY ' if k.kind=='PRIMARY' else ' UNIQUE ')+columns(k.columns))
        out.append('CREATE TABLE '+q(e.name)+' (\n  '+',\n  '.join(parts)+'\n);')
    for fk in d.foreign_keys:
        out.append(f'ALTER TABLE {q(fk.child)} ADD CONSTRAINT {q(fk.name)} FOREIGN KEY {columns(fk.child_columns)} REFERENCES {q(fk.parent)} {columns(keys[fk.parent,fk.parent_key])} ON DELETE {fk.on_delete} ON UPDATE {fk.on_update};')
    # Apply the single-copy fallback only to the two explicit saved choices.
    policy=single_copy_policy(payload)
    single=policy and "copies" not in fields and {"member_id","book_id","returned_date"} <= fields.get("borrowings",set()) and any(
        f.child=="borrowings" and f.parent=="books" and list(f.child_columns)==["book_id"] for f in d.foreign_keys)
    if policy and not single:
        notes.append("Check the active borrowing rule manually. The single-copy schema was not recognized.")
    if single:
        attrs={a.name:a for e in d.entities if e.name=="borrowings" for a in e.attributes}
        if attrs["book_id"].nullable or not attrs["returned_date"].nullable or any(
                t=="borrowings" and list(cs)==["book_id"] for (t,_),cs in keys.items()):
            raise ValueError("Incompatible borrowing keys or nullability")
    partial=set()
    for c in d.constraints:
        t=q(c.entity)
        cond=expression(c.condition,fields[c.entity]) if c.condition else None
        cols=[a.column for a in c.attributes if a.role=='KEY']
        prefix=f'ALTER TABLE {t} ADD CONSTRAINT {q(c.name)} '
        if single and c.entity=="borrowings" and c.kind=="UNIQUE" and cols==["book_id"] and (
                c.method!="PARTIAL_UNIQUE_INDEX" or not cond or cond.strip(" ()")!='"returned_date" IS NULL'):
            notes.append("Replaced "+c.name+" with active-only book uniqueness to allow borrowing after return.")
            continue
        if c.kind=='CHECK' and cond:
            out.append(prefix+'CHECK ('+cond+');')
        elif c.kind=='UNIQUE' and cols:
            if any(table==c.entity and set(cs)<=set(cols) for (table,_),cs in keys.items()):
                notes.append('Omitted '+c.name+' because an existing candidate key already guarantees uniqueness.')
            elif c.method=='PARTIAL_UNIQUE_INDEX' and cond:
                partial.add((c.entity,tuple(cols),cond))
                out.append(f'CREATE UNIQUE INDEX {q(c.name)} ON {t} {columns(cols)} WHERE {cond};')
            elif c.method=='TABLE_CONSTRAINT' and not c.condition:
                out.append(prefix+'UNIQUE '+columns(cols)+';')
            else: notes.append('Manual implementation required for '+c.name)
        else: notes.append('Manual implementation required for '+c.name)
    for idx in d.indexes:
        cond=expression(idx.condition,fields[idx.entity]) if idx.condition else ''
        if idx.condition and not cond:
            notes.append('Review unsupported filter on '+idx.name)
            continue
        if idx.method=='BTREE' and (idx.entity,tuple(a.column for a in idx.columns),cond) in partial:
            notes.append('Omitted '+idx.name+' because the partial unique index covers this lookup.')
            continue
        cols=', '.join((q(a.column)+' '+(a.direction or '')).strip() for a in idx.columns)
        out.append(f'CREATE INDEX {q(idx.name)} ON {q(idx.entity)} USING {idx.method} ({cols})'+(' WHERE '+cond if cond else '')+';')
    if single and not any(t=="borrowings" and cols==("book_id",) and predicate.strip(" ()")=='"returned_date" IS NULL'
                          for t,cols,predicate in partial):
        out.append('CREATE UNIQUE INDEX forma_one_active_book ON borrowings(book_id) WHERE returned_date IS NULL;')
        notes.append("Enforced one active borrowing per book using the saved single-copy answers.")
    if library(d):
        if not any(t=='borrowings' and cols==('copy_id',) and predicate.upper()=='"RETURNED_AT" IS NULL' for t,cols,predicate in partial):
            out.append('CREATE UNIQUE INDEX forma_one_active_copy ON borrowings(copy_id) WHERE returned_at IS NULL;')
            notes.append('Added the library single-active-copy index for this schema.')
        out.append(LIBRARY)
    else:
        notes.append('Generic design. Review domain-specific transactions, trigger logic, seed data and reporting calculations before deployment.')
        out.append('CREATE VIEW forma_overview AS SELECT count(*) AS records FROM '+q(d.entities[0].name)+';')
    used=set()
    for role in d.roles:
        name=q(('forma_'+re.sub('[^a-z0-9_]+','_',role.name.lower()))[:63])
        if name in used: raise ValueError('Role names collide after normalization')
        used.add(name)
        out.extend([f'CREATE ROLE {name} NOLOGIN;', f'GRANT USAGE ON SCHEMA forma TO {name};'])
        permissions={}
        for p in role.permissions: permissions.setdefault(p.entity,set()).add(p.privilege)
        for t,privs in permissions.items():
            out.append(f'GRANT {", ".join(sorted(privs))} ON TABLE {q(t)} TO {name};')
        if library(d) and 'SELECT' in permissions.get('reservations',set()):
            out.append(f'GRANT SELECT ON reservation_fulfillment TO {name};')
    out.append('COMMIT;')
    if library(d):
        out.extend([SAMPLES,REPORTS])
    else:
        out.append('SET search_path = forma, pg_catalog;')
        for e in d.entities:
            out.append(f'SELECT count(*) AS total FROM {q(e.name)};')
        out.append('RESET search_path;')
    return '\n\n'.join(out)+'\n',notes

LIBRARY="""-- Library extension. Enforce consistent pickup state in both directions.
ALTER TABLE reservations ADD CONSTRAINT pickup_state_consistent
  CHECK ((reservation_status = 'fulfilled') = (picked_up_at IS NOT NULL));
ALTER TABLE borrowings ADD CONSTRAINT return_after_start
  CHECK (returned_at IS NULL OR returned_at >= borrowed_at);

-- An active loan is identified by its NULL return timestamp. The unique
-- partial index is authoritative even for concurrent transactions.
CREATE FUNCTION forma.sync_copy() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, forma AS $$
BEGIN
  IF TG_OP <> 'INSERT' THEN
    IF OLD.returned_at IS NULL THEN
      UPDATE forma.copies SET copy_status = 'available' WHERE copy_id = OLD.copy_id;
    END IF;
  END IF;
  IF TG_OP <> 'DELETE' THEN
    IF NEW.returned_at IS NULL THEN
      UPDATE forma.copies SET copy_status = 'borrowed' WHERE copy_id = NEW.copy_id;
    END IF;
  END IF;
  RETURN NULL;
END;
$$;

CREATE TRIGGER loan_copy_status
AFTER INSERT OR UPDATE OR DELETE ON borrowings
FOR EACH ROW EXECUTE FUNCTION forma.sync_copy();

CREATE VIEW reservation_fulfillment AS
SELECT reservation_id, member_id, copy_id, reserved_at, picked_up_at,
       picked_up_at - reserved_at AS elapsed,
       EXTRACT(EPOCH FROM (picked_up_at - reserved_at)) / 3600 AS hours
FROM reservations
WHERE reservation_status = 'fulfilled' AND picked_up_at IS NOT NULL;"""

SAMPLES="""-- Synthetic library data. IDs are supplied by the application.
BEGIN;
SET LOCAL search_path = forma, pg_catalog;
SET LOCAL TIME ZONE 'UTC';
INSERT INTO members(member_id,full_name,email) VALUES
 (1,'Ada Green','ada@example.org'),(2,'Omar Lake','omar@example.org');
INSERT INTO authors(author_id,full_name) VALUES (1,'Nora West'),(2,'Sam Lane');
INSERT INTO books(book_id,isbn,title) VALUES
 (1,'9780000000019','Tidal Maps'),(2,'9780000000026','Field Notes');
INSERT INTO book_authors(book_id,author_id) VALUES (1,1),(1,2),(2,1);
INSERT INTO copies(copy_id,book_id,barcode) VALUES
 (1,1,'C-01'),(2,1,'C-02'),(3,2,'C-03');
INSERT INTO reservations(reservation_id,member_id,copy_id,reserved_at,picked_up_at,reservation_status) VALUES
 (1,1,1,'2026-12-01 10:00','2026-12-01 12:00','fulfilled'),
 (2,2,2,'2026-12-02 10:00','2026-12-02 16:00','fulfilled'),
 (3,1,3,'2026-12-03 10:00','2026-12-04 02:00','fulfilled'),
 (4,2,3,'2026-12-05 10:00',NULL,'cancelled'),
 (5,2,1,'2026-12-06 10:00',NULL,'expired'),
 (6,1,2,'2026-12-07 10:00',NULL,'pending');
COMMIT;

-- Check out, return, then lend the same physical copy to a different member.
BEGIN;
SET LOCAL search_path = forma, pg_catalog;
SELECT copy_id FROM copies WHERE copy_id=1 FOR UPDATE;
INSERT INTO borrowings(borrowing_id,member_id,copy_id,borrowed_at,due_date)
VALUES (1,1,1,'2026-12-01 12:00+00','2026-12-15');
UPDATE borrowings SET returned_at='2026-12-08 12:00+00' WHERE borrowing_id=1;
INSERT INTO borrowings(borrowing_id,member_id,copy_id,borrowed_at,due_date)
VALUES (2,2,1,'2026-12-09 10:00+00','2026-12-23');
COMMIT;

-- Reversible deletion example
BEGIN;
DELETE FROM forma.reservations WHERE reservation_id=4 AND reservation_status='cancelled';
ROLLBACK;"""

REPORTS="""-- 1. Overall fulfillment time (expected 3 pickups, 8.00 hours).
SELECT count(*) AS fulfilled, avg(elapsed) AS average_interval,
       round(avg(hours),2) AS average_hours FROM forma.reservation_fulfillment;

-- 2. Average and slowest pickup by member.
SELECT member_id,count(*) AS pickups,round(avg(hours),2) AS mean_hours,
       round(max(hours),2) AS longest_hours
FROM forma.reservation_fulfillment GROUP BY member_id ORDER BY member_id;

-- 3. Compare wait times for each title, including multiple physical copies.
SELECT b.book_id,b.title,count(*) AS pickups,round(avg(f.hours),2) AS mean_hours
FROM forma.reservation_fulfillment f JOIN forma.copies c USING(copy_id)
JOIN forma.books b USING(book_id)
GROUP BY b.book_id,b.title ORDER BY mean_hours DESC,b.book_id;"""
