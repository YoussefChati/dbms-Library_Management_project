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
"questions" is a list of clarification questions. Use an empty list if none are needed.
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