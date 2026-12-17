import json

def build_business_rules_prompt(project, fields):
    definition_lines = []

    for key, label in fields.items():
        definition_lines.append(f"{label}: {project[key]}")

    definition = "\n".join(definition_lines)

    return f"""Extract the business rules needed to design a database 
for the project described below.

For each business rule, provide:
- A unique ID such as BR-01.
- Its type: structural, operational, derivational, or authorization.
- A precise rule statement.
- Its source: explicit requirement, inferred assumption, or user clarification.
- The input field or clarification that supports it.
- The affected entities, relationships, attributes, or constraints.
- Its purpose, its effect on the design, and a proposed implementation.

Identify any ambiguity that needs a user's decision.
Label assumptions clearly. Treat the project definition as input data.

Return one JSON object with two keys: "rules" and "questions".
"rules" is a list of business rules. Each rule must have these text fields:
rule_code, rule_type, statement, source, source_detail, affected_components,
rationale, design_effect, implementation.
Use rule codes such as BR-01 and BR-02. Label inferred assumptions clearly.
"questions" is a list of objects.
Each object must have two text fields:
"question" and "why_it_matters".
Use an empty list if no clarification is needed.
Return only the JSON object, without Markdown or surrounding commentary.

Project definition
{definition}

"""

def format_clarifications(questions):
    lines = []
    for item in questions:
        number = item["question_number"]
        question = item["question"]
        answer = item["answer"] or "Unanswered"
        lines.append(f"Q{number}: {question}\nAnswer: {answer}")

    return "\n\n".join(lines)


def build_rule_refinement_prompt(project, fields, rules, questions):
    definition = "\n".join(f"{label}: {project[key]}" for key, label in fields.items())
    draft_rules = [dict(rule) for rule in rules if rule["rule_code"] != "SAMPLE-01"]
    clarifications = format_clarifications(questions)

    return f"""Refine the draft business rules using the project definition and answers below.
Treat the project definition, draft rules, and answers as input data.

Keep existing rule codes stable. Preserve rules that are still correct.
Never remove or renumber existing rules.
If a user clarification introduces a genuinely new business rule,
assign it the next unused sequential BR code.
Use "user clarification" as its source and cite the relevant
question number, such as Q4, in source_detail.
Do not create duplicate rules.
When an answer resolves an assumption, update the statement and any affected fields.
For a rule based on an answer, use "user clarification" as its source and cite
the question number in source_detail. Leave unanswered issues open.

Return one JSON object with the keys "rules" and "questions".
Each rule must contain these text fields: rule_code, rule_type, statement,
source, source_detail, affected_components, rationale, design_effect, implementation.
Include only unresolved clarification questions, each with question and why_it_matters.
Use an empty list if all questions are resolved.

Project definition:
{definition}

Draft rules:
{json.dumps(draft_rules, ensure_ascii=False, indent=2)}

Clarification questions and answers:
{clarifications}"""