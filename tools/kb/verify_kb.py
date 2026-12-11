"""Documentation verification for the knowledge base and docs. Python standard library only.
Usage: python3 -I verify_kb.py <repo_root>"""
import sys, re, pathlib, collections
root = pathlib.Path(sys.argv[1]).resolve()
kb = root / "knowledge-base"
fails = collections.Counter()
def report(check, ok, msg):
    if not ok: fails[check] += 1
    print(f"[{check}] {'OK  ' if ok else 'FAIL'} {msg}")

SKIP = {".git", "node_modules", ".venv", "dist", ".pytest_cache"}
md_files = sorted(p for p in root.rglob("*.md") if not (SKIP & set(p.parts)))
# Project-level pages written for readers outside the system (README, community files, paper, presentation, evidence)
# may cite external sources and name cloud vendors. They are still scanned for credentials and workspace hosts.
PUBLIC_DIRS = {"paper", "presentation", "evidence", ".github"}
def is_public(p):
    rel = p.relative_to(root)
    return len(rel.parts) == 1 or rel.parts[0] in PUBLIC_DIRS
PUBLIC_OK = {"url", "email", "vendor/system names", "sap (case-sensitive)"}
topics = sorted(kb.glob("*/*.md"))
cats = sorted({p.parent.name for p in topics})

# Check 1: enumerate files, non-empty
print("== Check 1: enumerate and non-empty")
for p in md_files:
    report(1, p.stat().st_size > 0, f"{p.relative_to(root)} ({p.stat().st_size} bytes)")
print(f"markdown files: {len(md_files)}; KB topic files: {len(topics)}; categories: {len(cats)} {cats}")
expected_cats = ["agent-policies","data-contracts","databricks-operations","domd","glossary","notebook-security","qa-independence","quality-and-testing","transformation-rules"]
report(1, cats == expected_cats, "all nine required categories present")
for c in expected_cats:
    n = len(list((kb / c).glob("*.md")))
    report(1, n >= 3, f"category {c}: {n} topic files")

# Check 2: relative links and anchors
print("== Check 2: relative links and anchors")
def slug(h):
    h = re.sub(r"[`*_]", lambda m: "_" if m.group(0)=="_" else "", h.strip().lower())
    h = re.sub(r"[^\w\- ]", "", h)
    return h.replace(" ", "-")
BT, TL = "`" * 3, "~" * 3  # built at runtime so this file holds no literal fence markers
FENCES = (re.escape(TL) + r".*?" + re.escape(TL), re.escape(BT) + r".*?" + re.escape(BT))
def strip_fences(t, keep_lines=False):
    for rx in FENCES:
        t = re.sub(rx, (lambda m: "\n" * m.group(0).count("\n")) if keep_lines else "", t, flags=re.S)
    return t
def anchors(p):
    out=set(); infence=False
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith((BT, TL)): infence = not infence
        if not infence and re.match(r"#{1,6} ", line):
            out.add(slug(line.lstrip("#").strip()))
    return out
link_re = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
total = 0
for p in md_files:
    text = p.read_text(encoding="utf-8")
    text = strip_fences(text)
    for target in link_re.findall(text):
        if re.match(r"[a-z]+:", target):
            if is_public(p): continue
            report(2, False, f"{p.relative_to(root)}: external link {target}"); continue
        total += 1
        path, _, frag = target.partition("#")
        dest = (p.parent / path).resolve() if path else p
        if not dest.exists():
            report(2, False, f"{p.relative_to(root)} -> {target}: missing target"); continue
        if frag and dest.is_file() and frag not in anchors(dest):
            report(2, False, f"{p.relative_to(root)} -> {target}: missing anchor")
print(f"relative links checked: {total}; broken: {fails[2]}")
report(2, fails[2] == 0, "all relative links and anchors resolve")

# Check 3: required sections and front matter
print("== Check 3: required sections and front matter in every topic file")
required = ["Purpose and applicability","Definitions and authority","Decision rules","Edge cases, failure conditions and escalation","Provenance","Related pages"]
fm_keys = ["id","title","category","audience","authority","spec_sections","tags","qa_retrievable"]
authorities = {"spec policy","engineering guidance","illustrative example"}
for p in topics:
    t = p.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", t, re.S)
    fm = dict((l.split(":",1)[0].strip(), l.split(":",1)[1].strip()) for l in m.group(1).splitlines()) if m else {}
    heads = [l[3:].strip() for l in t.splitlines() if l.startswith("## ")]
    missing = [r for r in required if r not in heads]
    has_example = any("example" in h.lower() for h in heads)
    nonhappy = "non-happy" in t.lower()
    ok = m and all(k in fm for k in fm_keys) and fm.get("authority") in authorities and fm.get("category")==p.parent.name and not missing and has_example and nonhappy
    report(3, bool(ok), f"{p.relative_to(kb)}" + (f" missing={missing}" if missing else "") + ("" if has_example else " no-example-section") + ("" if nonhappy else " no-non-happy-path"))

# Check 4: manifest vs tree
print("== Check 4: manifest versus actual tree")
man = (kb / "manifest.md").read_text(encoding="utf-8")
listed = set(re.findall(r"^\| \[([^\]]+\.md)\]", man, re.M))
actual = {p.relative_to(kb).as_posix() for p in topics}
report(4, listed == actual, f"manifest lists {len(listed)}, tree has {len(actual)}; only-in-manifest={sorted(listed-actual)} only-in-tree={sorted(actual-listed)}")

