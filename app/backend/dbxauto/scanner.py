"""Static pre-import gate for generated notebooks.

Defense in depth only: the run-as identity and Unity Catalog grants are the real containment.
Fails closed: unparseable code, unknown imports and write destinations that cannot be resolved
statically are rejected.

Notebooks use the Databricks source format: a "# Databricks notebook source" header, cells
separated by "# COMMAND ----------", and magic cells written as "# MAGIC %sql ..." lines.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

ALLOWED_IMPORTS = {
    "pyspark", "pyspark.sql", "pyspark.sql.functions", "pyspark.sql.types", "pyspark.sql.window",
    "delta", "delta.tables", "json", "hashlib", "datetime", "decimal", "math", "re", "typing",
    "functools", "collections", "itertools",
}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "open", "input", "breakpoint", "globals", "locals", "vars"}
FORBIDDEN_MAGICS = {"%sh", "%pip", "%conda", "%run", "%fs", "%scala", "%r", "%md-sandbox"}
SECRET_PATTERNS = [
    (r"\bdapi[0-9a-f]{16,}", "Databricks token"), (r"sk-ant-[A-Za-z0-9_-]{8,}", "Anthropic key"),
    (r"AKIA[0-9A-Z]{16}", "cloud access key"), (r"gh[pousr]_[A-Za-z0-9]{20,}", "GitHub token"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key"),
    (r"(?i)\b(password|passwd|secret|token|api_key|client_secret)\s*=\s*['\"][^'\"]{6,}['\"]", "hard-coded credential"),
]
URL_RE = re.compile(r"(?i)\b(https?|ftp|s3a?|abfss?|gs|wasbs?)://")
SQL_FORBIDDEN = [
    (r"(?i)\bDROP\b", "DROP"), (r"(?i)\bTRUNCATE\b", "TRUNCATE"), (r"(?i)\bGRANT\b", "GRANT"),
    (r"(?i)\bREVOKE\b", "REVOKE"), (r"(?i)\bALTER\b[^;]*\bOWNER\b", "ALTER OWNER"), (r"(?i)\bVACUUM\b", "VACUUM"),
    (r"(?i)\bDELETE\s+FROM\b", "DELETE"), (r"(?i)\bCOPY\s+INTO\b", "COPY INTO"), (r"(?i)\bLOCATION\s+'", "external LOCATION"),
]
SQL_WRITE = re.compile(
    r"(?i)\b(?:MERGE\s+INTO|INSERT\s+(?:INTO|OVERWRITE)(?:\s+TABLE)?|CREATE\s+(?:OR\s+REPLACE\s+)?TABLE(?:\s+IF\s+NOT\s+EXISTS)?"
    r"|CREATE\s+(?:OR\s+REPLACE\s+)?VIEW|CREATE\s+SCHEMA|CREATE\s+VOLUME|UPDATE|REPLACE\s+TABLE)\s+"
    # MERGE's "WHEN MATCHED THEN UPDATE SET" names no table: the MERGE INTO target is checked instead.
    r"(?!SET\b)([`\w.]+)")
SQL_TEMP_VIEW = re.compile(r"(?i)\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:GLOBAL\s+)?TEMP(?:ORARY)?\s+VIEW\b")
DF_WRITE_METHODS = {"saveAsTable", "insertInto", "save", "toTable", "start"}
FS_WRITE = {"put", "cp", "mv", "rm", "mkdirs"}


@dataclass
class Finding:
    rule: str
    message: str
    line: int | None = None


@dataclass
class ScanResult:
    verdict: str  # "approved" | "rejected"
    findings: list[Finding] = field(default_factory=list)

    @property
    def approved(self) -> bool:
        return self.verdict == "approved"


@dataclass
class ScanPolicy:
    role: str  # "development" | "qa"
    params: dict[str, str]  # job parameters the notebook may read with dbutils.widgets.get
    curated_schema: str  # e.g. poc_dev.run_x_curated
    evidence_volume_path: str  # e.g. /Volumes/poc_dev/run_x_evidence/qa_evidence/


def split_cells(source: str) -> list[tuple[int, str, str]]:
    """Return (start line, kind, text) per cell; kind is 'python' or the magic name ('%sql', ...)."""
    lines = source.splitlines()
    if lines and lines[0].strip() == "# Databricks notebook source":
        lines = lines[1:]
        offset = 2
    else:
        offset = 1
    cells, cur, start = [], [], offset
    for i, ln in enumerate(lines):
        if ln.strip() == "# COMMAND ----------":
            cells.append((start, cur))
            cur, start = [], offset + i + 1
        else:
            cur.append(ln)
    cells.append((start, cur))
    out = []
    for start, body in cells:
        magic = [ln for ln in body if ln.startswith("# MAGIC")]
        if magic:
            text = "\n".join(ln[len("# MAGIC"):].lstrip(" ") if ln.startswith("# MAGIC") else ln for ln in body)
            first = text.strip().split(None, 1)[0] if text.strip() else "%"
            out.append((start, first.lower(), text.strip()[len(first):]))
        else:
            out.append((start, "python", "\n".join(body)))
    return out


class _Visitor(ast.NodeVisitor):
    def __init__(self, policy: ScanPolicy, line_offset: int, consts: dict[str, str], findings: list[Finding]):
        self.p, self.off, self.consts, self.f = policy, line_offset, consts, findings

    def add(self, rule: str, msg: str, node: ast.AST | None = None) -> None:
        self.f.append(Finding(rule, msg, (getattr(node, "lineno", 1) - 1 + self.off) if node else None))

    # ---- value resolution (simple constant propagation)
    def resolve(self, node: ast.AST) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return self.consts.get(node.id)
        if isinstance(node, ast.JoinedStr):
            parts = []
            for v in node.values:
                if isinstance(v, ast.Constant):
                    parts.append(str(v.value))
                elif isinstance(v, ast.FormattedValue):
                    r = self.resolve(v.value)
                    if r is None:
                        return None
                    parts.append(r)
            return "".join(parts)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            a, b = self.resolve(node.left), self.resolve(node.right)
            return a + b if a is not None and b is not None else None
        if self._is_widget_get(node):
            return self.p.params.get(node.args[0].value)
        # dbutils.widgets.get("x").strip() and similar whitespace trims of a resolvable value
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"strip", "lstrip", "rstrip"}
                and not node.args and not node.keywords):
            inner = self.resolve(node.func.value)
            return getattr(inner, node.func.attr)() if inner is not None else None
        return None

    @staticmethod
    def _is_widget_get(node: ast.AST) -> bool:
        return (isinstance(node, ast.Call) and _dotted(node.func) in {"dbutils.widgets.get", "dbutils.widgets.getArgument"}
                and node.args and isinstance(node.args[0], ast.Constant))

    def visit_Assign(self, node: ast.Assign) -> None:
        val = self.resolve(node.value)
        for t in node.targets:
            if isinstance(t, ast.Name):
                if val is not None:
                    self.consts[t.id] = val
                else:
                    self.consts.pop(t.id, None)
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for a in node.names:
            if a.name not in ALLOWED_IMPORTS:
                self.add("IMPORT", f"import of {a.name} is not allowed", node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if (node.module or "") not in ALLOWED_IMPORTS:
            self.add("IMPORT", f"import from {node.module} is not allowed", node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        name = _dotted(node)
        if name and name.startswith("dbutils.secrets"):
            self.add("SECRETS", "dbutils.secrets is not allowed", node)
        if name and name.startswith("dbutils.notebook"):
            # dbutils.notebook.exit only returns the notebook's summary value (the QA contract requires it);
            # every other dbutils.notebook use (run, getContext, ...) is rejected once, without re-flagging the prefix.
            if name != "dbutils.notebook.exit":
                self.add("NOTEBOOK_RUN", "only dbutils.notebook.exit is allowed (notebooks are self-contained)", node)
            return
        if name in {"spark.sparkContext", "spark._jvm", "sc._jvm"} or (name or "").endswith("._jvm"):
            self.add("JVM", "direct JVM or SparkContext access is not allowed", node)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        fn = _dotted(node.func)
        short = fn.rsplit(".", 1)[-1] if fn else (node.func.attr if isinstance(node.func, ast.Attribute) else None)
        if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
            self.add("DYNAMIC_CODE", f"{node.func.id}() is not allowed", node)
        if fn == "spark.sql":
            self._check_sql_call(node)
        if fn and fn.startswith("dbutils.fs.") and short in FS_WRITE:
            self._check_fs_write(node, short)
        if isinstance(node.func, ast.Attribute) and node.func.attr in DF_WRITE_METHODS and _chain_has(node.func.value, {"write", "writeStream"}):
            self._check_df_write(node)
        if isinstance(node.func, ast.Attribute) and node.func.attr in {"forName", "forPath"} and _dotted(node.func.value) == "DeltaTable":
            target = self.resolve(node.args[1]) if len(node.args) > 1 else None
            if node.func.attr == "forPath":
                self.add("DESTINATION", "DeltaTable.forPath is not allowed; use table names", node)
            else:
                self._check_table_dest(target, node, "DeltaTable.forName")
        if isinstance(node.func, ast.Attribute) and node.func.attr in {"cache", "persist", "unpersist"}:
            # Serverless compute rejects DataFrame caching (NOT_SUPPORTED_WITH_SERVERLESS: PERSIST TABLE).
            self.add("SERVERLESS", f".{node.func.attr}() is not supported on serverless compute; recompute or use a temp view", node)
        if isinstance(node.func, ast.Attribute) and node.func.attr == "createGlobalTempView":
            self.add("DESTINATION", "global temp views are not allowed", node)
        self.generic_visit(node)

    def _check_sql_call(self, node: ast.Call) -> None:
        if not node.args:
            return
        sql = self.resolve(node.args[0])
        if sql is None:
            self.add("AMBIGUOUS_SQL", "spark.sql argument cannot be resolved statically", node)
            return
        for f in check_sql(sql, self.p):
            f.line = node.lineno - 1 + self.off
            self.f.append(f)

    def _check_fs_write(self, node: ast.Call, op: str) -> None:
        if self.p.role != "qa" or op != "put":
            self.add("DESTINATION", f"dbutils.fs.{op} is not allowed for the {self.p.role} role", node)
            return
        path = self.resolve(node.args[0]) if node.args else None
        if path is None or not path.startswith(self.p.evidence_volume_path):
            self.add("DESTINATION", "QA may write files only under the run's evidence volume", node)

    def _check_df_write(self, node: ast.Call) -> None:
        if self.p.role == "qa":
            self.add("DESTINATION", "QA notebooks may not write tables", node)
            return
        if node.func.attr in {"save", "start"}:
            self.add("DESTINATION", "path-based writes are not allowed; write to a curated table by name", node)
            return
        target = self.resolve(node.args[0]) if node.args else None
        self._check_table_dest(target, node, node.func.attr)

    def _check_table_dest(self, target: str | None, node: ast.AST, what: str) -> None:
        if target is None:
            self.add("AMBIGUOUS_DESTINATION", f"{what} target cannot be resolved statically", node)
        elif self.p.role == "qa":
            self.add("DESTINATION", f"QA may not open tables for writing ({what})", node)
        elif not _in_schema(target, self.p.curated_schema):
            self.add("DESTINATION", f"{what} target {target} is outside the run's curated schema", node)


def _dotted(node: ast.AST) -> str | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def _chain_has(node: ast.AST, names: set[str]) -> bool:
    while True:
        if isinstance(node, ast.Attribute):
            if node.attr in names:
                return True
            node = node.value
        elif isinstance(node, ast.Call):
            node = node.func
        else:
            return False


def _in_schema(table: str, schema: str) -> bool:
    t = table.replace("`", "").lower()
    return t.startswith(schema.lower() + ".") and t.count(".") == 2


def check_sql(sql: str, p: ScanPolicy) -> list[Finding]:
    out: list[Finding] = []
    clean = re.sub(r"--[^\n]*", "", sql)
    clean = re.sub(r"/\*.*?\*/", "", clean, flags=re.S)
    for rx, name in SQL_FORBIDDEN:
        if re.search(rx, clean):
            out.append(Finding("SQL_FORBIDDEN", f"{name} is not allowed"))
    stripped = SQL_TEMP_VIEW.sub("", clean) if not re.search(r"(?i)GLOBAL\s+TEMP", clean) else clean
    if re.search(r"(?i)GLOBAL\s+TEMP", clean):
        out.append(Finding("DESTINATION", "global temp views are not allowed"))
    for m in SQL_WRITE.finditer(stripped):
        target = m.group(1)
        if p.role == "qa":
            out.append(Finding("DESTINATION", f"QA may not write tables ({target})"))
        elif not _in_schema(target, p.curated_schema):
            out.append(Finding("DESTINATION", f"write target {target} is outside the run's curated schema"))
    return out


def scan_notebook(source: str, policy: ScanPolicy) -> ScanResult:
    findings: list[Finding] = []
    for rx, what in SECRET_PATTERNS:
        for m in re.finditer(rx, source):
            findings.append(Finding("SECRET", f"{what} found in source", source[:m.start()].count("\n") + 1))
    for m in URL_RE.finditer(source):
        findings.append(Finding("NETWORK", "URLs and external paths are not allowed", source[:m.start()].count("\n") + 1))
    consts: dict[str, str] = {}
    for start, kind, text in split_cells(source):
        if kind == "python":
            try:
                tree = ast.parse(text)
            except SyntaxError as e:
                findings.append(Finding("UNPARSEABLE", f"Python syntax error: {e.msg}", start + (e.lineno or 1) - 1))
                continue
            _Visitor(policy, start, consts, findings).visit(tree)
        elif kind == "%sql":
            for f in check_sql(text, policy):
                f.line = start
                findings.append(f)
        elif kind == "%md":
            continue
        elif kind in FORBIDDEN_MAGICS or kind.startswith("%"):
            findings.append(Finding("MAGIC", f"magic {kind} is not allowed", start))
    return ScanResult("rejected" if findings else "approved", findings)
