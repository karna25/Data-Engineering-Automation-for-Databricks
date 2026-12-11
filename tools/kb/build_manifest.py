"""Build _ENGINEERING_KB/manifest.md from topic-file front matter (stdlib only)."""
import sys, pathlib, re
root = pathlib.Path(sys.argv[1]) / "_ENGINEERING_KB"
def fm(p):
    t = p.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", t, re.S)
    d = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        d[k.strip()] = v.strip()
    return d
rows = []
for p in sorted(root.glob("*/*.md")):
    d = fm(p)
    rows.append((p.relative_to(root).as_posix(), d))
out = ["# Engineering KB manifest", "",
 "Generated from each topic file's front matter. Every topic file in the KB is listed once. "
 "`QA` = may be retrieved by the QA generation and QA repair roles (see [retrieval procedure](../docs/design/knowledge-base-retrieval.md)). "
 "Authority classes: `spec policy`, `engineering guidance`, `illustrative example` (the class of the page's main content; each page also labels policy, guidance and examples inline).", "",
 f"Topic files: **{len(rows)}** across **{len({r[0].split('/')[0] for r in rows})}** categories.", "",
 "| File | Category | Topic | Intended role audience | Authority class | Spec sections | QA | Scope tags |",
 "| --- | --- | --- | --- | --- | --- | --- | --- |"]
for path, d in rows:
    sec = d["spec_sections"].strip("[]").replace('"', "")
    aud = d["audience"].strip("[]")
    tags = d["tags"].strip("[]")
    qa = "yes" if d["qa_retrievable"] == "true" else "no"
    title = d["title"].strip('"')
    out.append(f"| [{path}]({path}) | {d['category']} | {title} | {aud} | {d['authority']} | {sec} | {qa} | {tags} |")
out += ["", "Non-topic files: [README.md](README.md) (navigation and authority hierarchy) and this manifest."]
(root / "manifest.md").write_text("\n".join(out) + "\n", encoding="utf-8")
print(len(rows), "topic files written to manifest")
