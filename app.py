from flask import Flask, render_template, request, abort, redirect, url_for
from database import get_project, save_project, create_projects_table, list_projects, get_business_rules, get_clarification_questions, save_clarification_answer, update_business_rules, save_initial_analysis, get_clarification_options, build_clarification_fingerprint, StaleClarificationError
import json
from design_ai.review import classify
from flask import flash
from contextlib import closing
from openai import OpenAI
from prompts import build_rule_refinement_prompt, build_business_rules_prompt, rules_format
import re

import os
import database
import system_analysis as sa
from design_ai.web import install, review_data

app = Flask(__name__)
database.init_db()
install(app)

PROJECT_FIELDS = {
    "domain": "Domain",
    "primary_entity" : "Primary entity focus",
    "constraint_rule" : "Constraint / rule",
    "advanced_feature" : "Advanced feature",
    "access_control" : "Security / access control",
    "reporting" : "Reporting requirement",
    "common_tasks" : "Common tasks",
}

def request_rules(prompt):
    if not os.getenv("OPENAI_API_KEY"):
        abort(503,description="Generation is unavailable. Please check the server configuration.")
    client = OpenAI(timeout=100, max_retries=0)
    response = client.responses.create(
        model=os.getenv("OPENAI_RULE_MODEL","gpt-5.4-mini"),
        input = prompt,
        text={"format": rules_format()},
        store = False,
    )
    if response.status != "completed":
        abort(422, description="The rule analysis was interrupted. No changes saved.")
    try:
        return json.loads(response.output_text)
    except (ValueError, TypeError):
        abort(422, description="The model returned incomplete rules. No changes saved.")


@app.get("/")
def home():
    focus = app.config["FOCUS"]
    projects = [p for p in list_projects() if (p["id"] == focus if focus else bool(p["archived"]) == (request.args.get("archive")=="1"))]
    return render_template("index.html", fields = PROJECT_FIELDS, projects = projects,)

@app.post("/review")
def review_project():
    answers = {}
    for key in PROJECT_FIELDS:
        answers[key] = request.form.get(key, "").strip()

    return render_template("review.html", fields = PROJECT_FIELDS, answers = answers)

@app.post("/projects")
def create_project():
    answers = {}
    for key in PROJECT_FIELDS:
        answers[key]= request.form.get(key, "").strip()

    if not all(answers.values()):
        abort(400, description ="Please complete all seven project fields.")

    project_id = save_project(answers)
    return redirect(url_for("view_project", project_id = project_id), code = 303)

@app.get("/projects/<int:project_id>")
def view_project(project_id):
    project = get_project(project_id)
    if project is None:
        abort(404, description = f"Project with ID {project_id} not found")

    return render_template(
        "review.html",
        fields = PROJECT_FIELDS,
        answers = project,
        analysis_state=sa.read(project_id),
        project_id = project_id,
        rules = [classify(r) for r in get_business_rules(project_id) if r["rule_code"].upper()!="SAMPLE-01"],
        questions = get_clarification_questions(project_id),
        options = get_clarification_options(project_id),
        **review_data(project_id),
    )

def validate_clarification_questions(
    new_questions, existing_questions=()
):
    seen_questions = {
        " ".join(q["question"].split()).casefold().rstrip("?.!")
        for q in existing_questions
    }

    for question in new_questions:

        if not isinstance(question, dict):
            abort(422, description="Invalid clarification question.")

        for field in ("question", "why_it_matters"):

            if not isinstance(question.get(field), str) or not question[field].strip():
                abort(422, description=f"Invalid question field: {field}")

        normalized_question = (
            " ".join(question["question"].split())
            .casefold()
            .rstrip("?.!")
        )

        if not normalized_question:
            abort(422, description="Empty clarification question.")

        if normalized_question in seen_questions:
            abort(422, description="Duplicate clarification question.")

        seen_questions.add(normalized_question)

        options = question.get("options")

        if not isinstance(options, list) or not 2 <= len(options) <= 4:
            abort(422, description="Each question must have 2 to 4 options.")

        if any(not isinstance(option, str) or not option.strip()
               for option in options):
            abort(422, description="Invalid clarification option.")

        normalized_options = {
            " ".join(option.split()).casefold()
            for option in options
        }

        if len(normalized_options) != len(options):
            abort(422, description="Duplicate clarification options.")

