"""Cross-check references and design invariants. Never evaluate expressions."""
import re
from collections import defaultdict
from .schema import Design

TYPE = re.compile(r"(?:SMALLINT|INTEGER|BIGINT|BOOLEAN|TEXT|DATE|TIME|TIMESTAMP|TIMESTAMPTZ|UUID|JSONB|REAL|DOUBLE PRECISION|VARCHAR\([1-9][0-9]{0,5}\)|NUMERIC(?:\([1-9][0-9]{0,2}(?:,[0-9]{1,3})?\))?)")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def unique(items, label):
    seen = set()
    for item in items:
        check(item not in seen, f"Duplicate {label}: {item}")
        seen.add(item)


def names(items, label, physical=True):
    unique((x.name.casefold() for x in items), label)
    if physical:
        for item in items:
            check(re.fullmatch(r"[a-z][a-z0-9_]{0,62}", item.name),
                  f"Use lower_snake_case for {label}: {item.name}")
    return {x.name: x for x in items}


def validate(data, payload):
    d = Design.model_validate(data)
    codes = {r['rule_code'] for r in payload['business_rules']}
    entities = names(d.entities, "entity")
    check(entities, "Missing entities")
    columns, keys = {}, {}

    def col(table, name):
        check((table, name) in columns, f"Unknown column {table}.{name}")
        return columns[table, name]

    for e in d.entities:
        names(e.attributes, "attribute")
        names(e.keys, "key")
        check(sum(k.kind == "PRIMARY" for k in e.keys) == 1, f"{e.name} needs one primary key")
        for a in e.attributes:
            check(TYPE.fullmatch(a.data_type), f"Unsupported type {a.data_type}")
            columns[e.name, a.name] = a
        for k in e.keys:
            check(k.columns, f"Empty key {k.name}")
            unique(k.columns, k.name)
            for c in k.columns:
                check(not col(e.name, c).nullable, f"Candidate key {k.name} is nullable")
            keys[e.name, k.name] = k
    rels = names(d.relationships, "relationship", False)
    for r in d.relationships:
        check(r.source in entities and r.target in entities, f"Unknown endpoint in {r.name}")
    names(d.foreign_keys, "foreign key")
    groups = defaultdict(list)
    for f in d.foreign_keys:
        check(f.relationship in rels, f"Missing relationship for {f.name}")
        r = rels[f.relationship]
        groups[r.name].append(f)
        endpoints = {r.source, r.target}
        if r.source_max == r.target_max == "N":
            check(f.parent in endpoints and f.child not in endpoints, f"Expected junction for {r.name}")
        else:
            check({f.child, f.parent} == endpoints, f"Wrong endpoints for {f.name}")
            if r.source_max != r.target_max:
                check(f.child == (r.target if r.target_max == "N" else r.source), f"Wrong many side for {f.name}")
            if r.source_max == r.target_max == "1":
                check(any(k.columns == f.child_columns for k in entities[f.child].keys), f"Missing unique key for {r.name}")
        parent = keys.get((f.parent, f.parent_key))
        check(parent and len(parent.columns) == len(f.child_columns), f"Wrong key or column count for {f.name}")
        unique(f.child_columns, f.name)
        for child, ref in zip(f.child_columns, parent.columns):
            a = col(f.child, child)
            if r.source_max!=r.target_max or r.source_max=="1":
                minimum=r.source_min if f.parent==r.source else r.target_min
                check(not (minimum and a.nullable),f"Mandatory parent with nullable column in {f.name}")
            check(a.data_type == col(f.parent, ref).data_type, f"Type mismatch for {f.name}")
            if "SET NULL" in (f.on_delete, f.on_update):
                check(a.nullable, f"SET NULL on required column {child}")
            if "SET DEFAULT" in (f.on_delete, f.on_update):
                check(a.default_value is not None, f"No default for {child}")
    for r in d.relationships:
        links = groups[r.name]
        check(links, f"Relationship lacks foreign keys: {r.name}")
        if r.source_max == r.target_max == "N":
            check(len(links) == 2 and len({f.child for f in links}) == 1
                  and {f.parent for f in links} == {r.source, r.target}, f"Incomplete junction for {r.name}")
            combined={c for f in links for c in f.child_columns}
            check(any(set(k.columns)==combined for k in entities[links[0].child].keys)
                  or any(c.entity==links[0].child and c.kind=="UNIQUE" and c.method=="TABLE_CONSTRAINT"
                     and {a.column for a in c.attributes if a.role=="KEY"}==combined for c in d.constraints),
                  f"Junction must uniquely identify the pair for {r.name}")
    names(d.constraints, "constraint")
    for c in d.constraints:
        check(c.entity in entities and c.rules, f"Missing entity or rule link for {c.name}")
        unique((l.rule_code for l in c.rules), c.name)
        check(all(l.rule_code in codes for l in c.rules), f"Unknown rule for {c.name}")
        unique(((a.column, a.role) for a in c.attributes), c.name)
        for a in c.attributes:
            col(c.entity, a.column)
        valid = {"CHECK": ["TABLE_CONSTRAINT"], "UNIQUE": ["TABLE_CONSTRAINT","PARTIAL_UNIQUE_INDEX"],
                 "EXCLUSION": ["TABLE_CONSTRAINT"], "BUSINESS_RULE": ["TRIGGER","APPLICATION"]}
        check(c.method in valid[c.kind], f"Invalid method for {c.name}")
        if c.kind != "BUSINESS_RULE":
            needs = c.kind != "UNIQUE" or c.method == "PARTIAL_UNIQUE_INDEX"
            check(bool(c.condition) == needs, f"Wrong condition for {c.name}")
            check(c.attributes, f"Missing attributes for {c.name}")
        if c.kind == "UNIQUE":
            check(any(a.role == "KEY" for a in c.attributes), f"Missing key for {c.name}")
    names(d.indexes, "index")
    for i in d.indexes:
        check(i.columns, f"Empty index {i.name}")
        unique((a.column for a in i.columns), i.name)
        if i.method in ("HASH", "SPGIST"):
            check(len(i.columns) == 1, f"Single column required for {i.name}")
        for a in i.columns:
            col(i.entity, a.column)
            check(i.method == "BTREE" or a.direction is None, f"Remove direction from {i.name}")
    names(d.operations, "operation", False)
    for o in d.operations:
        check(o.steps and all(s.entity in entities for s in o.steps), f"Invalid steps for {o.name}")
    names(d.roles, "role", False)
    for role in d.roles:
        policy=payload.get('project',{}).get('access_control','')
        clauses=re.split(r'[.;,]',policy)
        relevant=' '.join(s for s in clauses if re.search(r'\b'+re.escape(role.name)+r's?\b',s,re.I))
        if re.search(r'\b(?:read[ -]?only|select[ -]?only)\b',role.description+' '+relevant,re.I):
            check(all(p.privilege=="SELECT" for p in role.permissions),f"Read-only role has write access: {role.name}")
        unique(((p.entity, p.privilege) for p in role.permissions), role.name)
        check(all(p.entity in entities for p in role.permissions), f"Unknown table for {role.name}")
    names(d.reports, "report", False)
    for report in d.reports:
        check(report.attributes, f"Missing fields for {report.name}")
        unique(((a.entity,a.column,a.role) for a in report.attributes), report.name)
        for a in report.attributes:
            col(a.entity, a.column)
    return d
