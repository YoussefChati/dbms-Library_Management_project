import sqlite3
from contextlib import closing
import database

TARGET_DBMS = "PostgreSQL"

PROJECT_FIELDS = (
    "domain",
    "primary_entity",
    "constraint_rule",
    "advanced_feature",
    "access_control",
    "reporting",
    "common_tasks",
)

class DesignGenerationError(Exception):
    """Raised when a database design cannot be generated."""
    pass

class DesignNotReadyError(DesignGenerationError):
    """Raised when project requirements are incomplete or outdated."""
    pass

def prepare_design_input(project_id):
    with closing(database.get_connection()) as connection:
        connection.row_factory = sqlite3.Row

        connection.execute("BEGIN")

        return read_design_input(connection, project_id)


def read_design_input(connection, project_id):
    # Retrieve the project definition
    project = connection.execute("""
        SELECT *
        FROM projects
        WHERE id = ?
    """, (project_id,)).fetchone()

    if project is None:
        raise DesignNotReadyError(
            "Project does not exist."
        )

    # Retrieve confirmed business rules
    rules = connection.execute("""
        SELECT
            rule_code,
            rule_type,
            statement,
            source,
            source_detail,
            affected_components,
            rationale,
            design_effect,
            implementation, component, mechanisms
        FROM business_rules
        WHERE project_id = ?
          AND UPPER(TRIM(rule_code)) != 'SAMPLE-01'
        ORDER BY rule_code
    """, (project_id,)).fetchall()

    if not rules:
        raise DesignNotReadyError(
            "Generate business rules before creating a design."
        )

    if len({r['rule_code'].strip().upper() for r in rules})!=len(rules):
        raise DesignNotReadyError("Resolve duplicate business rule codes before generating.")
    rules=[{**dict(r),"rule_code":r["rule_code"].strip().upper()} for r in rules]
    # Retrieve clarification questions and answers
    questions = database.fetch_clarification_questions(
        connection,
        project_id
    )

    # Check for unanswered questions
    unanswered = [
        question["question_number"]
        for question in questions
        if not (question["answer"] or "").strip()
    ]

    if unanswered:
        raise DesignNotReadyError(
            f"Unanswered clarification questions: {unanswered}"
        )

    # Check whether the latest answers were refined
    if not database.are_clarifications_current(
        connection,
        project_id,
        questions
    ):
        raise DesignNotReadyError(
            "Refine the business rules using the latest answers "
            "before generating a database design."
        )

    # Prepare the generation input
    design_input = {
        "target_dbms": TARGET_DBMS,
        "project": {
            field: project[field]
            for field in PROJECT_FIELDS
        },
        "business_rules": [
            dict(rule) for rule in rules
        ],
        "clarifications": [
            dict(question) for question in questions
        ]
    }

    import system_analysis as sa
    body,rev,applied=sa.read(project_id,connection)
    if rev != applied:
        raise DesignNotReadyError("System analysis changed. Refine the rules in Clarify first.")
    if body:
        design_input["analysis"]=body
    return design_input
