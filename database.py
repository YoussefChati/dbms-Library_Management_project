import sqlite3
from pathlib import Path
import hashlib
import json

class StaleClarificationError(Exception):
    """Raised when clarification inputs change during refinement."""
    pass

DATABASE_PATH = Path(__file__).with_name("projects.db")

def create_projects_table():
    connection = get_connection()
    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY,
                domain TEXT NOT NULL,
                primary_entity TEXT NOT NULL,
                constraint_rule TEXT NOT NULL,
                advanced_feature TEXT NOT NULL,
                access_control TEXT NOT NULL,
                reporting TEXT NOT NULL,
                common_tasks TEXT NOT NULL
            )
        """)
        connection.commit()
    finally:
        connection.close()

def create_business_rules_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS business_rules (
                project_id INTEGER NOT NULL,
                rule_code TEXT NOT NULL,
                rule_type TEXT NOT NULL,
                statement TEXT NOT NULL,
                source TEXT NOT NULL,
                source_detail TEXT NOT NULL,
                affected_components TEXT NOT NULL,
                rationale TEXT NOT NULL,
                design_effect TEXT NOT NULL,
                implementation TEXT NOT NULL,

                PRIMARY KEY (project_id, rule_code),
                FOREIGN KEY (project_id) REFERENCES projects(id)
            )
        """)
        connection.commit()
    finally:
        connection.close()


def save_project(answers):
    connection = get_connection()
    try:
        cursor = connection.execute(
            """
            INSERT INTO projects (
                domain, primary_entity, constraint_rule, advanced_feature,
                access_control, reporting, common_tasks
                )
                VALUES  (
                    :domain, :primary_entity, :constraint_rule, :advanced_feature,
                    :access_control, :reporting, :common_tasks
                )
                """,
                answers,
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()

def get_project(project_id):
    connection = get_connection()
    try:
        connection.row_factory = sqlite3.Row
        return connection.execute(
            "SELECT * FROM  projects WHERE id = ?",
            (project_id,),
        ).fetchone()
    finally:
        connection.close()

def list_projects():
    connection = get_connection()
    try:
        connection.row_factory = sqlite3.Row
        return connection.execute(
            """SELECT p.id, p.domain, p.primary_entity,p.archived,
            (SELECT d.design_id FROM database_designs d JOIN design_exports x USING(design_id)
             WHERE d.project_id=p.id ORDER BY d.version DESC LIMIT 1) AS latest,
            (SELECT count(*) FROM business_rules b WHERE b.project_id=p.id AND upper(trim(rule_code))!='SAMPLE-01') AS rules,
            (SELECT count(*) FROM database_designs d JOIN design_exports x USING(design_id)
              WHERE d.project_id=p.id) AS versions FROM projects p ORDER BY p.id DESC"""
        ).fetchall()
    finally:
        connection.close()

def get_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection

def insert_business_rules(connection, project_id, rules):
    sql = """
        INSERT INTO business_rules(
            project_id, rule_code, rule_type, statement, source,
            source_detail, affected_components, rationale,
            design_effect, implementation)
        VALUES(
            :project_id, :rule_code, :rule_type, :statement, :source,
            :source_detail, :affected_components, :rationale,
            :design_effect, :implementation)
    """

    for rule in rules:
        connection.execute(sql, {**rule, "project_id": project_id})
        connection.execute("UPDATE business_rules SET component=?,mechanisms=? WHERE project_id=? AND rule_code=?",
            (rule.get("component"),rule.get("mechanisms"),project_id,rule["rule_code"]))


def save_business_rules(project_id, rules):
    connection = get_connection()

    try:
        with connection:
            insert_business_rules(connection, project_id, rules)
    finally:
        connection.close()

def get_business_rules(project_id):
    connection = get_connection()
    try:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT *
            FROM business_rules
            WHERE project_id = ?
            ORDER BY rule_code
            """,
            (project_id,),
        ).fetchall()

        return [dict(row) for row in rows]
    finally:
        connection.close()
    

def create_clarification_questions_table():
    connection = get_connection()
    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS clarification_questions (
                project_id INTEGER NOT NULL,
                question_number INTEGER NOT NULL,
                question TEXT NOT NULL,
                why_it_matters TEXT NOT NULL,
                answer TEXT,
                PRIMARY KEY (project_id, question_number),
                FOREIGN KEY (project_id) REFERENCES projects(id)
            )
        """)
        connection.commit()
    finally:
        connection.close()

