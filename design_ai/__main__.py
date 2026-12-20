import argparse
import json
from pathlib import Path
from .schema import Design
from .example import example
from .preview import view
from .generate import generate

def main():
    parser = argparse.ArgumentParser(description="Project 17 design preview")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--demo",action="store_true")
    group.add_argument("--check",type=int,metavar="PROJECT")
    group.add_argument("--live",type=int,metavar="PROJECT")
    parser.add_argument("--out",type=Path,default=Path("instance/design_previews"))
    args = parser.parse_args()
    if args.demo:
        payload, design = example()
        label, stem = "Offline example", "demo"
    else:
        from design_service import prepare_design_input
        pid = args.check if args.check is not None else args.live
        payload = prepare_design_input(pid)
        print("Project",pid,"•",len(payload["business_rules"]),"rules •",len(payload["clarifications"]),"answers")
        if args.check is not None:
            print("Ready. No API request was made.")
            return
        from datetime import datetime
        label = f"AI draft for project {pid}"
        stem = f"project-{pid}-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        args.out.mkdir(parents=True,exist_ok=True)
        design = generate(payload)
        if prepare_design_input(pid) != payload:
            raise ValueError("Inputs changed during generation. Discarded stale draft.")
    args.out.mkdir(parents=True,exist_ok=True)
    base = args.out / stem
    base.with_suffix(".json").write_text(design.model_dump_json(indent=2),encoding="utf-8")
    html = base.with_suffix(".html")
    html.write_text(view(design,label),encoding="utf-8")
    print("Review:",html.resolve())

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        from pydantic import ValidationError
        if isinstance(exc,ValidationError):
            msg = exc.errors(include_input=False)[0]
            print("Invalid design:",msg["loc"],msg["msg"])
        elif isinstance(exc,(ValueError,ImportError)) or type(exc).__name__=="DesignNotReadyError":
            print(str(exc))
        else:
            print(type(exc).__name__, "• Check configuration, model access, network and local files.")
        raise SystemExit(1)
