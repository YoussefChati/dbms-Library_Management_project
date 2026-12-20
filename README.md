# Forma • Database design studio

Forma turns a seven-field project brief into reviewable PostgreSQL design proposals. The local Flask app stores project definitions, rules, clarification options and answers, and versioned designs in SQLite. The application connects to OpenAI for extraction, refinement and new design generation only. Reading a saved version, normalizing, plotting and exporting it are local operations.

## Running locally

From the source folder in Windows PowerShell, use Python 3.12 or 3.13.

```powershell
py -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -m unittest design_ai.test_design test_integration
& $py -m flask --app app:app run
```

Open http://127.0.0.1:5000/ in a current browser. An empty workspace is expected on a clean installation. Startup creates tables and adds missing columns. Keep the service on localhost. It is a single-user classroom tool. No authentication or multi-tenant isolation is provided.

Set OPENAI_API_KEY in the local environment or an untracked .env file before making live requests. Only supply data you are permitted to send to the provider. Optional overrides are OPENAI_RULE_MODEL, OPENAI_DESIGN_MODEL and FLASK_SECRET_KEY. Both models default to gpt-5.4-mini. New generation can consume credits. There are no automatic retries.

## Workflow

1. Create a project with domain, primary entity, constraint, advanced feature, access, reporting and tasks.
2. Generate and inspect rules. S, O, T and Y mean structural, operational, derivational and authorization. E, R, A and C mean entity, relationship, attribute and constraint. Asterisks identify suggested classifications for older records.
3. Answer each question. Refine after updates. Additional questions repeat this cycle.
4. Generate a schema or open a version. Use Versions to regenerate after changes. Current edits leave the saved snapshots intact. Check traceability and read the proposed explanations before accepting design decisions.
5. Normalize displays a possible reconstruction with synthetic examples, using declared keys, atomic fields and dependencies from mandatory lookups. Review any additional dependencies implied by business policy.
6. Inspect both diagrams. The logical view can collapse a pure bridge. Drag positions are local to the browser. Draw.io downloads use the initial arrangement.
7. Review SQL, including warnings. The application does not execute it.
8. Export all saves original and reviewed design JSON, inputs, traceability, prompts, diagrams, operation sequence sources, an HTML report and SQL. Print the report to PDF. AI assistance was used for implementation and testing. Current prompt templates with snapshot inputs are distinct from historical request logs.

## Local data and compatibility

Set `$env:FORMA_PROJECT = "8"` before launching to limit the workspace to an existing project. Use `Remove-Item Env:FORMA_PROJECT -ErrorAction SilentlyContinue` and restart to restore the full workspace. This is a presentation filter and permits edits. Archive and duplicate-brief controls appear in normal mode.

The installer supplied separately backs up replacement files and projects.db in a sibling folder, then updates code including prompts.py. Stop Flask first. To restore, stop Flask and copy the backup over the project. Restoring a database discards changes after the backup. Keep databases, backup folders, exports and secrets out of source control. Run `python package_source.py` for a source-only ZIP.

## PostgreSQL verification

The core compiler handles typed columns, keys, referential actions, supported conditions, indexes and role grants. Unsupported expressions produce review notes. The Project 17 extension targets the seven-table library layout with the submitted names. It adds copy-state synchronization, pickup and return checks, sample data, checkout and return transactions, and three reports. Other layouts need their own operational SQL and reporting review. A design proposal is not a guarantee of domain correctness.

Use a fresh disposable PostgreSQL 16 instance with an empty database, a schema creator with CREATEROLE, and unused role names. PostgreSQL roles are cluster-wide. Review the script before running it once with `psql -X -v ON_ERROR_STOP=1 -d your_database -f postgres.sql`. The sample uses explicit IDs. The expected average is 8.00 hours over three fulfilled reservations. The generated NOLOGIN roles must be assigned to actual accounts separately. No real borrowers or personal records are needed.

## Source map

- app.py and prompts.py handle project input, rule extraction and refinement.
- database.py defines SQLite persistence. design_service.py checks readiness and builds the input snapshot.
- design_ai contains the response contract, semantic checks, version storage, normalization, diagrams, SQL and export logic.
- templates and static provide the web interface. test_integration.py uses temporary databases and simulated AI responses.
