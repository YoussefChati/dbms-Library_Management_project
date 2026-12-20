# Forma • integrated Phase 3.7

The older Project17-DesignAI.zip is superseded. This folder contains a runnable Flask project.
Use install.py from a separate extracted directory to update an existing project. The installer
replaces app.py, database.py, design_service.py, the listed templates (including index.html),
design_ai modules, test_integration.py, static/forma.css and package documentation. It backs up
all replaced files and makes a consistent SQLite copy next to the project. The existing prompts.py
stays in place. Keep backups private. Stop Flask and close shells before installation.
To restore, stop Flask, copy backed-up files over the installed ones, and use the backed-up
database only if you need to revert data. That would discard later work. Never commit databases,
keys, virtual environments, or generated instance files.

## Windows PowerShell

From the existing project folder, with the extracted folder at Downloads/Project17-Forma:

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py "$HOME\Downloads\Project17-Forma\install.py" .
& $py -m pip install -r requirements-forma.txt
& $py -m unittest design_ai.test_design test_integration
& $py -m flask --app app:app run
```

For a separate empty workspace, extract, enter the folder, run `py -m venv .venv` and use
the commands above without install.py. No projects.db or credentials are included.
Startup adds missing tables and indexes to the existing schema. It does not migrate arbitrary older schemas.

Visit http://127.0.0.1:5000/example for the hand-built offline example.
Open your saved project on the home page. Answer remaining questions and refine until ready.
Generate database design runs a paid request and saves a new version. Reopening a version
or downloading its JSON does not call the API. The CLI --live command still exports files only.
Use the Flask button for normalized storage. OPENAI_API_KEY must be available in the environment
for generation. OPENAI_RULE_MODEL and OPENAI_DESIGN_MODEL default to gpt-5.4-mini.
Local, single-process demo only. Do not expose the app on a public network. Session tokens
expire when the server restarts unless FLASK_SECRET_KEY is set persistently. Refresh old tabs.

## Implementation

design_service.py reads current project inputs. design_ai/schema.py specifies the AI response.
generate.py requests a structured response. validation.py checks references, types and keys.
web.py handles routes and the per-process busy guard. storage.py rechecks the inputs inside
BEGIN IMMEDIATE. It writes normalized rows, rule and answer snapshots and an immutable-by-convention
JSON copy in design_exports in one transaction. Review and JSON downloads use the saved copy.
Existing designs saved without a design_exports record remain in SQLite but have no review link.
An AI design is a proposal. Review unsupported assumptions, permissions, data types, and conditions.
The project stores design metadata. It does not execute model SQL. Normalization stages, rendered
ERDs and executable PostgreSQL scripts are separate work. Tests use temporary SQLite and mocked AI.