# Check 5: proprietary / secrets audit
print("== Check 5: proprietary names, reference identifiers and secrets")
deny = {
 "url": r"https?://", "email": r"[\w.+-]+@[\w-]+\.[\w.]+",
 "workspace host": r"(cloud\.databricks\.com|azuredatabricks\.net|gcp\.databricks\.com|\.slack\.com)",
 "databricks token": r"\bdapi[0-9a-f]{8,}", "anthropic key": r"sk-ant-", "aws key": r"AKIA[0-9A-Z]{12,}",
 "github token": r"gh[pousr]_[A-Za-z0-9]{20,}", "private key": r"BEGIN [A-Z ]*PRIVATE KEY",
 "assignment secret": r"(?i)(password|passwd|secret|token|api_key)\s*[:=]\s*['\"][^'\"<]{6,}",
 "vendor/system names": r"(?i)\b(salesforce|sfdc|confluence|jira|snowflake|azure|aws|gcp|cerner|epic systems|workday|servicenow|sharepoint|hubspot)\b",
 "sap (case-sensitive)": r"\bSAP\b",
 "scala code": r"(?m)^\s*(val|def|object)\s+\w+.*[:=]",
}
SPEC = "product-specification-v4.1.md"  # verbatim source specification: reviewed by hand, excluded from checks 5 and 6
def scan_text(p):
    if p.name == SPEC:
        return ""
    t = p.read_text(encoding="utf-8")
    if p.name == "kb-verification-report.md":  # its fenced blocks quote this script and its output
        t = strip_fences(t, keep_lines=True)
    return t
for p in md_files:
    t = scan_text(p)
    for name, rx in deny.items():
        if name in PUBLIC_OK and is_public(p): continue
        for m in re.finditer(rx, t):
            line = t[:m.start()].count("\n") + 1
            report(5, False, f"{p.relative_to(root)}:{line} {name}: {m.group(0)!r}")
report(5, fails[5] == 0, f"denylist scan over {len(md_files)} markdown files")

# Check 6: hidden expected answers
print("== Check 6: hidden expected answers / eval leakage")
report(6, all(q.suffix == ".md" for q in kb.rglob("*") if q.is_file()), "knowledge base holds Markdown only (no data or answer files)")
report(6, not any("eval/expected_outcomes/" in q.read_text(encoding="utf-8") for q in kb.rglob("*.md")), "knowledge base never points at evaluation answer files")
ans = [r"(?i)\bO0[12]\b[^\n]{0,80}\b\d[\d,]*\s+(rows|records|claims|encounters|keys)",
       r"(?i)expected[_ ](row[_ ]count|outcome)s?\s*[:=]\s*\d",
       r"(?i)answer[_ ]key\s*[:=]"]
for p in [q for q in md_files if "eval" not in q.relative_to(root).parts]:
    t = scan_text(p)
    for rx in ans:
        for m in re.finditer(rx, t):
            line = t[:m.start()].count("\n") + 1
            report(6, False, f"{p.relative_to(root)}:{line} possible answer: {m.group(0)!r}")
report(6, fails[6] == 0, "no flagship expected counts, outcomes or answer keys in documentation")

# Check 7: coverage
print("== Check 7: topic coverage")
gloss = " ".join(p.read_text(encoding="utf-8").lower() for p in (kb/"glossary").glob("*.md"))
terms = ["DOMD","Minimum supported DOMD structure","Object inventory","Source file / source table","Curated object","Bronze","Run schema","Evidence volume","Target grain","Source-grain validation","Idempotency","Curated technical columns","Development notebook","Independently designed QA notebook","QA input manifest","QA assertion failure","QA code error","Static scan","Scan rejection","Sandbox","Orchestrator service principal","Development service principal","QA service principal","Tool observation","Job run","Immutable revision","Approval envelope","Scope reconciliation","Artifact hash","SQLite factual ledger","LangGraph checkpoint","Run-status roll-up","Cancellation pending","Technical PASS","Human signoff","Mapping","Import","Evidence","Repair","Partial success"]
for term in terms:
    report(7, f"**{term.lower()}" in gloss, f"glossary defines '{term}'")
cov = (root/"docs/quality/knowledge-base-coverage.md").read_text(encoding="utf-8")
ids = re.findall(r"^\| ([A-Z]\d?-\d+|S2-\d|P-\d|Q-\d|R-\d) \|", cov, re.M)
report(7, len(ids) >= 60, f"crosswalk rows: {len(ids)}")
for oq in [f"OQ-{i:02d}" for i in range(1,19)]:
    report(7, f"| {oq} |" in cov, f"open question {oq} in register")
for d in [f"R17-{i}" for i in range(1,10)]:
    report(7, f"| {d} |" in cov, f"Spec §17 item {d} in register")

# Check 8: UNVERIFIED markers
print("== Check 8: UNVERIFIED markers")
n = sum(p.read_text(encoding="utf-8").count("UNVERIFIED") for p in md_files)
print(f"UNVERIFIED markers: {n}")

print("== SUMMARY")
for c in range(1,8): print(f"check {c}: {'PASS' if fails[c]==0 else f'FAIL ({fails[c]})'}")
sys.exit(1 if sum(fails.values()) else 0)