def create_clarification_options_table():
    connection = get_connection()

    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS clarification_options (
                    project_id INTEGER NOT NULL,
                    question_number INTEGER NOT NULL,
                    option_number INTEGER NOT NULL,
                    option_text TEXT NOT NULL,

                    PRIMARY KEY (
                        project_id,
                        question_number,
                        option_number
                    ),

                    FOREIGN KEY (project_id, question_number)
                    REFERENCES clarification_questions(
                        project_id,
                        question_number
                    )
                    ON DELETE CASCADE,

                    CHECK (option_number > 0)
                )
            """)
    finally:
        connection.close()

def insert_clarification_options(
    connection, project_id, question_number, options
):
    sql = """
        INSERT INTO clarification_options(
            project_id,
            question_number,
            option_number,
            option_text
        )
        VALUES (?, ?, ?, ?)
    """

    for number, option in enumerate(options, start=1):
        connection.execute(
            sql,
            (project_id, question_number, number, option)
        )

def append_clarification_questions(connection, project_id, questions):

    row = connection.execute("""
        SELECT COALESCE(MAX(question_number), 0)
        FROM clarification_questions
        WHERE project_id = ?
    """, (project_id,)).fetchone()

    last_number = row[0]
    for number, question in enumerate(
        questions, start=last_number + 1
    ):

        connection.execute("""
            INSERT INTO clarification_questions (
                project_id,
                question_number,
                question,
                why_it_matters
            )
            VALUES (?, ?, ?, ?)
        """, (
            project_id,
            number,
            question["question"],
            question["why_it_matters"]
        ))

        connection.execute("UPDATE clarification_questions SET related_br=? WHERE project_id=? AND question_number=?",
            (question.get("related_br"),project_id,number))
        insert_clarification_options(
            connection,
            project_id,
            number,
            question["options"]
        )


def get_clarification_options(project_id):
    connection = get_connection()

    try:
        connection.row_factory = sqlite3.Row

        rows = connection.execute(
            """
            SELECT question_number, option_number, option_text
            FROM clarification_options
            WHERE project_id = ?
            ORDER BY question_number, option_number
            """,
            (project_id,),
        ).fetchall()

        options = {}

        for row in rows:
            number = row["question_number"]

            if number not in options:
                options[number] = []

            options[number].append(dict(row))

        return options

    finally:
        connection.close()

def fetch_clarification_questions(connection, project_id):
    cursor = connection.cursor()
    cursor.row_factory = sqlite3.Row

    return cursor.execute(
        """
        SELECT question_number, question, why_it_matters, answer, related_br
        FROM clarification_questions
        WHERE project_id = ?
        ORDER BY question_number
        """,
        (project_id,),
    ).fetchall()


def get_clarification_questions(project_id):
    connection = get_connection()

    try:
        return fetch_clarification_questions(
            connection,
            project_id
        )

    finally:
        connection.close()

def save_clarification_answer(project_id, question_number, answer):
    connection = get_connection()
    try:
        cursor = connection.execute(
            """
            UPDATE clarification_questions
            SET answer = ?
            WHERE project_id = ? AND question_number = ?
            """,
            (answer, project_id, question_number),
        )
        connection.commit()
        return cursor.rowcount
    finally:
        connection.close()

def save_initial_analysis(project_id, rules, questions, analysis_state=None):
    if not rules:
        raise ValueError("At least one business rule is required.")

    connection = get_connection()

    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")

            existing = connection.execute(
                """
                SELECT 1 FROM business_rules WHERE project_id = ?
                UNION ALL
                SELECT 1 FROM clarification_questions WHERE project_id = ?
                LIMIT 1
                """,
                (project_id, project_id),
            ).fetchone()

            if existing:
                raise ValueError("This project already has an analysis.")

            import system_analysis
            system_analysis.apply(connection, project_id, analysis_state)
            insert_business_rules(connection, project_id, rules)

            append_clarification_questions(
                connection,
                project_id,
                questions
            )
    finally:
        connection.close()

def update_business_rules(
    project_id,
    rules,
    new_questions=(),
    *,
    expected_fingerprint, analysis_state=None
):
    sql = """
        INSERT INTO business_rules(
            project_id, rule_code, rule_type, statement, source,
            source_detail, affected_components, rationale,
            design_effect, implementation
        )
        VALUES(
            :project_id, :rule_code, :rule_type, :statement, :source,
            :source_detail, :affected_components, :rationale,
            :design_effect, :implementation
        )
        ON CONFLICT(project_id, rule_code)
        DO UPDATE SET
            rule_type = excluded.rule_type,
            statement = excluded.statement,
            source = excluded.source,
            source_detail = excluded.source_detail,
            affected_components = excluded.affected_components,
            rationale = excluded.rationale,
            design_effect = excluded.design_effect,
            implementation = excluded.implementation
    """

    rows = [{**rule, "project_id": project_id} for rule in rules]

    connection = get_connection()

    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")

            import system_analysis
            system_analysis.apply(connection, project_id, analysis_state)
            # Retrieve the latest clarification inputs
            current_questions = fetch_clarification_questions(
                connection,
                project_id
            )

            # Calculate their current fingerprint
            current_fingerprint = build_clarification_fingerprint(
                current_questions
            )

            # Reject an outdated AI response
            if current_fingerprint != expected_fingerprint:
                raise StaleClarificationError(
                    "Clarification answers changed during refinement."
                )

            existing_codes=[r[0] for r in connection.execute("SELECT rule_code FROM business_rules WHERE project_id=?",(project_id,))]
            if len(set(c.strip().upper() for c in existing_codes))!=len(existing_codes):
                raise StaleClarificationError("Duplicate rule IDs must be reviewed before refinement.")
            connection.execute("UPDATE business_rules SET rule_code=UPPER(TRIM(rule_code)) WHERE project_id=?",(project_id,))
            # Insert or update business rules
            cursor = connection.executemany(sql, rows)
            for rule in rows:
                connection.execute("UPDATE business_rules SET component=?,mechanisms=? WHERE project_id=? AND rule_code=?",
                    (rule.get("component"),rule.get("mechanisms"),project_id,rule["rule_code"]))

            if cursor.rowcount != len(rows):
                raise ValueError("Some rules could not be saved.")

            # Append newly generated clarification questions
            append_clarification_questions(
                connection,
                project_id,
                new_questions
            )

            # Record the inputs used for this refinement
            save_refinement_state(
                connection,
                project_id,
                expected_fingerprint
            )

        return cursor.rowcount

    finally:
        connection.close()

def create_database_designs_table():
    connection = get_connection()

    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS database_designs (
                    design_id INTEGER PRIMARY KEY,
                    project_id INTEGER NOT NULL,
                    version INTEGER NOT NULL CHECK (version > 0),
                    target_dbms TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                    UNIQUE (project_id, version),

                    FOREIGN KEY (project_id)
                        REFERENCES projects(id)
                        ON DELETE CASCADE
                )
            """)
    finally:
        connection.close()

