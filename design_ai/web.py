"""Flask endpoints for the local project designer."""
import system_analysis as sa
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

from .review import reviewed,load_version,trace,classify
from .sql import compile_sql,library
from .export import bundle,prompt_text
from .normalization import lesson
from .diagram import diagram, drawio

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
    scope = os.getenv("FORMA_PROJECT","").strip()
    if scope and (not scope.isascii() or not scope.isdigit() or len(scope)>16 or int(scope)<1):
        raise SystemExit("FORMA_PROJECT must be a positive project number. Clear it to show all projects.")
    app.config["FOCUS"] = int(scope) if scope else None
    guard, busy = Lock(), set()
    @app.before_request
    def check_request():
        focus = app.config["FOCUS"]
        if focus is not None:
            if request.endpoint in ("review_project","create_project"):
                abort(404)
            if (request.view_args or {}).get("project_id",focus) != focus:
                abort(404)
        if request.method != "POST":
            return
        token = session.get("csrf")
        if not token or not secrets.compare_digest(token.encode(),request.form.get("_csrf","").encode()):
            abort(400,description="Form expired. Refresh the page and try again.")
        if request.endpoint in {"generate_project_rules","refine_project_rules","create_design","edit_brief","analysis"}:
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
        return {"focus":app.config["FOCUS"], "csrf":session.setdefault("csrf", secrets.token_urlsafe(24))}

    @app.errorhandler(OpenAIError)
    def api_error(error):
        app.logger.warning("Generation service failed: %s", type(error).__name__)
        return render_template("error.html",code=502,message="Generation is temporarily unavailable. Your saved work is unchanged. Please try again later."),502

    @app.errorhandler(HTTPException)
    def page_error(error):
        return render_template("error.html",code=error.code,message=error.description),error.code

    @app.post("/projects/<int:project_id>/designs")
    def create_design(project_id):
        try:
            payload = prepare_design_input(project_id)
            proposal = generate(payload)
            did = storage.save(project_id,payload,proposal)
        except (DesignNotReadyError, storage.StaleDesign) as exc:
            abort(409,description=str(exc))
        except ValidationError as exc:
            app.logger.warning("Invalid proposal at %s",exc.errors(include_input=False)[0]["loc"])
            abort(422,description="The proposed design is incomplete. Please try generating again.")
        except ValueError as exc:
            app.logger.warning("Design rejected: %s",exc)
            reason = "A table reference could not be matched to a single relationship." if any(x in str(exc).lower() for x in ("endpoint","relationship","junction","many side")) else "The proposed design failed a consistency check."
            abort(422,description=reason+" Your saved work is unchanged. Return to the project to generate a new design.")
        except sqlite3.Error as exc:
            app.logger.exception("Design save failed")
            abort(409,description="Could not save this version. Your previous versions are unchanged.")
        return redirect(url_for("show_design",project_id=project_id,design_id=did),303)

    @app.get("/projects/<int:project_id>/designs/<int:design_id>")
    def show_design(project_id,design_id):
        row = storage.load(project_id,design_id)
        if not row:
            abort(404)
        original = json.loads(row["input_json"])
        try:
            current=prepare_design_input(project_id)
            def comparable(data):
                return {**data,**{key:[{k:v for k,v in record.items() if v is not None} for record in data[key]]
                       for key in ("business_rules","clarifications")}}
            changed = comparable(current) != comparable(original)
            if original.get("reconstructed"): changed=False
        except DesignNotReadyError:
            changed = True
        try:
            d,corrections=reviewed(load_version(row))
        except ValueError:
            return render_template("legacy.html",raw=row["design_json"],project_id=project_id,design_id=design_id)
        links=json.loads(row["rule_links"])
        coverage=trace(d,original,links)
        try:
            sql,warnings=compile_sql(d, original)
        except ValueError as error:
            sql,warnings='',["Review the SQL identifiers before exporting. "+str(error)]
        view = request.args.get("view","design")
        ctx = dict(design=d.model_dump(), project_id=project_id,design_id=design_id,
                   history=storage.versions(project_id), version=row["version"],changed=changed,original=original,view=view,coverage=coverage,
                   sql=sql,full_sql=library(d),schema_version=row["schema_version"],
                   notes=json.loads(row["audit"])+corrections+warnings,corrections=corrections,
                   rules_list=[classify(r) for r in original["business_rules"]])
        ctx.update(analysis=original.get("analysis") or sa.draft(original["project"],True),
                   reconstructed_analysis=not original.get("analysis"), sequence=sa.sequence)
        if view=="analysis":
            return render_template("analysis.html",**ctx)
        if view in ("normalize","diagram","sql","report"):
            session["seen_"+str(design_id)]=sorted(set(session.get("seen_"+str(design_id),[]))|{view})
        if view in ("brief","rules","questions","compare"):
            if view=="compare":
                choices=[r["design_id"] for r in ctx["history"] if r["design_id"]!=design_id]
                if not choices:
                    abort(404)
                other_id=request.args.get("other", choices[0], type=int)
                if other_id not in choices:
                    abort(404)
                other=storage.load(project_id,other_id)
                before=json.loads(other["input_json"])
                previous=json.loads(other["design_json"])
                def answers(data):
                    return {r["question_number"]:r for r in data["clarifications"]}
                def tables(data):
                    return {e["name"]:{a["name"] for a in e["attributes"]} for e in data["entities"]}
                def links(data):
                    return {f["child"]+"."+",".join(f["child_columns"])+" → "+f["parent"] for f in data["foreign_keys"]}
                a,b=answers(before),answers(original)
                old,new=tables(previous),tables(json.loads(row["design_json"]))
                ctx.update(other=other,other_id=other_id,
                    pairs=[(n,a.get(n),b.get(n)) for n in sorted(a.keys()|b.keys())],
                    changes=[("Tables",old.keys(),new.keys()),("Foreign key paths",links(previous),links(json.loads(row["design_json"])))]
                        +[(name+" columns",old[name],new[name]) for name in sorted(old.keys()&new.keys()) if old[name]!=new[name]])
            return render_template("snapshot.html",**ctx)
        if view=="sql":
            return render_template("sql.html",**ctx)
        if view=="script":
            return Response(sql,mimetype="text/plain",headers={"Content-Disposition":"attachment; filename=forma.sql"})
        if view in ("report","bundle"):
            ctx.update(prompts=prompt_text(original),lessons=[lesson(d,e.name,1) for e in d.entities])
            html=render_template("report.html",**ctx)
            if view=="report": return html
            return Response(bundle(ctx,d,row,html),mimetype="application/zip",headers={
                "Content-Disposition":f"attachment; filename=Forma-{project_id}-v{row['version']}.zip"})
        if view=="normalize":
            default = max(d.entities,key=lambda e:sum(f.child==e.name for f in d.foreign_keys))
            name = request.args.get("table",default.name)
            level = request.args.get("level",0,type=int)
            if name not in {e.name for e in d.entities} or level not in range(4):
                abort(404)
            return render_template("normalize.html",lesson=lesson(d,name,level),level=level,**ctx)
        if view in ("diagram","drawio"):
            mode = request.args.get("mode","logical")
            graph = diagram(d,original,mode=="physical")
            if view=="drawio":
                return Response(drawio(graph),mimetype="application/xml",headers={
                    "Content-Disposition":f"attachment; filename=project-{project_id}-design-{design_id}.drawio"})
            return render_template("diagram.html",graph=graph,mode=mode,**ctx)
        if view!="design":
            abort(404)
        return render_template("design.html",**ctx)

    @app.get("/projects/<int:project_id>/designs/<int:design_id>/json")
    def export_design(project_id,design_id):
        row = storage.load(project_id,design_id)
        if not row:
            abort(404)
        return Response(row["design_json"],mimetype="application/json",headers={
            "Content-Disposition":f"attachment; filename=project-{project_id}-v{row['version']}.json"})
