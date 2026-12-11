from flask import Flask, render_template, request, abort, redirect, url_for
from database import get_project, save_project, create_projects_table, list_projects, get_business_rules, get_clarification_questions, save_clarification_answer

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

@app.post("/projects/<int:project_id>/questions/<int:question_number>/answer")
def answer_question(project_id, question_number):
    answer = request.form.get("answer", "").strip()
    if not answer:
        abort(400, description = "Please enter an answer.")

    if save_clarification_answer(project_id, question_number, answer) == 0:
        abort(400, description = "Question not found.")

    return redirect(url_for("view_project", project_id=project_id), code = 303)