@app.post("/projects/<int:project_id>/generate")
def generate_project_rules(project_id):
    project = get_project(project_id)

    if project is None:
        abort(404)

    rules = get_business_rules(project_id)
    questions = get_clarification_questions(project_id)

    if any(r["rule_code"].upper()!="SAMPLE-01" for r in rules) or questions:
        abort(409, description="This project already has an analysis.")

    # Generate the AI prompt and request the analysis
    prompt = build_business_rules_prompt(project, PROJECT_FIELDS)
    body, rev, applied = sa.read(project_id)
    analysis_state = (body or sa.draft(project), rev, applied)
    result = request_rules(prompt + sa.supplement(analysis_state[0]))

    if not isinstance(result, dict):
        abort(422, description="Invalid AI response.")

    generated_rules = result.get("rules")
    generated_questions = result.get("questions")

    if not isinstance(generated_rules, list) or not generated_rules:
        abort(422, description="No valid business rules were generated.")

    if not isinstance(generated_questions, list):
        abort(422, description="Invalid clarification questions.")

    # Required fields for every business rule
    required_fields = (
        "rule_code",
        "rule_type",
        "statement",
        "source",
        "source_detail",
        "affected_components",
        "rationale",
        "design_effect",
        "implementation",
    )

    codes = set()

    # Validate generated business rules
    for rule in generated_rules:

        if not isinstance(rule, dict):
            abort(422, description="Invalid business rule.")

        # Convert affected_components from a list to a string if necessary
        components = rule.get("affected_components")

        if isinstance(components, list):
            if all(isinstance(item, str) and item.strip()
                   for item in components):
                rule["affected_components"] = ", ".join(
                    item.strip() for item in components
                )

        # Validate all required fields
        for field in required_fields:

            if not isinstance(rule.get(field), str) or not rule[field].strip():


                abort(422, description=f"Invalid rule field: {field}")

        normalize_rule(rule)
        # Prevent duplicate rule codes
        if rule["rule_code"] in codes:
            abort(422, description="Duplicate rule codes.")

        codes.add(rule["rule_code"])

    # Validate clarification questions
    validate_clarification_questions(generated_questions)
    related(generated_questions,codes)

    # Save rules, questions and options
    try:
        save_initial_analysis(
            project_id,
            generated_rules,
            generated_questions, analysis_state=analysis_state
        )

    except (ValueError, database.StaleClarificationError) as error:
        abort(409, description=str(error))

    # Redirect to the saved project
    return redirect(
        url_for("view_project", project_id=project_id, _anchor="rules"),
        code=303
    )


