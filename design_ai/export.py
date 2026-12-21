"""Per-version export. No API access, SQL execution or database file in the archive."""
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from .diagram import diagram, drawio
from .generate import INSTRUCTIONS
from .normalization import lesson
import json,re
import system_analysis as sa
from prompts import build_business_rules_prompt, build_rule_refinement_prompt

def prompt_text(original):
    fields=dict(domain='Domain',primary_entity='Primary entity focus',constraint_rule='Constraint / rule',advanced_feature='Advanced feature',access_control='Security / access control',reporting='Reporting requirement',common_tasks='Common tasks')
    return '\n\n'.join(['Forma | Current prompt templates. Snapshot values substituted for reproducibility. These are not historical API logs.',
        'PROMPT 1 | Rule extraction',build_business_rules_prompt(original['project'],fields)+sa.supplement(original.get('analysis')),
        'PROMPT 2 | Refinement',build_rule_refinement_prompt(original['project'],fields,original['business_rules'],original['clarifications'])+sa.supplement(original.get('analysis')),
        'PROMPT 3 | Design',INSTRUCTIONS,'Structured inputs are provided separately in requirements.json.'])

def sequence(op):
    def safe(value):
        return re.sub('[^a-zA-Z0-9_ .:-]',' ',value)[:82]
    lines=['@startuml','title '+safe(op.name),'actor User','participant Application','database PostgreSQL','User -> Application: '+safe(op.name)]
    if op.requires_transaction: lines.append('Application -> PostgreSQL: BEGIN')
    for step in op.steps:
        lines+=['Application -> PostgreSQL: '+step.action+' '+safe(step.entity),'PostgreSQL --> Application: Result']
    if op.requires_transaction: lines+=['alt Success','Application -> PostgreSQL: COMMIT','else Failure','Application -> PostgreSQL: ROLLBACK','end']
    return '\n'.join(lines+['Application --> User: Outcome','@enduml'])

def bundle(ctx,d,row,html):
    stream=BytesIO()
    original=ctx['original']
    with ZipFile(stream,'w',ZIP_DEFLATED) as z:
        analysis=original.get("analysis") or sa.draft(original["project"],True)
        z.writestr("analysis.json",json.dumps(dict(source="saved" if original.get("analysis") else "reconstructed draft",analysis=analysis),ensure_ascii=False,indent=2))
        for i,c in enumerate(analysis["cases"],1):
            z.writestr(f"analysis/UC-{i:02}.puml",sa.sequence(c))
        z.writestr('original-design.json' ,row['design_json'])
        z.writestr('reviewed-design.json',d.model_dump_json(indent=2))
        z.writestr('requirements.json',json.dumps(original,indent=2,ensure_ascii=False))
        z.writestr('review.json',json.dumps({k:ctx[k] for k in ['notes','coverage','version','schema_version']},indent=2,ensure_ascii=False))
        z.writestr('postgres.sql',ctx['sql'])
        z.writestr('report.html',html)
        z.writestr('prompts.txt',prompt_text(original))
        for mode in ['physical','logical']:
            z.writestr(mode+'.drawio',drawio(diagram(d,original,mode=='physical')))
        for i,op in enumerate(d.operations,1):
            z.writestr(f'sequences/UC-{i:02}.puml',sequence(op))
    return stream.getvalue()
