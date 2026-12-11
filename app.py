from flask import Flask, render_template, request, abort, redirect, url_for
from database import get_project, save_project, create_projects_table, list_projects, get_business_rules, get_clarification_questions, save_clarification_answer, update_business_rules
import json
from openai import OpenAI
from prompts import build_rule_refinement_prompt

app = Flask(__name__)

PROJECT_FIELDS = {
    "domain": "Domain",
    "primary_entity" : "Primary entity focus",
    "constraint_rule" : "Constraint / rule",
    "advanced_feature" : "Advanced feature",
    "access_control" : "Security / access control",
    "reporting" : "Reporting requirement",
    "common_tasks" : "Common tasks",
}

def request_refined_rules(prompt):
    client = OpenAI()
    response = client.responses.create(
        model = "gpt-5.4-mini",
        input = prompt,
        text={"format": {"type": "json_object"}},
        store = False,
    )
    return json.loads(response.output_text)


@app.get("/")
def home():
    projects = list_projects()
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
        project_id = project_id,
        rules = get_business_rules(project_id),
        questions = get_clarification_questions(project_id),
    )

@app.post("/projects/<int:project_id>/refine")
def refine_project_rules(project_id):
    project = get_project(project_id)
    if project is None:
        abort(404)

    rules = [
        dict(rule) for rule in get_business_rules(project_id)
        if rule["rule_code"] != "SAMPLE-01"
    ]
    questions = get_clarification_questions(project_id)

    if not rules:
        abort(400, description="Generate business rules for this project first.")
    if any(not (q["answer"] or "").strip() for q in questions):
        abort(400, description="Save an answer to each clarification question first.")

    prompt = build_rule_refinement_prompt(project, PROJECT_FIELDS, rules, questions)
    result = request_refined_rules(prompt)

    if result.get("questions") != []:
        abort(422, description="Refinement returned unresolved questions. The rules were not saved.")

    refined_rules = result.get("rules")
    if not isinstance(refined_rules, list):
        abort(422, description="The refinement response is missing its list of rules.")

    expected_codes = sorted(rule["rule_code"] for rule in rules)
    returned_codes = [rule.get("rule_code") for rule in refined_rules if isinstance(rule, dict)]
    if len(returned_codes) != len(refined_rules) or sorted(
        code for code in returned_codes if isinstance(code, str)
    ) != expected_codes or len(returned_codes) != len(expected_codes):
        abort(422, description="The returned rule codes do not match the project's saved rules.")

    update_business_rules(project_id, refined_rules)
    return redirect(url_for("view_project", project_id=project_id), code=303)

@app.post("/projects/<int:project_id>/questions/<int:question_number>/answer")
def answer_question(project_id, question_number):
    answer = request.form.get("answer", "").strip()
    if not answer:
        abort(400, description = "Please enter an answer.")

    if save_clarification_answer(project_id, question_number, answer) == 0:
        abort(400, description = "Question not found.")

    return redirect(url_for("view_project", project_id=project_id), code = 303)