def create_entities_table():
    connection = get_connection()

    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS entities (
                    entity_id INTEGER PRIMARY KEY,
                    design_id INTEGER NOT NULL,
                    entity_name TEXT NOT NULL COLLATE NOCASE,
                    description TEXT NOT NULL,
                    rationale TEXT NOT NULL,

                    UNIQUE (design_id, entity_name),

                    FOREIGN KEY (design_id)
                        REFERENCES database_designs(design_id)
                        ON DELETE CASCADE
                )
            """)
    finally:
        connection.close()

def create_attributes_table():
    connection = get_connection()

    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS attributes (
                    attribute_id INTEGER PRIMARY KEY,
                    entity_id INTEGER NOT NULL,
                    attribute_name TEXT NOT NULL COLLATE NOCASE,
                    data_type TEXT NOT NULL,
                    is_nullable INTEGER NOT NULL
                        CHECK (is_nullable IN (0, 1)),
                    default_value TEXT,
                    description TEXT NOT NULL,
                    rationale TEXT NOT NULL,

                    UNIQUE (entity_id, attribute_name),

                    FOREIGN KEY (entity_id)
                        REFERENCES entities(entity_id)
                        ON DELETE CASCADE
                )
            """)
    finally:
        connection.close()

def create_entity_keys_table():
    connection = get_connection()

    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS entity_keys (
                    key_id INTEGER PRIMARY KEY,
                    entity_id INTEGER NOT NULL,
                    key_name TEXT NOT NULL COLLATE NOCASE,
                    key_type TEXT NOT NULL
                        CHECK (key_type IN ('PRIMARY', 'ALTERNATE')),
                    rationale TEXT NOT NULL,

                    UNIQUE (entity_id, key_name),
                    UNIQUE (key_id, entity_id),

                    FOREIGN KEY (entity_id)
                        REFERENCES entities(entity_id)
                        ON DELETE CASCADE
                )
            """)

            connection.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS
                    idx_one_primary_key_per_entity
                ON entity_keys(entity_id)
                WHERE key_type = 'PRIMARY'
            """)

    finally:
        connection.close()

