"""Flask endpoints for the local project designer."""
import json
import os
import secrets
import sqlite3
from threading import Lock
from flask import abort, g, request, session, redirect, url_for, render_template, Response
from openai import OpenAIError
from pydantic import ValidationError
from werkzeug.exceptions import HTTPException
from design_service import prepare_design_input, DesignNotReadyError
from . import storage
from .generate import generate
from .example import example
from .schema import Design

def review_data(project_id):
    reason = None
    try:
        prepare_design_input(project_id)
    except DesignNotReadyError as exc:
        reason = str(exc)
    return dict(history=storage.versions(project_id), blocked=reason)


def install(app):
    app.secret_key = os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32)
    app.config.update(SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=1024*1024)
    guard, busy = Lock(), set()
    @app.before_request
    def check_request():
        if request.method != "POST":
            return
        token = session.get("csrf")
        if not token or not secrets.compare_digest(token.encode(),request.form.get("_csrf","").encode()):
            abort(400,description="Form expired. Refresh the page and try again.")
        if request.endpoint in {"generate_project_rules","refine_project_rules","create_design"}:
            pid = request.view_args["project_id"]
            with guard:
                if pid in busy:
                    abort(409,description="Generation is already running for this project.")
                busy.add(pid)
                g.busy_project = pid

    @app.teardown_request
    def release(error):
        pid = g.pop("busy_project",None)
        if pid is not None:
            with guard:
                busy.discard(pid)

    @app.context_processor
    def tokens():
        return {"csrf":session.setdefault("csrf", secrets.token_urlsafe(24))}

    @app.errorhandler(OpenAIError)
    def api_error(error):
        return render_template("error.html",code=502,message=f"{type(error).__name__}. Check the API key, model, network and account limits. No automatic retry."),502

    @app.errorhandler(HTTPException)
    def page_error(error):
        return render_template("error.html",code=error.code,message=error.description),error.code

    @app.get("/example")
    def demo():
        _, design = example()
        return render_template("design.html",design=design.model_dump(),project_id=None,version=None)

    @app.post("/projects/<int:project_id>/designs")
    def create_design(project_id):
        try:
            payload = prepare_design_input(project_id)
            proposal = generate(payload)
            did = storage.save(project_id,payload,proposal)
        except (DesignNotReadyError, storage.StaleDesign) as exc:
            abort(409,description=str(exc))
        except ValidationError as exc:
            err = exc.errors(include_input=False)[0]
            abort(422,description=f"Invalid design at {err['loc']}: {err['msg']}")
        except ValueError as exc:
            abort(422,description=str(exc))
        except sqlite3.Error as exc:
            abort(409,description=f"Could not save this version. {exc}")
        return redirect(url_for("show_design",project_id=project_id,design_id=did),303)

    @app.get("/projects/<int:project_id>/designs/<int:design_id>")
    def show_design(project_id,design_id):
        row = storage.load(project_id,design_id)
        if not row:
            abort(404)
        original = json.loads(row["input_json"])
        try:
            changed = prepare_design_input(project_id) != original
        except DesignNotReadyError:
            changed = True
        return render_template("design.html",design=Design.model_validate_json(row["design_json"]).model_dump(),
            project_id=project_id,design_id=design_id,version=row["version"],changed=changed,original=original)

    @app.get("/projects/<int:project_id>/designs/<int:design_id>/json")
    def export_design(project_id,design_id):
        row = storage.load(project_id,design_id)
        if not row:
            abort(404)
        return Response(row["design_json"],mimetype="application/json",headers={
            "Content-Disposition":f"attachment; filename=project-{project_id}-v{row['version']}.json"})
