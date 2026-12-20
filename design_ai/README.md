# Forma • Phase 3.7 draft generator

Extract the design_ai folder beside design_service.py, database.py and app.py.
Keep the current application files. Run commands from the project root in PowerShell.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m unittest design_ai.test_design
& $py -m design_ai --demo
Start-Process .\instance\design_previews\demo.html
& $py -m design_ai --check 8
```

The demo is a hand-built teaching fixture. The tests and check command make no paid calls.
Use your existing OpenAI SDK with responses.parse and Pydantic 2. If imports or the SDK test fail,
install in your project virtual environment with
`& $py -m pip install -r design_ai/requirements.txt`.
Tested here with Python 3.12, Pydantic 2.13.4 and OpenAI 3.74.1. Use your existing Flask environment.

## Real project

Check 8 reads project 8 via prepare_design_input. If stale, run Refine Rules in the real Flask app.
Answer any new questions and refine again. Never insert a test fingerprint in projects.db.
When ready, run the following once for a paid design request. Make OPENAI_API_KEY available in the
PowerShell environment. Set OPENAI_DESIGN_MODEL if your configured model differs from gpt-5.4-mini.

```powershell
& $py -m design_ai --live 8
```

Each successful call writes a new local JSON draft and an HTML review. Keep instance/design_previews/
out of Git. Reopen the HTML to review it without paying again. A timeout, rejected result, or change
in inputs can still incur a charge. Retry manually only after checking the cause.

## Code walkthrough

- schema.py defines a Pydantic model for each object. Required fields with | None accept explicit null.
  Lists preserve order, so a two-column key can be mapped to database positions 1 and 2.
- generate.py passes a schema and separate project data to the Responses API. Responses with missing
  or incomplete output are rejected. SDK retries are disabled.
- validation.py resolves names against the design, checks key references and types, junctions,
  mappings and rule codes. It deliberately supports a conservative subset of PostgreSQL types.
  Check the actual meaning of each rule, permissions, optionality, reporting logic and SQL expressions
  yourself. In particular check that Volunteers have SELECT only and that the partial unique index
  uses copy_id with return_date IS NULL. The validator cannot infer complete policies from prose.
- __main__.py checks the current inputs before and after the request. It exports a draft only.
  The Flask save route checks the inputs again inside its write transaction and resolves names
  to IDs before inserting normalized rows. No generated SQL is executed.
- Run the offline suite after changes. It does not require database.py or a real API key.
