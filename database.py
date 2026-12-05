import sqlite3
from pathlib import Path

DATABASE_PATH = Path(__file__).with_name("projects.db")

def create_projects_table():
    connection = sqlite3.connect(DATABASE_PATH)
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

if __name__ == "__main__":
    create_projects_table()
    print(f"Projects table ready in {DATABASE_PATH}")    