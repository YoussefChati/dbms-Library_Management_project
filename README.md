# Forma · Database Design Studio

Forma is a Flask application that turns project requirements into a PostgreSQL design you can inspect, revise and export. Change a business rule, generate another version and compare the two designs without losing the original.

**Python · Flask · SQLite · PostgreSQL · Pydantic · OpenAI**

![Forma workspace showing a library project with two saved designs and shortcuts to the schema, normalization, ER diagram, SQL and export](docs/screenshots/workspace.png)

## How a business rule changes the schema

A library has three copies of the same book. Can two members borrow it at the same time?

They can borrow different copies. To enforce this, the design separates a title in `books` from its physical inventory in `copies`. Each loan references a specific copy. A partial unique index prevents two active loans for that copy while keeping its borrowing history.

```sql
CREATE UNIQUE INDEX borrowings_one_active_copy_uk
ON borrowings (copy_id)
WHERE returned_at IS NULL;
```

![Physical Crow’s Foot diagram with seven library tables and a relationship inspector showing how each loan references a member](docs/screenshots/erd.png)

What if the library has one copy per title and tracks one author per book? In the second sample design, loans reference books directly and each book stores an author key. That removes two tables. The comparison view shows which answers changed.

<details>
<summary>Compare the two library designs</summary>

![Saved clarification answers for two versions with changes in authorship and copy tracking](docs/screenshots/compare.png)

</details>

## From requirements to SQL

| Stage | What you can do |
| --- | --- |
| Requirements | Describe the domain, primary entity, constraints, advanced feature, access policy, reporting needs and common tasks. |
| Analysis | Review and edit stakeholders, features and use cases before generating rules. |
| Business rules | Inspect explicit, inferred and clarified rules and their sources. |
| Clarification | Resolve ambiguous requirements and refine the rules. |
| Schema | Review tables, keys, relationships, constraints, indexes, operations and permissions. |
| Normalization | Explore 0NF through 3NF using sample records and dependencies derived from the proposed design. |
| ER diagram | Inspect cardinality and optionality in logical and physical Crow’s Foot views. |
| SQL | Inspect PostgreSQL statements and review notes before running anything. |
| Export | Download SQL, draw.io diagrams, JSON snapshots, PlantUML sources and a printable report. |

<details>
<summary>See the stakeholder analysis</summary>

![Administrator, volunteer and member profiles in the editable analysis step](docs/screenshots/analysis.png)

</details>

## Run locally

Use Python 3.12 or 3.13. From the repository root in Windows PowerShell, run

```powershell
py -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -m flask --app app:app run
```

Open [localhost:5000](http://127.0.0.1:5000/). A fresh installation starts with an empty workspace. Create a project to explore the editable analysis. The screenshots use sample library records.

For live generation, set `OPENAI_API_KEY` in your environment before starting Flask. Rule extraction, refinement and new designs send project data to OpenAI and may incur charges. Use synthetic examples and keep credentials and local databases out of Git.

### Tests

Stop Flask with Ctrl+C and run the test suite in the same terminal.

```powershell
& $py -m unittest -q
```

## Implementation

- [System analysis](system_analysis.py) builds editable drafts from the brief. The library template includes proposed use cases. Other domains start with a general outline.
- [Rule prompts](prompts.py) and [Flask routes](app.py) combine the brief, analysis and clarification answers.
- [Schema models](design_ai/schema.py) check response structure. [Validation](design_ai/validation.py) checks key references, compatible types, relationship consistency and permissions.
- [Storage](design_ai/storage.py) saves each version and its inputs in a SQLite transaction. Reading a saved design and exporting it work locally.
- [SQL generation](design_ai/sql.py) compiles supported PostgreSQL statements. Forma leaves execution to the user. Specialized transactions, triggers and reports depend on the schema and require review.

Forma is a single-user local application. It has no authentication or tenant isolation. Keep it on localhost.

## Project background

Developed by **Youssef Chati** for Database Management Systems at Beykoz University. The assigned case study was Project 17, Library Management. AI tools assisted with development and testing.
