from flask import Flask, render_template, request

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
    return render_template("index.html", fields = PROJECT_FIELDS)

@app.post("/review")
def review_project():
    answers = {}
    for key in PROJECT_FIELDS:
        answers[key] = request.form.get(key, "").strip()

    return render_template("review.html", fields = PROJECT_FIELDS, answers = answers)


