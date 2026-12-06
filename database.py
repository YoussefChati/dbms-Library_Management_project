import sqlite3
from pathlib import Path

DATABASE_PATH = Path(__file__).with_name("projects.db")

def create_projects_table():
    connection = get_connection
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
                project_id INTEGER NOT_NULL,
                rule_id TEXT NOT NULL,
                rule_type TEXT NOT NULL,
                statement TEXT NOT NULL,
                source TEXT NOT NULL,
                source_detail TEXT NOT NULL,
                affected_componenets TEXT NOT NULL,
                rationale TEXT NOT NULL,
                design_effect TEXT NOT NULL,
                implementation TEXT NOT NULL,
                
                PRIMARY KEY (project_id, rule_code),
                FOREIGN KEY (project_id) REFERENCES project(id)
            )        
        """)
        connection.commit()
    finally:
        connection.close()


def save_project(answers):
    connection = get_connection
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
    connection = get_connection
    try:
        connection.row_factory = sqlite3.Row
        return connection.execute(
            "SELECT * FROM  projects WHERE id = ?",
            (project_id,),
        ).fetchone()
    finally:
        connection.close()

def list_projects():
    connection = get_connection
    try:
        connection.row_factory = sqlite3.Row
        return connection.execute(
            "SELECT id, domain FROM projects ORDER BY id DESC"
        ).fetchall()
    finally:
        connection.close()

def get_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection

if __name__ == "__main__":
    create_projects_table()
    create_business_rules_table()
    print(f"Projects table ready in {DATABASE_PATH}")    