def create_key_attributes_table():
    connection = get_connection()

    try:
        with connection:
            connection.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS
                    idx_attributes_id_entity
                ON attributes(attribute_id, entity_id)
            """)

            connection.execute("""
                CREATE TABLE IF NOT EXISTS key_attributes (
                    key_id INTEGER NOT NULL,
                    entity_id INTEGER NOT NULL,
                    attribute_id INTEGER NOT NULL,
                    position INTEGER NOT NULL
                        CHECK (position > 0),

                    PRIMARY KEY (key_id, attribute_id),

                    UNIQUE (key_id, position),

                    FOREIGN KEY (key_id, entity_id)
                        REFERENCES entity_keys(key_id, entity_id)
                        ON DELETE CASCADE,

                    FOREIGN KEY (attribute_id, entity_id)
                        REFERENCES attributes(attribute_id, entity_id)
                        ON DELETE CASCADE
                )
            """)
    finally:
        connection.close()

def create_relationships_table():
    connection = get_connection()

    try:
        with connection:
            connection.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS
                    idx_entities_id_design
                ON entities(entity_id, design_id)
            """)

            connection.execute("""
                CREATE TABLE IF NOT EXISTS relationships (
                    relationship_id INTEGER PRIMARY KEY,
                    design_id INTEGER NOT NULL,

                    relationship_name TEXT NOT NULL COLLATE NOCASE,

                    source_entity_id INTEGER NOT NULL,
                    target_entity_id INTEGER NOT NULL,

                    source_min INTEGER NOT NULL
                        CHECK (source_min IN (0, 1)),

                    source_max TEXT NOT NULL
                        CHECK (source_max IN ('1', 'N')),

                    target_min INTEGER NOT NULL
                        CHECK (target_min IN (0, 1)),

                    target_max TEXT NOT NULL
                        CHECK (target_max IN ('1', 'N')),

                    description TEXT NOT NULL,
                    rationale TEXT NOT NULL,

                    UNIQUE (design_id, relationship_name),

                    FOREIGN KEY (design_id)
                        REFERENCES database_designs(design_id)
                        ON DELETE CASCADE,

                    FOREIGN KEY (source_entity_id, design_id)
                        REFERENCES entities(entity_id, design_id)
                        ON DELETE CASCADE,

                    FOREIGN KEY (target_entity_id, design_id)
                        REFERENCES entities(entity_id, design_id)
                        ON DELETE CASCADE
                )
            """)
    finally:
        connection.close()

def create_foreign_keys_table():
    connection = get_connection()

    try:
        with connection:
            connection.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS
                    idx_relationships_id_design
                ON relationships(relationship_id, design_id)
            """)

            connection.execute("""
                CREATE TABLE IF NOT EXISTS foreign_keys (
                    foreign_key_id INTEGER PRIMARY KEY,

                    design_id INTEGER NOT NULL,
                    relationship_id INTEGER NOT NULL,

                    referencing_entity_id INTEGER NOT NULL,
                    referenced_entity_id INTEGER NOT NULL,
                    referenced_key_id INTEGER NOT NULL,

                    constraint_name TEXT NOT NULL COLLATE NOCASE,

                    on_delete TEXT NOT NULL
                        CHECK (on_delete IN (
                            'CASCADE', 'RESTRICT', 'SET NULL',
                            'SET DEFAULT', 'NO ACTION'
                        )),

                    on_update TEXT NOT NULL
                        CHECK (on_update IN (
                            'CASCADE', 'RESTRICT', 'SET NULL',
                            'SET DEFAULT', 'NO ACTION'
                        )),

                    rationale TEXT NOT NULL,

                    UNIQUE (referencing_entity_id, constraint_name),

                    UNIQUE (
                        foreign_key_id,
                        referencing_entity_id,
                        referenced_key_id
                    ),

                    FOREIGN KEY (design_id)
                        REFERENCES database_designs(design_id)
                        ON DELETE CASCADE,

                    FOREIGN KEY (relationship_id, design_id)
                        REFERENCES relationships(
                            relationship_id, design_id
                        )
                        ON DELETE CASCADE,

                    FOREIGN KEY (referencing_entity_id, design_id)
                        REFERENCES entities(entity_id, design_id)
                        ON DELETE CASCADE,

                    FOREIGN KEY (referenced_entity_id, design_id)
                        REFERENCES entities(entity_id, design_id)
                        ON DELETE CASCADE,

                    FOREIGN KEY (referenced_key_id, referenced_entity_id)
                        REFERENCES entity_keys(key_id, entity_id)
                        ON DELETE CASCADE
                )
            """)
    finally:
        connection.close()

def create_foreign_key_attributes_table():
    connection = get_connection()

    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS foreign_key_attributes (
                    foreign_key_id INTEGER NOT NULL,
                    referencing_entity_id INTEGER NOT NULL,
                    referenced_key_id INTEGER NOT NULL,
                    referencing_attribute_id INTEGER NOT NULL,

                    position INTEGER NOT NULL
                        CHECK (position > 0),

                    PRIMARY KEY (foreign_key_id, position),

                    UNIQUE (
                        foreign_key_id,
                        referencing_attribute_id
                    ),

                    FOREIGN KEY (
                        foreign_key_id,
                        referencing_entity_id,
                        referenced_key_id
                    )
                        REFERENCES foreign_keys(
                            foreign_key_id,
                            referencing_entity_id,
                            referenced_key_id
                        )
                        ON DELETE CASCADE,

                    FOREIGN KEY (
                        referencing_attribute_id,
                        referencing_entity_id
                    )
                        REFERENCES attributes(
                            attribute_id,
                            entity_id
                        )
                        ON DELETE CASCADE,

                    FOREIGN KEY (referenced_key_id, position)
                        REFERENCES key_attributes(key_id, position)
                        ON DELETE CASCADE
                )
            """)
    finally:
        connection.close()       

