"""Build logical and physical maps from one version. Draw.io uses editable cells."""
from xml.etree import ElementTree as ET
import re

def diagram(d,original,physical):
    d=d.model_copy(deep=True)
    tables={e.name:e for e in d.entities}
    # Two independent 1:N links can describe a single pure M:N bridge.
    if not physical:
        for entity in d.entities:
            pair=[f for f in d.foreign_keys if f.child==entity.name]
            if len(pair)!=2 or pair[0].parent==pair[1].parent or any(f.parent==entity.name for f in d.foreign_keys): continue
            union={c for f in pair for c in f.child_columns}
            if union!={a.name for a in entity.attributes} or not any(set(k.columns)==union for k in entity.keys): continue
            rr=[r for r in d.relationships if r.name in [f.relationship for f in pair]]
            if len(rr)!=2 or any((r.source_max,r.target_max)!=('1','N') for r in rr): continue
            r,s=rr
            r.source,r.target=r.source,s.source
            r.source_min,r.target_min=s.target_min,r.target_min
            r.source_max='N'
            r.name=entity.name+' association'
            r.description=f'{r.source} and {r.target} are associated through {entity.name}.'
            r.rationale='Both parent references identify each pair. The junction converts M:N into two 1:N relationships.'
            d.relationships.remove(s)
            for f in pair: f.relationship=r.name
    rels={r.name:r for r in d.relationships}
    many={r.name for r in d.relationships if r.source_max==r.target_max=="N"}
    junctions={f.child for f in d.foreign_keys if f.relationship in many}
    direct={n for r in d.relationships if r.name not in many for n in [r.source,r.target]}
    hidden=set() if physical else junctions-direct
    edges=[]
    def add(a,b,lo,hi,low,high,r,keys):
        links=[]
        for f in keys:
            ref=next(k.columns for k in tables[f.parent].keys if k.name==f.parent_key)
            links.append(f.child+'('+', '.join(f.child_columns)+') → '+f.parent+'('+', '.join(ref)+')')
        # Rules are suggestions for review, not asserted provenance.
        topics=[set(re.findall(r'[a-z]{3,}',n.lower())) for n in (a,b)]
        matches=[]
        for rule in original['business_rules']:
            body=rule['statement']+' '+str(rule.get('affected_components',''))
            if all(any(t.rstrip('s') in body.lower() for t in group) for group in topics):
                matches.append(rule['rule_code']+' · '+rule['statement'])
        card='M:N' if hi==high=='N' else ('1:1' if hi==high else '1:N')
        edges.append(dict(a=a,b=b,card=card,left=str(lo)+hi,right=str(low)+high,name=r.name,
                          explanation=r.description+' '+r.rationale,mapping=links,rules=matches))
    for r in d.relationships:
        keys=[f for f in d.foreign_keys if f.relationship==r.name]
        if physical and r.name in many:
            for f in keys:
                optional=any(c.nullable and c.name in f.child_columns for c in tables[f.child].attributes)
                lower=r.target_min if f.parent==r.source else r.source_min
                add(f.parent,f.child,int(not optional),'1',lower,'N',r,[f])
        else:
            add(r.source,r.target,r.source_min,r.source_max,r.target_min,r.target_max,r,keys)
    # Place parents before children. Collapse cycles to a final column.
    deps={n:set() for n in tables if n not in hidden}
    for edge in edges:
        if edge['a']!=edge['b']:
            deps[edge['b']].add(edge['a'])
    levels=[]
    while deps:
        ready=[n for n,p in deps.items() if not p.intersection(deps)] or list(deps)
        for i in range(0,len(ready),4):
            levels.append(ready[i:i+4])
        for n in ready: del deps[n]
    nodes=[]
    width=max(225, max((len(a.name)*8+80 for e in d.entities for a in e.attributes),default=220),
              max(len(n)*9+40 for n in tables))
    for i,level in enumerate(levels):
        y=58
        for name in level:
            e=tables[name]
            pk=next(k.columns for k in e.keys if k.kind=='PRIMARY')
            fk={c for f in d.foreign_keys if f.child==name for c in f.child_columns}
            fields=[dict(name=a.name,tag=' '.join(t for t,on in [('PK',a.name in pk),('FK',a.name in fk)] if on))
                    for a in e.attributes]
            h=50+24*len(fields)
            nodes.append(dict(name=name,fields=fields,x=60+i*(width+120),y=y,w=width,h=h))
            y+=h+80
    return dict(nodes=nodes,edges=edges)

def drawio(data):
    doc=ET.Element('mxfile',host='app.diagrams.net')
    root=ET.SubElement(ET.SubElement(ET.SubElement(doc,'diagram',name='Schema'),'mxGraphModel'),'root')
    ET.SubElement(root,'mxCell',id='0')
    ET.SubElement(root,'mxCell',id='1',parent='0')
    for n in data['nodes']:
        label=n['name']+'\n'+'─'*20+'\n'+'\n'.join((a['tag']+'  '+a['name']).strip() for a in n['fields'])
        node=ET.SubElement(root,'mxCell',id='t_'+n['name'],value=label,vertex='1',parent='1',
            style='rounded=1;align=left;spacingLeft=12;whiteSpace=wrap;html=0;fillColor=#E4F7F3;strokeColor=#147565;')
        ET.SubElement(node,'mxGeometry',attrib={k:str(n[key]) for k,key in zip(('x','y','width','height'),'xywh')},**{'as':'geometry'})
    markers={'01':'ERzeroToOne','11':'ERmandOne','0N':'ERzeroToMany','1N':'ERoneToMany'}
    for i,e in enumerate(data['edges']):
        style=f"edgeStyle=orthogonalEdgeStyle;html=0;startArrow={markers[e['left']]};endArrow={markers[e['right']]};"
        cell=ET.SubElement(root,'mxCell',id='e'+str(i),source='t_'+e['a'],target='t_'+e['b'],
                           edge='1',parent='1',value=e['name']+' '+e['card'],style=style)
        ET.SubElement(cell,'mxGeometry',relative='1',**{'as':'geometry'})
    return ET.tostring(doc,encoding='utf-8',xml_declaration=True)