@app.post("/projects/<int:project_id>/refine")
def refine_project_rules(project_id):

    # Retrieve the project
    project = get_project(project_id)

    if project is None:
        abort(404)

    # Retrieve existing business rules and clarification questions
    rules = [
        dict(rule) for rule in get_business_rules(project_id)
        if rule["rule_code"] != "SAMPLE-01"
    ]

    questions = get_clarification_questions(project_id)

    # Check that the project is ready for refinement
    if not rules:
        abort(400, description="Generate business rules for this project first.")

    if any(not (q["answer"] or "").strip() for q in questions):
        abort(400, description="Save an answer to each clarification question first.")

    # Capture the clarification inputs used for refinement
    expected_fingerprint = build_clarification_fingerprint(
        questions
    )
    
    # Build the refinement prompt and send it to the AI
    prompt = build_rule_refinement_prompt(
        project, PROJECT_FIELDS, rules, questions
    )

    body, rev, applied = sa.read(project_id)
    analysis_state = (body or sa.draft(project), rev, applied)
    result = request_rules(prompt + sa.supplement(analysis_state[0]))

    # Validate the AI response
    if not isinstance(result, dict):
        abort(422, description="Invalid AI response.")

    new_questions = result.get("questions")

    if not isinstance(new_questions, list):
        abort(422, description="Invalid clarification questions.")

    refined_rules = result.get("rules")

    if not isinstance(refined_rules, list) or not refined_rules:
        abort(422, description="No valid refined rules were returned.")

    # Define the required fields for each business rule
    required_fields = (
        "rule_code",
        "rule_type",
        "statement",
        "source",
        "source_detail",
        "affected_components",
        "rationale",
        "design_effect",
        "implementation",
    )

    # Prepare sets for validation
    expected_codes = {rule["rule_code"].upper() for rule in rules}
    returned_codes = set()

    answered_questions = {
        q["question_number"] for q in questions
        if (q["answer"] or "").strip()
    }

    # Validate each refined rule
    for rule in refined_rules:

        if not isinstance(rule, dict):
            abort(422, description="Invalid business rule.")

        components = rule.get("affected_components")

        if isinstance(components, list):
            if all(isinstance(item, str) and item.strip()
                   for item in components):
                rule["affected_components"] = ", ".join(
                    item.strip() for item in components
                )

        for field in required_fields:
            if not isinstance(rule.get(field), str) or not rule[field].strip():
                abort(422, description=f"Invalid rule field: {field}")

        normalize_rule(rule)
        code = rule["rule_code"]

        normalize_rule(rule)
        # Prevent duplicate rule codes
        if code in returned_codes:
            abort(422, description="Duplicate rule code.")

        # Validate newly introduced business rules
        if code not in expected_codes:

            if not re.fullmatch(r"BR-\d{2,}", code):
                abort(422, description="Invalid new rule code.")

            if rule["source"].strip().lower() != "user clarification":
                abort(422, description="New rules must come from user clarifications.")

            references = re.findall(
                r"\bQ(\d+)\b", rule["source_detail"]
            )

            if not references or any(
                int(n) not in answered_questions for n in references
            ):
                abort(422, description="Invalid clarification reference.")

        returned_codes.add(code)

    # Prevent existing rules from being removed
    missing_codes = expected_codes - returned_codes

    if missing_codes:
        abort(422, description="Some existing business rules are missing.")

    # Validate additional clarification questions
    validate_clarification_questions(new_questions, questions)
    related(new_questions,returned_codes)

    try:
        update_business_rules(
            project_id,
            refined_rules,
            new_questions,
            analysis_state=analysis_state, expected_fingerprint=expected_fingerprint
        )

    except StaleClarificationError:
        abort(
            409,
            description=(
                "Your analysis or clarification answers changed while "
                "the business rules were being refined. "
                "Please review your answers and refine again."
            )
        )

    # Redirect to the updated project page
    return redirect(
        url_for("view_project", project_id=project_id, _anchor="rules"),
        code=303
    )


@app.post("/projects/<int:project_id>/questions/<int:question_number>/answer")
def answer_question(project_id, question_number):
    choice = request.form.get("choice", "custom")

    if choice == "custom":
        answer = request.form.get("answer", "").strip()

    else:
        options = get_clarification_options(project_id)
        suggestions = options.get(question_number, [])

        answer = None

        for option in suggestions:
            if str(option["option_number"]) == choice:
                answer = option["option_text"]
                break

        if answer is None:
            abort(400, description="Invalid clarification option.")

    if not answer:
        abort(400, description="Please provide an answer.")

    updated = save_clarification_answer(
        project_id,
        question_number,
        answer
    )

    if updated == 0:
        abort(404, description="Question not found.")

    flash("Answer saved")
    return redirect(
        url_for("view_project", project_id=project_id, _anchor="questions"),
        code=303
    )