def create_design_rule_snapshots_table():
    connection = get_connection()

    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS design_rule_snapshots (
                    snapshot_id INTEGER PRIMARY KEY,

                    design_id INTEGER NOT NULL,

                    rule_code TEXT NOT NULL COLLATE NOCASE,
                    rule_type TEXT NOT NULL,
                    statement TEXT NOT NULL,
                    source TEXT NOT NULL,
                    source_detail TEXT NOT NULL,
                    affected_components TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    design_effect TEXT NOT NULL,
                    implementation TEXT NOT NULL,

                    UNIQUE (design_id, rule_code),
                    UNIQUE (snapshot_id, design_id),

                    FOREIGN KEY (design_id)
                        REFERENCES database_designs(design_id)
                        ON DELETE CASCADE
                )
            """)
    finally:
        connection.close()

def create_design_answer_snapshots_table():
    connection = get_connection()

    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS design_answer_snapshots (
                    design_id INTEGER NOT NULL,

                    question_number INTEGER NOT NULL
                        CHECK (question_number > 0),

                    question TEXT NOT NULL,
                    why_it_matters TEXT NOT NULL,
                    answer TEXT NOT NULL
                        CHECK (length(trim(answer)) > 0),

                    PRIMARY KEY (design_id, question_number),

                    FOREIGN KEY (design_id)
                        REFERENCES database_designs(design_id)
                        ON DELETE CASCADE
                )
            """)
    finally:
        connection.close()

def save_design_snapshot(connection, design_id, rules, questions):
    rules = [
        dict(rule) for rule in rules
        if rule["rule_code"] != "SAMPLE-01"
    ]

    questions = [dict(q) for q in questions]

    if not rules:
        raise ValueError("Cannot snapshot an empty set of rules.")

    if any(not (q["answer"] or "").strip() for q in questions):
        raise ValueError("Cannot snapshot unanswered questions.")

    existing = connection.execute("""
        SELECT 1
        FROM design_rule_snapshots
        WHERE design_id = ?

        UNION ALL

        SELECT 1
        FROM design_answer_snapshots
        WHERE design_id = ?

        LIMIT 1
    """, (design_id, design_id)).fetchone()

    if existing:
        raise ValueError("This design already has a snapshot.")
    
    connection.executemany("""
        INSERT INTO design_rule_snapshots (
            design_id,
            rule_code,
            rule_type,
            statement,
            source,
            source_detail,
            affected_components,
            rationale,
            design_effect,
            implementation
        )
        VALUES (
            :design_id,
            :rule_code,
            :rule_type,
            :statement,
            :source,
            :source_detail,
            :affected_components,
            :rationale,
            :design_effect,
            :implementation
        )
    """, [
        {**rule, "design_id": design_id}
        for rule in rules
    ])
    connection.executemany("""
        INSERT INTO design_answer_snapshots (
            design_id,
            question_number,
            question,
            why_it_matters,
            answer
        )
        VALUES (
            :design_id,
            :question_number,
            :question,
            :why_it_matters,
            :answer
        )
    """, [
        {**question, "design_id": design_id}
        for question in questions
    ])

