"""Persist one validated proposal and all of its children in one transaction."""
from collections import Counter
from contextlib import closing
import json
import sqlite3

import database
from design_service import read_design_input
from .validation import validate


class StaleDesign(ValueError):
    pass


def versions(project_id):
    with closing(database.get_connection()) as db:
        db.row_factory = sqlite3.Row
        return db.execute("""SELECT d.design_id, d.version, d.created_at, d.summary
            FROM database_designs d JOIN design_exports x USING(design_id)
            WHERE project_id = ? ORDER BY version DESC""", (project_id,)).fetchall()


def load(project_id, design_id):
    with closing(database.get_connection()) as db:
        db.row_factory = sqlite3.Row
        return db.execute("""SELECT d.version, x.input_json, x.design_json,x.schema_version,x.audit,x.rule_links
            FROM database_designs d JOIN design_exports x USING(design_id)
            WHERE d.project_id=? AND d.design_id=?""",(project_id, design_id)).fetchone()


def save(project_id, payload, proposal):
    d = validate(proposal.model_dump(), payload)
    with closing(database.get_connection()) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        if read_design_input(db, project_id) != payload:
            raise StaleDesign("Requirements changed. Review them and generate again.")
        version = db.execute("SELECT COALESCE(MAX(version),0)+1 FROM database_designs WHERE project_id=?",
                             (project_id,)).fetchone()[0]
        # Names come exclusively from literal calls below. Bind all model values.
        def insert(table, **fields):
            marks = ','.join('?' for _ in fields)
            sql = f"INSERT INTO {table} ({','.join(fields)}) VALUES ({marks})"
            return db.execute(sql, tuple(fields.values())).lastrowid

        v = insert("database_designs", project_id=project_id, version=version,
                   target_dbms=payload["target_dbms"], summary=d.summary)
        database.save_design_snapshot(db, v, payload["business_rules"], payload["clarifications"])
        snapshots = dict(db.execute("SELECT rule_code,snapshot_id FROM design_rule_snapshots WHERE design_id=?", (v,)))
        entities, attrs, keys, rels = {}, {}, {}, {}
        for e in d.entities:
            eid = entities[e.name] = insert("entities", design_id=v, entity_name=e.name,
                                              description=e.description, rationale=e.rationale)
            for a in e.attributes:
                attrs[e.name,a.name] = insert("attributes", entity_id=eid, attribute_name=a.name,
                    data_type=a.data_type, is_nullable=int(a.nullable), default_value=a.default_value,
                    description=a.description, rationale=a.rationale)
            for k in e.keys:
                kid = keys[e.name,k.name] = insert("entity_keys", entity_id=eid, key_name=k.name,
                                                    key_type=k.kind, rationale=k.rationale)
                for pos, col in enumerate(k.columns, 1):
                    insert("key_attributes", key_id=kid, entity_id=eid, attribute_id=attrs[e.name,col], position=pos)
        for r in d.relationships:
            rels[r.name] = insert("relationships", design_id=v, relationship_name=r.name,
                source_entity_id=entities[r.source], target_entity_id=entities[r.target],
                source_min=r.source_min, source_max=r.source_max, target_min=r.target_min,
                target_max=r.target_max, description=r.description, rationale=r.rationale)
        for f in d.foreign_keys:
            child, parent_key = entities[f.child], keys[f.parent,f.parent_key]
            fid = insert("foreign_keys",design_id=v,relationship_id=rels[f.relationship],
                referencing_entity_id=child, referenced_entity_id=entities[f.parent], referenced_key_id=parent_key,
                constraint_name=f.name, on_delete=f.on_delete, on_update=f.on_update, rationale=f.rationale)
            for pos,col in enumerate(f.child_columns,1):
                insert("foreign_key_attributes",foreign_key_id=fid, referencing_entity_id=child,
                       referenced_key_id=parent_key, referencing_attribute_id=attrs[f.child,col], position=pos)
        for c in d.constraints:
            eid = entities[c.entity]
            cid = insert("design_constraints", design_id=v,entity_id=eid,constraint_name=c.name,
                constraint_type=c.kind,enforcement_method=c.method,condition_expression=c.condition,
                description=c.description,rationale=c.rationale)
            positions = Counter()
            for a in c.attributes:
                positions[a.role] += 1
                insert("constraint_attributes", constraint_id=cid, entity_id=eid,
                       attribute_id=attrs[c.entity,a.column], attribute_role=a.role, position=positions[a.role])
            for link in c.rules:
                insert("constraint_rule_links",constraint_id=cid,snapshot_id=snapshots[link.rule_code],
                       design_id=v,justification=link.justification)
        for i in d.indexes:
            eid = entities[i.entity]
            iid = insert("design_indexes", design_id=v,entity_id=eid,index_name=i.name,index_method=i.method,
                         condition_expression=i.condition,description=i.description,rationale=i.rationale)
            for pos,a in enumerate(i.columns,1):
                insert("index_attributes",index_id=iid,entity_id=eid,attribute_id=attrs[i.entity,a.column],
                       position=pos,sort_order=a.direction)
        for o in d.operations:
            oid = insert("design_operations",design_id=v,operation_name=o.name,description=o.description,
                preconditions=o.preconditions,postconditions=o.postconditions,
                requires_transaction=int(o.requires_transaction),rationale=o.rationale)
            for pos,s in enumerate(o.steps,1):
                insert("operation_steps",operation_id=oid,design_id=v,entity_id=entities[s.entity],
                       step_number=pos,action_type=s.action,description=s.description)
        for r in d.roles:
            rid = insert("design_roles",design_id=v,role_name=r.name,description=r.description,rationale=r.rationale)
            for p in r.permissions:
                insert("role_permissions",role_id=rid,design_id=v,entity_id=entities[p.entity],
                       privilege=p.privilege,justification=p.justification)
        for r in d.reports:
            rid = insert("design_reports",design_id=v,report_name=r.name,description=r.description,
                calculation=r.calculation,filter_condition=r.filter_condition,grouping=r.grouping,
                output_unit=r.output_unit,rationale=r.rationale)
            positions = Counter()
            for a in r.attributes:
                positions[a.role] += 1
                insert("report_attributes",report_id=rid,design_id=v,entity_id=entities[a.entity],
                       attribute_id=attrs[a.entity,a.column],attribute_role=a.role,position=positions[a.role])
        insert("design_exports",design_id=v,input_json=json.dumps(payload,ensure_ascii=False),
               design_json=d.model_dump_json(),schema_version=2,
               audit=json.dumps(getattr(proposal,"_audit",[])),rule_links=json.dumps(getattr(proposal,"_links",[])))
        return v