def normalize_rule(rule):
    try:
        rule.update(classify(rule, True))
    except ValueError as exc:
        abort(422,description=str(exc))

def related(questions,codes):
    for q in questions:
        value=q.get('related_br')
        if value is None and len(codes)==1: value=next(iter(codes))
        if not isinstance(value,str) or value.strip().upper() not in codes:
            abort(422,description="Question refers to an unknown rule.")
        q['related_br']=value.strip().upper()

@app.post('/projects/<int:project_id>/manage')
def manage(project_id):
    if app.config["FOCUS"] is not None: abort(403)
    project=get_project(project_id)
    if not project: abort(404)
    action=request.form.get("action")
    if action=="duplicate":
        return redirect(url_for("view_project",project_id=save_project(dict(project))),303)
    if action not in ("archive","restore"): abort(400)
    with closing(database.get_connection()) as db,db:
        db.execute("UPDATE projects SET archived=? WHERE id=?",(int(action=="archive"),project_id))
    return redirect("/",303)

@app.route("/projects/<int:project_id>/edit", methods=["GET","POST"])
def edit_brief(project_id):
    if app.config["FOCUS"] is not None:
        abort(403)
    project=get_project(project_id)
    if project is None:
        abort(404)
    with closing(database.get_connection()) as db, db:
        if request.method=="POST":
            db.execute("BEGIN IMMEDIATE")
        derived=any(db.execute(f"SELECT 1 FROM {table} WHERE project_id=? LIMIT 1",(project_id,)).fetchone()
                    for table in ("business_rules","clarification_questions","database_designs","project_analysis"))
        if request.method=="GET":
            return render_template("edit.html",fields=PROJECT_FIELDS,answers=project,editing=project_id,derived=derived)
        if derived:
            abort(409, description="This project already has analysis. Reopen the editor to make a separate project.")
        values=[request.form.get(k,"").strip() for k in PROJECT_FIELDS]
        if not all(values):
            abort(400,description="Complete all seven requirements.")
        db.execute("DELETE FROM project_analysis WHERE project_id=?", (project_id,))
        db.execute("UPDATE projects SET "+", ".join(k+"=?" for k in PROJECT_FIELDS)+" WHERE id=?",(*values,project_id))
    flash("Requirements saved.")
    return redirect(url_for("view_project",project_id=project_id),303)

@app.route('/projects/<int:project_id>/analysis',methods=['GET','POST'])
def analysis(project_id):
    project=get_project(project_id)
    if not project: abort(404)
    body,rev,applied=sa.read(project_id)
    if request.method=='POST':
        try:
            new=json.loads(request.form.get('body',''))
            sa.validate(new)
        except (ValueError,TypeError,AttributeError,KeyError,RecursionError) as exc:
            abort(400,description='Invalid analysis. '+str(exc)[:140])
        with closing(database.get_connection()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            latest=sa.read(project_id,db)
            if latest[1]!=request.form.get('revision',type=int) or latest[1]!=rev:
                abort(409,description='Analysis changed. Reload before editing.')
            if new!=body:
                db.execute('INSERT OR REPLACE INTO project_analysis VALUES(?,?,?,?)',
                           (project_id,json.dumps(new,ensure_ascii=False),rev+1,latest[2]))
        tab=request.args.get('stay')
        if tab in ('','overview','actors','cases'):
            flash('Saved locally.')
            return redirect(url_for('analysis',project_id=project_id,_anchor=tab or 'overview'),303)
        flash('Analysis saved. Use Generate initial rules or Refine rules to apply it.')
        return redirect(url_for('view_project',project_id=project_id,_anchor='rules'),303)
    return render_template('analysis.html',project_id=project_id,view='analysis',
        analysis_state=(body,rev,applied),analysis=body or sa.draft(project),
        sequence=sa.sequence,rules=get_business_rules(project_id),**review_data(project_id))
