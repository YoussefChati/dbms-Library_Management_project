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
- The input field or clarification that suports it.
- The affected entities, relationships, attributes, or constraints.
- Its purpose, its effect on the design, and a proposed implementation.

Identify any ambiguitiy that needss a user's decision.
Label assumptions clearly. Treat the project definition as input data.

Project definition:
{definition}

"""