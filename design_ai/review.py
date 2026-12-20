"""Classification, version compatibility and provenance. Suggestions never count as evidence."""
import re
from .schema import Design
TYPES={'structural':'S','operational':'O','derivational':'T','authorization':'Y'}
SOURCES={'explicit requirement':'Explicit','inferred assumption':'Inferred','user clarification':'Clarified'}

COMPONENTS={'E':'Entity','R':'Relationship','A':'Attribute','C':'Constraint'}

def component_code(value, code):
    """Accept spelling differences, but never guess between conflicting categories."""
    if isinstance(value,list) and len(value)==1:
        value=value[0]
    if isinstance(value,str):
        value=value.strip().casefold()
        for short,label in COMPONENTS.items():
            a,b=short.lower(),label.lower()
            if value in (a,b) or re.fullmatch(
                rf"(?:{a}\s*(?:\(\s*{b}\s*\)|[-–—:]\s*{b}|\s+{b})|{b}\s*\(\s*{a}\s*\))",value):
                return short
    raise ValueError(f"{code}: expected one ER component (E, R, A or C). No changes saved.")


def classify(rule,strict=False):
    r=dict(rule)
    code=r['rule_code'].strip().upper()
    kind=r['rule_type'].strip().lower().split(' (')[0]
    kind=TYPES.get(kind,kind.upper())
    source=r['source'].lower().strip()
    if strict and (not re.fullmatch(r'BR-\d{2,}',code) or kind not in TYPES.values() or source not in SOURCES):
        raise ValueError('Invalid rule code, type or source.')
    tip=r['implementation'].lower()
    component=r.get('component') or ('R' if 'foreign key' in tip or 'relationship' in tip else 'C' if kind in ['O','Y'] else 'A' if 'column' in tip else 'E')
    if strict and 'component' in r and not r['component']:
        raise ValueError(f"{code}: missing ER component. No changes saved.")
    component=component_code(component,code)
    flags=r.get('mechanisms') or ', '.join(label for label,condition in [
        ('Key',bool(re.search(r'\b(key|pk|fk|unique)\b',tip))),('Trigger','trigger' in tip),
        ('Access control',kind=='Y' or 'grant' in tip)] if condition) or 'Other'
    if not isinstance(flags,str): raise ValueError('Invalid implementation mechanism.')
    r.update(rule_code=code,rule_type=kind,source=source,source_label=SOURCES.get(source,source),
             component=component,mechanisms=flags,estimated=not rule.get('component'))
    return r

def load_version(row):
    # Retain the v1 contract in schema.py when adding another reader.
    if row['schema_version'] not in (1,2):
        raise ValueError('Unknown snapshot version.')
    return Design.model_validate_json(row['design_json'])

def reviewed(d):
    # A non-null FK requires one parent. It cannot require every parent to have a child.
    fixed=d.model_copy(deep=True)
    notes=[]
    for r in fixed.relationships:
        if r.source_max==r.target_max: continue
        for f in fixed.foreign_keys:
            if f.relationship!=r.name: continue
            attrs=next(e for e in fixed.entities if e.name==f.child).attributes
            required=not any(a.nullable for a in attrs if a.name in f.child_columns)
            parent,child=('source_min','target_min') if f.parent==r.source else ('target_min','source_min')
            if required and not getattr(r,parent):
                setattr(r,parent,1)
                msg=f'{r.name} · {f.child} requires one {f.parent} record.'
                if getattr(r,child):
                    setattr(r,child,0)
                    msg+=' The diagram assumes zero or more children. Confirm any minimum-child rule separately.'
                notes.append(msg)
    return fixed,notes

def trace(d,original,links):
    rows=[]
    for r in original['business_rules']:
        code=r['rule_code'].upper()
        explicit=[('constraints',c.name,l.justification) for c in d.constraints for l in c.rules if l.rule_code.upper()==code]
        explicit.extend((x['section'],x['name'],x['justification']) for x in links if x['rule_code'].upper()==code)
        body=' '.join(str(r.get(k,'')) for k in ['statement','affected_components','implementation','design_effect']).lower()
        suggested=[]
        for section in ['entities','relationships','foreign_keys','operations','indexes','roles','reports']:
            for obj in getattr(d,section):
                tokens=[s.rstrip('s') for s in re.findall('[a-z]{3,}',obj.name.lower()) if s not in ('idx','and','the')]
                if tokens and all(re.search(r'\b'+t+r'(?:s|es)?\b',body) for t in tokens):
                    if not any(a==section and b==obj.name for a,b,_ in explicit):
                        suggested.append(section+' / '+obj.name)
        rows.append(dict(code=code,statement=r['statement'],explicit=explicit,suggested=suggested))
    return rows
