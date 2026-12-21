"""Build a source-only archive for the current Forma release. Review before sharing."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from datetime import datetime

ROOT=Path(__file__).resolve().parent
FILES="""system_analysis.py test_analysis.py templates/analysis.html templates/analysis_print.html app.py database.py prompts.py design_service.py requirements.txt README.md design_ai/README.md test_integration.py
design_ai/sql.py design_ai/export.py design_ai/review.py templates/snapshot.html templates/edit.html templates/brief_form.html templates/rules.html templates/matrix.html templates/coverage.html templates/legacy.html templates/sql.html templates/report.html design_ai/diagram.py design_ai/normalization.py templates/diagram.html templates/normalize.html templates/steps.html static/forma.css templates/base.html templates/index.html templates/review.html templates/design.html templates/error.html
design_ai/__init__.py design_ai/example.py design_ai/generate.py design_ai/preview.py design_ai/schema.py
design_ai/storage.py design_ai/test_design.py design_ai/validation.py design_ai/web.py design_ai/__main__.py
package_source.py""".split()

if __name__=="__main__":
    target=ROOT.parent / ("Forma-source-"+datetime.now().strftime("%Y%m%d-%H%M%S")+".zip")
    for name in FILES:
        f=ROOT/name
        if not f.is_file() or f.resolve()!=f:
            raise SystemExit(f"Missing or redirected file: {name}")
    with ZipFile(target,"x",compression=ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(ROOT/name,name)
        archive.writestr(".gitignore",".env\n.env.*\n.venv/\n__pycache__/\n*.pyc\n*.db*\ninstance/\n")
    print("Source archive:",target)
