"""Standalone, offline HTML review. Escape every value received from the model."""
from html import escape

def view(d, label):
    def esc(x):
        return escape(str(x))
    sections = d.model_dump()
    summary = sections.pop("summary")
    def title(key):
        return esc(key.replace("_", " ").title())
    def render(v):
        if isinstance(v, list):
            return "".join("<section>"+render(x)+"</section>" for x in v) or "—"
        if isinstance(v, dict):
            return "<dl>"+"".join(f"<dt>{title(k)}</dt><dd>{render(x)}</dd>" for k,x in v.items() if x is not None)+"</dl>"
        return esc(v)
    nav, body = "", ""
    for key, rows in sections.items():
        nav += f'<a href="#{key}">{title(key)} <b>{len(rows)}</b></a>'
        body += f'<h2 id="{key}">{title(key)} <small>{len(rows)}</small></h2>'
        for row in rows:
            name = row.pop("name")
            body += f'<details><summary>{esc(name)}</summary>{render(row)}</details>'
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Forma · Design review</title>
<style>
*{box-sizing:border-box}body{background:#f7f5ee;color:#252822;margin:0;font:16px/1.55 system-ui}
nav{background:#242723;color:#fff;position:fixed;width:244px;padding:36px 22px;height:100vh;overflow:auto}
strong{font: bold 38px Georgia;display:block;margin:0 10px 40px}i,small{color:#ef8453}
a{display:block;text-decoration:none;color:#eaece4;padding:11px;border-radius:8px}a:hover{background:#41453d}
b{float:right;color:#ffb18a}main{margin-left:244px;padding:50px 6%;max-width:1250px}
h1,h2{font:normal 44px Georgia}h2{font-size:30px;margin:42px 0 14px}small{font:16px system-ui}
label{color:#a83d13;letter-spacing:1px;font-weight:bold;font-size:13px;text-transform:uppercase}
details{border:1px solid #dddcd3;border-radius:10px;margin:9px 0;background:white;padding:15px 21px}
summary{cursor:pointer;font-weight:650}summary::marker{color:#cd5423}dl{display:grid;grid-template-columns: minmax(90px,22%) 1fr;gap:8px}
dt{font-size:13px;color:#636b61}dd{margin:0;min-width:0;overflow-wrap:anywhere}section{border-left:3px solid #eddbcc;padding-left:14px}
@media(max-width:800px){nav{position:static;height:auto;width:auto}main{margin:0;padding:18px}dl{display:block}}
</style><nav><strong>Forma<i>.</i></strong>"""+nav+"</nav><main><label>"+esc(label)+" · PostgreSQL</label><h1>Design review</h1><p>"+esc(summary)+"</p>"+body+"</main></html>"
