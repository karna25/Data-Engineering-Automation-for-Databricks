"""Role-scoped keyword search over the engineering knowledge base.

Only the knowledge-base folder is indexed (an allowlist, so `eval/` and any new folder stay out by default).
The QA roles see only pages marked `qa_retrievable: true`; other per-role limits follow
docs/design/knowledge-base-retrieval.md.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[3] / "_ENGINEERING_KB"
MAX_PAGE_CHARS = 12_000
WORD = re.compile(r"[a-z0-9][a-z0-9_\-]+")

DEVELOPMENT_CATEGORIES = {"domd", "data-contracts", "transformation-rules", "notebook-security", "databricks-operations", "glossary"}
DEVELOPMENT_EXTRA = {"agent-policies.failure-classes"}
ROLE_SCOPE: dict[str, str] = {
    "planning": "all", "reporting": "all",
    "development": "development", "development_repair": "development",
    "qa": "qa", "qa_repair": "qa",
}
REPAIR_EXTRA = {"agent-policies.repair-policy", "qa-independence.repair-isolation"}


@dataclass
class Page:
    id: str
    title: str
    category: str
    tags: list[str]
    qa_retrievable: bool
    authority: str
    path: Path
    text: str
    sha256: str
    words: dict[str, int] = field(default_factory=dict)


def _front_matter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.index("\n---\n", 4)
    meta = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            v = v.strip()
            if v.startswith("[") and v.endswith("]"):
                meta[k.strip()] = [x.strip().strip('"') for x in v[1:-1].split(",") if x.strip()]
            else:
                meta[k.strip()] = v
    return meta, text[end + 5:]


class KnowledgeBase:
    def __init__(self, root: Path = DEFAULT_ROOT) -> None:
        self.root = Path(root).resolve()
        if self.root.name != "_ENGINEERING_KB":
            raise ValueError("the knowledge index is restricted to the _ENGINEERING_KB folder")
        self.pages: dict[str, Page] = {}
        for p in sorted(self.root.glob("*/*.md")):
            raw = p.read_text(encoding="utf-8")
            meta, body = _front_matter(raw)
            if "id" not in meta:
                continue
            words: dict[str, int] = {}
            for w in WORD.findall(body.lower()):
                words[w] = words.get(w, 0) + 1
            self.pages[meta["id"]] = Page(meta["id"], meta.get("title", ""), meta.get("category", ""), meta.get("tags", []),
                                          meta.get("qa_retrievable", "false") == "true", meta.get("authority", ""), p, raw,
                                          hashlib.sha256(raw.encode()).hexdigest(), words)

    def allowed(self, role: str, page: Page) -> bool:
        scope = ROLE_SCOPE.get(role)
        if scope == "all":
            return True
        if scope == "qa":
            return page.qa_retrievable
        if scope == "development":
            if page.category in DEVELOPMENT_CATEGORIES or page.id in DEVELOPMENT_EXTRA:
                return True
            return role == "development_repair" and page.id in REPAIR_EXTRA
        return False

    def search(self, role: str, query: str, *, category: str | None = None, tags: list[str] | None = None, limit: int = 5) -> list[tuple[Page, float]]:
        terms = WORD.findall(query.lower())
        out = []
        for page in self.pages.values():
            if not self.allowed(role, page):
                continue
            if category and page.category != category:
                continue
            if tags and not set(tags) & set(page.tags):
                continue
            score = 0.0
            for t in terms:
                score += 5 * (t in page.title.lower()) + 4 * any(t in tag for tag in page.tags) + min(page.words.get(t, 0), 10) * 0.5
            if score > 0 or (not terms and (category or tags)):
                out.append((page, score))
        out.sort(key=lambda x: (-x[1], x[0].id))
        return out[:max(1, min(limit, 10))]

    def get(self, role: str, page_id: str) -> Page:
        page = self.pages.get(page_id)
        if page is None or not self.allowed(role, page):
            raise KeyError(f"knowledge page {page_id} is not available to the {role} role")
        return page
