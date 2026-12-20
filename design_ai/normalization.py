"""Reconstruct a teaching example from saved keys. Never mutate the design."""
from itertools import chain


def value(a, i):
    name, kind = a.name, a.data_type
    if kind == 'BOOLEAN':
        return ('false','true')[i % 2]
    if kind == 'DATE':
        return f'2026-02-{i:02}'
    if kind.startswith('TIMESTAMP'):
        return f'2026-02-{i:02} 12:00'
    if kind == 'TIME':
        return f'{i:02}:00'
    if kind == 'UUID':
        return f'00000000-0000-4000-8000-{i:012}'
    if kind.startswith(('VARCHAR','TEXT')):
        if 'email' in name:
            return f'user{i}@example.org'
        return name.replace('_',' ').capitalize() + ' ' + chr(64+i)
    return str(i)


def lesson(d, name, level):
    tables = {e.name:e for e in d.entities}
    e = tables[name]
    pk = next(k.columns for k in e.keys if k.kind=='PRIMARY')
    attrs = {a.name:a for a in e.attributes}
    keys = [set(k.columns) for k in e.keys]
    # Show every non-prime descriptive field for each disjoint mandatory lookup.
    links, used = [], set()
    for fk in d.foreign_keys:
        if fk.child != name or fk.parent == name:
            continue
        cols = set(fk.child_columns)
        rel = next(r for r in d.relationships if r.name==fk.relationship)
        if (used & cols or any(k <= cols for k in keys)
                or any(attrs[x].nullable for x in cols)
                or rel.source_max==rel.target_max=='1'):
            continue
        parent = tables[fk.parent]
        target = next(k for k in parent.keys if k.name==fk.parent_key)
        prime = set(chain.from_iterable(k.columns for k in parent.keys))
        desc = [a for a in parent.attributes if a.name not in prime]
        if not desc:
            continue
        used.update(cols)
        subset = next((k.columns for k in e.keys if cols < set(k.columns)),None)
        for field in desc:
            links.append(dict(parent=parent.name,det=fk.child_columns,ref=target.columns,
                          field=field,alias=fk.parent+'.'+field.name+' ['+', '.join(fk.child_columns)+']',
                          kind='Partial' if subset else 'Transitive',subset=subset,remove=2 if subset else 3))
    active = [l for l in links if level < l['remove']]
    partial = any(l['remove']==2 for l in active)
    rows = []
    determinants=list(dict.fromkeys(tuple(l['det']) for l in links))
    for i in range(max(len(determinants)+1,2)):
        row = {a.name:value(a,i+1) for a in e.attributes}
        for l in links:
            j=determinants.index(tuple(l["det"]))
            # Row j+2 repeats just this lookup. No candidate key is contained in it.
            n = 1 if i==j+1 else i+1
            for c in l['det']:
                row[c] = value(attrs[c],n)
            row[l['alias']] = value(l['field'],n)
            l['repeat'] = j+2
        rows.append(row)
    columns = list(attrs)+[l['alias'] for l in active]
    for l in links:
        l['rows'] = list(dict.fromkeys(tuple(r[c] for c in l['det']+[l['alias']]) for r in rows))
        l['example'] = rows[0][l['alias']]
    return dict(name=name,pk=pk,columns=columns,rows=rows,links=links,active=active,
                keys=[(k.columns,[c for c in columns if c not in k.columns]) for k in e.keys],
                checks=[level>0,level>0 and not partial,level>0 and not active])