def build_clarification_fingerprint(questions):
    normalized_questions = []

    for question in questions:
        normalized_questions.append({
            "question_number": question["question_number"],
            "question": question["question"],
            "why_it_matters": question["why_it_matters"],
            "answer": question["answer"]
        })

    normalized_questions.sort(
        key=lambda question: question["question_number"]
    )

    serialized = json.dumps(
        normalized_questions,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()

def create_project_refinement_state_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS project_refinement_state (
                project_id INTEGER PRIMARY KEY,

                clarification_fingerprint TEXT NOT NULL
                    CHECK (
                        length(clarification_fingerprint) = 64
                    ),

                refined_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (project_id)
                    REFERENCES projects(id)
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    finally:
        connection.close()

def save_refinement_state(connection, project_id, fingerprint):
    connection.execute("""
        INSERT INTO project_refinement_state (
            project_id,
            clarification_fingerprint
        )
        VALUES (?, ?)

        ON CONFLICT(project_id)
        DO UPDATE SET
            clarification_fingerprint =
                excluded.clarification_fingerprint,
            refined_at = CURRENT_TIMESTAMP
    """, (
        project_id,
        fingerprint
    ))

def are_clarifications_current(connection, project_id, questions):
    questions = list(questions)

    if not questions:
        return True

    if any(
        not (question["answer"] or "").strip()
        for question in questions
    ):
        return False

    row = connection.execute("""
        SELECT clarification_fingerprint
        FROM project_refinement_state
        WHERE project_id = ?
    """, (project_id,)).fetchone()

    if row is None:
        return False

    current_fingerprint = build_clarification_fingerprint(
        questions
    )

    return row[0] == current_fingerprint

def create_design_constraints_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS design_constraints (
                constraint_id INTEGER PRIMARY KEY,

                design_id INTEGER NOT NULL,

                entity_id INTEGER NOT NULL,

                constraint_name TEXT NOT NULL COLLATE NOCASE
                    CHECK (length(trim(constraint_name)) > 0),

                constraint_type TEXT NOT NULL
                    CHECK (
                        constraint_type IN (
                            'CHECK',
                            'UNIQUE',
                            'EXCLUSION',
                            'BUSINESS_RULE'
                        )
                    ),

                enforcement_method TEXT NOT NULL
                    CHECK (
                        enforcement_method IN (
                            'TABLE_CONSTRAINT',
                            'PARTIAL_UNIQUE_INDEX',
                            'TRIGGER',
                            'APPLICATION'
                        )
                    ),

                condition_expression TEXT
                    CHECK (
                        condition_expression IS NULL
                        OR length(trim(condition_expression)) > 0
                    ),

                description TEXT NOT NULL
                    CHECK (length(trim(description)) > 0),

                rationale TEXT NOT NULL
                    CHECK (length(trim(rationale)) > 0),

                UNIQUE (design_id, constraint_name),

                UNIQUE (constraint_id, entity_id),

                UNIQUE (constraint_id, design_id),

                CHECK (
                    (
                        constraint_type = 'CHECK'
                        AND enforcement_method = 'TABLE_CONSTRAINT'
                        AND condition_expression IS NOT NULL
                    )
                    OR
                    (
                        constraint_type = 'UNIQUE'
                        AND enforcement_method = 'TABLE_CONSTRAINT'
                        AND condition_expression IS NULL
                    )
                    OR
                    (
                        constraint_type = 'UNIQUE'
                        AND enforcement_method = 'PARTIAL_UNIQUE_INDEX'
                        AND condition_expression IS NOT NULL
                    )
                    OR
                    (
                        constraint_type = 'EXCLUSION'
                        AND enforcement_method = 'TABLE_CONSTRAINT'
                        AND condition_expression IS NOT NULL
                    )
                    OR
                    (
                        constraint_type = 'BUSINESS_RULE'
                        AND enforcement_method IN (
                            'TRIGGER',
                            'APPLICATION'
                        )
                    )
                ),

                FOREIGN KEY (design_id)
                    REFERENCES database_designs(design_id)
                    ON DELETE CASCADE,

                FOREIGN KEY (entity_id, design_id)
                    REFERENCES entities(entity_id, design_id)
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    finally:
        connection.close()

def create_constraint_attributes_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS constraint_attributes (
                constraint_id INTEGER NOT NULL,

                entity_id INTEGER NOT NULL,

                attribute_id INTEGER NOT NULL,

                attribute_role TEXT NOT NULL
                    CHECK (
                        attribute_role IN (
                            'KEY',
                            'CONDITION',
                            'DEPENDENCY'
                        )
                    ),

                position INTEGER NOT NULL
                    CHECK (
                        typeof(position) = 'integer'
                        AND position > 0
                    ),

                PRIMARY KEY (
                    constraint_id,
                    attribute_id,
                    attribute_role
                ),

                UNIQUE (
                    constraint_id,
                    attribute_role,
                    position
                ),

                FOREIGN KEY (constraint_id, entity_id)
                    REFERENCES design_constraints(
                        constraint_id,
                        entity_id
                    )
                    ON DELETE CASCADE,

                FOREIGN KEY (attribute_id, entity_id)
                    REFERENCES attributes(
                        attribute_id,
                        entity_id
                    )
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    finally:
        connection.close()

def create_constraint_rule_links_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS constraint_rule_links (
                constraint_id INTEGER NOT NULL,

                snapshot_id INTEGER NOT NULL,

                design_id INTEGER NOT NULL,

                justification TEXT NOT NULL
                    CHECK (length(trim(justification)) > 0),

                PRIMARY KEY (
                    constraint_id,
                    snapshot_id
                ),

                FOREIGN KEY (constraint_id, design_id)
                    REFERENCES design_constraints(
                        constraint_id,
                        design_id
                    )
                    ON DELETE CASCADE,

                FOREIGN KEY (snapshot_id, design_id)
                    REFERENCES design_rule_snapshots(
                        snapshot_id,
                        design_id
                    )
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    finally:
        connection.close()

def create_design_indexes_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS design_indexes (
                index_id INTEGER PRIMARY KEY,

                design_id INTEGER NOT NULL,

                entity_id INTEGER NOT NULL,

                index_name TEXT NOT NULL COLLATE NOCASE
                    CHECK (length(trim(index_name)) > 0),

                index_method TEXT NOT NULL
                    CHECK (
                        index_method IN (
                            'BTREE',
                            'HASH',
                            'GIN',
                            'GIST',
                            'BRIN',
                            'SPGIST'
                        )
                    ),

                condition_expression TEXT
                    CHECK (
                        condition_expression IS NULL
                        OR length(trim(condition_expression)) > 0
                    ),

                description TEXT NOT NULL
                    CHECK (length(trim(description)) > 0),

                rationale TEXT NOT NULL
                    CHECK (length(trim(rationale)) > 0),

                UNIQUE (design_id, index_name),

                UNIQUE (index_id, entity_id),

                UNIQUE (index_id, design_id),

                FOREIGN KEY (design_id)
                    REFERENCES database_designs(design_id)
                    ON DELETE CASCADE,

                FOREIGN KEY (entity_id, design_id)
                    REFERENCES entities(entity_id, design_id)
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    finally:
        connection.close()

def create_index_attributes_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS index_attributes (
                index_id INTEGER NOT NULL,

                entity_id INTEGER NOT NULL,

                attribute_id INTEGER NOT NULL,

                position INTEGER NOT NULL
                    CHECK (
                        typeof(position) = 'integer'
                        AND position > 0
                    ),

                sort_order TEXT
                    CHECK (
                        sort_order IN ('ASC', 'DESC')
                    ),

                PRIMARY KEY (
                    index_id,
                    attribute_id
                ),

                UNIQUE (
                    index_id,
                    position
                ),

                FOREIGN KEY (index_id, entity_id)
                    REFERENCES design_indexes(
                        index_id,
                        entity_id
                    )
                    ON DELETE CASCADE,

                FOREIGN KEY (attribute_id, entity_id)
                    REFERENCES attributes(
                        attribute_id,
                        entity_id
                    )
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    finally:
        connection.close()

def create_design_operations_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS design_operations (
                operation_id INTEGER PRIMARY KEY,

                design_id INTEGER NOT NULL,

                operation_name TEXT NOT NULL COLLATE NOCASE
                    CHECK (length(trim(operation_name)) > 0),

                description TEXT NOT NULL
                    CHECK (length(trim(description)) > 0),

                preconditions TEXT NOT NULL
                    CHECK (length(trim(preconditions)) > 0),

                postconditions TEXT NOT NULL
                    CHECK (length(trim(postconditions)) > 0),

                requires_transaction INTEGER NOT NULL
                    CHECK (requires_transaction IN (0, 1)),

                rationale TEXT NOT NULL
                    CHECK (length(trim(rationale)) > 0),

                UNIQUE (design_id, operation_name),

                UNIQUE (operation_id, design_id),

                FOREIGN KEY (design_id)
                    REFERENCES database_designs(design_id)
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    finally:
        connection.close()

def create_operation_steps_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS operation_steps (
                step_id INTEGER PRIMARY KEY,

                operation_id INTEGER NOT NULL,

                design_id INTEGER NOT NULL,

                entity_id INTEGER NOT NULL,

                step_number INTEGER NOT NULL
                    CHECK (
                        typeof(step_number) = 'integer'
                        AND step_number > 0
                    ),

                action_type TEXT NOT NULL
                    CHECK (
                        action_type IN (
                            'SELECT',
                            'INSERT',
                            'UPDATE',
                            'DELETE'
                        )
                    ),

                description TEXT NOT NULL
                    CHECK (length(trim(description)) > 0),

                UNIQUE (operation_id, step_number),

                FOREIGN KEY (operation_id, design_id)
                    REFERENCES design_operations(
                        operation_id,
                        design_id
                    )
                    ON DELETE CASCADE,

                FOREIGN KEY (entity_id, design_id)
                    REFERENCES entities(
                        entity_id,
                        design_id
                    )
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    finally:
        connection.close()

def create_design_roles_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS design_roles (
                role_id INTEGER PRIMARY KEY,

                design_id INTEGER NOT NULL,

                role_name TEXT NOT NULL COLLATE NOCASE
                    CHECK (length(trim(role_name)) > 0),

                description TEXT NOT NULL
                    CHECK (length(trim(description)) > 0),

                rationale TEXT NOT NULL
                    CHECK (length(trim(rationale)) > 0),

                UNIQUE (design_id, role_name),

                UNIQUE (role_id, design_id),

                FOREIGN KEY (design_id)
                    REFERENCES database_designs(design_id)
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    finally:
        connection.close()

def create_role_permissions_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS role_permissions (
                role_id INTEGER NOT NULL,

                design_id INTEGER NOT NULL,

                entity_id INTEGER NOT NULL,

                privilege TEXT NOT NULL
                    CHECK (
                        privilege IN (
                            'SELECT',
                            'INSERT',
                            'UPDATE',
                            'DELETE'
                        )
                    ),

                justification TEXT NOT NULL
                    CHECK (length(trim(justification)) > 0),

                PRIMARY KEY (
                    role_id,
                    entity_id,
                    privilege
                ),

                FOREIGN KEY (role_id, design_id)
                    REFERENCES design_roles(
                        role_id,
                        design_id
                    )
                    ON DELETE CASCADE,

                FOREIGN KEY (entity_id, design_id)
                    REFERENCES entities(
                        entity_id,
                        design_id
                    )
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    finally:
        connection.close()

def create_design_reports_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS design_reports (
                report_id INTEGER PRIMARY KEY,

                design_id INTEGER NOT NULL,

                report_name TEXT NOT NULL COLLATE NOCASE
                    CHECK (length(trim(report_name)) > 0),

                description TEXT NOT NULL
                    CHECK (length(trim(description)) > 0),

                calculation TEXT NOT NULL
                    CHECK (length(trim(calculation)) > 0),

                filter_condition TEXT
                    CHECK (length(trim(filter_condition)) > 0),

                grouping TEXT
                    CHECK (length(trim(grouping)) > 0),

                output_unit TEXT
                    CHECK (length(trim(output_unit)) > 0),

                rationale TEXT NOT NULL
                    CHECK (length(trim(rationale)) > 0),

                UNIQUE (design_id, report_name),

                UNIQUE (report_id, design_id),

                FOREIGN KEY (design_id)
                    REFERENCES database_designs(design_id)
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    finally:
        connection.close()


def create_report_attributes_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS report_attributes (
                report_id INTEGER NOT NULL,

                design_id INTEGER NOT NULL,

                entity_id INTEGER NOT NULL,

                attribute_id INTEGER NOT NULL,

                attribute_role TEXT NOT NULL
                    CHECK (
                        attribute_role IN (
                            'INPUT',
                            'OUTPUT',
                            'FILTER',
                            'GROUP_BY',
                            'ORDER_BY',
                            'JOIN'
                        )
                    ),

                position INTEGER NOT NULL
                    CHECK (
                        typeof(position) = 'integer'
                        AND position > 0
                    ),

                PRIMARY KEY (
                    report_id,
                    attribute_id,
                    attribute_role
                ),

                UNIQUE (
                    report_id,
                    attribute_role,
                    position
                ),

                FOREIGN KEY (report_id, design_id)
                    REFERENCES design_reports(
                        report_id,
                        design_id
                    )
                    ON DELETE CASCADE,

                FOREIGN KEY (entity_id, design_id)
                    REFERENCES entities(
                        entity_id,
                        design_id
                    )
                    ON DELETE CASCADE,

                FOREIGN KEY (attribute_id, entity_id)
                    REFERENCES attributes(
                        attribute_id,
                        entity_id
                    )
                    ON DELETE CASCADE
            )
        """)

        connection.commit()

    finally:
        connection.close()

def init_db():
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS project_analysis(
            project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
            body TEXT NOT NULL, revision INTEGER NOT NULL, applied INTEGER NOT NULL)""")
    conn.close()
    create_projects_table()
    create_business_rules_table()
    create_clarification_questions_table()
    create_clarification_options_table()
    create_database_designs_table()
    create_entities_table()
    create_attributes_table()
    create_entity_keys_table()
    create_key_attributes_table()
    create_relationships_table()
    create_foreign_keys_table()
    create_foreign_key_attributes_table()
    create_design_rule_snapshots_table()
    create_design_answer_snapshots_table()
    create_project_refinement_state_table()
    create_design_constraints_table()
    create_constraint_attributes_table()
    create_constraint_rule_links_table()
    create_design_indexes_table()
    create_index_attributes_table()
    create_design_operations_table()
    create_operation_steps_table()
    create_design_roles_table()
    create_role_permissions_table()
    create_design_reports_table()
    create_report_attributes_table()

    from contextlib import closing
    with closing(get_connection()) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS design_exports (
                design_id INTEGER PRIMARY KEY REFERENCES database_designs(design_id) ON DELETE CASCADE,
                input_json TEXT NOT NULL,
                design_json TEXT NOT NULL
            )
        """)


        for table,column,definition in [
            ("business_rules","component","TEXT"),("business_rules","mechanisms","TEXT"),
            ("clarification_questions","related_br","TEXT"),
            ("design_exports","schema_version","INTEGER NOT NULL DEFAULT 1"),
            ("design_exports","audit","TEXT NOT NULL DEFAULT '[]'"),
            ("design_exports","rule_links","TEXT NOT NULL DEFAULT '[]'"),
            ("projects","archived","INTEGER DEFAULT 0")]:
            if column not in [x[1] for x in db.execute(f"PRAGMA table_info({table})")]:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

if __name__ == "__main__":
    init_db()
    print(f"Database tables ready in {DATABASE_PATH}")
