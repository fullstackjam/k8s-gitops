"""Build a portable, printable runbook from the same pages and order as MkDocs."""
from html import escape
from pathlib import Path
import re

import markdown
import yaml

config = yaml.safe_load(Path("mkdocs.yml").read_text())


def pages(entries):
    for entry in entries:
        for title, value in entry.items():
            if isinstance(value, list):
                yield from pages(value)
            else:
                yield title, Path("docs") / value


nav, articles = [], []
for number, (title, page) in enumerate(pages(config["nav"]), start=1):
    key = page.stem
    body = markdown.markdown(page.read_text(), extensions=config["markdown_extensions"] + ["toc"])
    body = body.replace(' id="', f' id="{key}-')
    body = re.sub(r'href="(?:\.\./)?(?:reference/)?([\w-]+)\.md(?:#([\w-]+))?"',
                  lambda m: 'href="#' + m[1] + ('-' + m[2] if m[2] else '') + '"', body)
    nav.append(f'<a href="#{key}">{number:02} · {escape(title)}</a>')
    articles.append(f'<article id="{key}"><small>k8s-gitops / {number:02}</small>{body}</article>')

html = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>k8s-gitops · Rebuild handbook</title>
<style>
*{box-sizing:border-box} body{margin:auto;max-width:1120px;color:#1d3043;font:16px/1.6 system-ui;
padding:32px;display:grid;grid-template-columns:240px minmax(0,1fr);gap:32px}
nav{align-self:start;position:sticky;top:24px}nav a{display:block;padding:6px 0;text-decoration:none}
a,small{color:#00695f}small{font-weight:700;letter-spacing:.12em}article{padding:22px 0 40px;
border-top:2px solid #00695f}h1,h2{line-height:1.2;letter-spacing:-.025em}h1{margin-top:10px}
h2{margin-top:1.7em;font-size:1.32em}code{font-size:.91em;overflow-wrap:anywhere;background:#ebf1f5}
pre{background:#122b3f;color:white;padding:16px;border-radius:8px;white-space:pre-wrap}
pre code{background:none}table{border-collapse:collapse;width:100%;font-size:.94em}
td,th{text-align:left;vertical-align:top;padding:8px;border-bottom:1px solid #c9d4dc}
th{background:#edf4f2}.warning{background:#fff4df;padding:1px 18px;border-left:4px solid #b7550e}
.admonition-title{font-weight:700}tr,pre{break-inside:avoid}
@media(max-width:840px){body{display:block;padding:16px}nav{position:static}table{display:block;overflow:auto}}
@media print{body{display:block;padding:0;font-size:10pt}nav{display:none}article+article{break-before:page}
pre{color:black;border:1px solid #aaa}h2{break-after:avoid}}
</style><body><nav><strong>k8s-gitops · Operator guide</strong>""" + "".join(nav) + "</nav><main>" + "".join(articles) + "</main></body></html>"
for target in re.findall(r'href="#([^"]+)"', html):
    if html.count(f'id="{target}"') != 1:
        raise ValueError(f"Missing or ambiguous local link {target}")
Path("site").mkdir(exist_ok=True)
Path("site/k8s-gitops.html").write_text(html)
