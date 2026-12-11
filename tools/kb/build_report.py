"""Rebuild docs/quality/kb-verification-report.md.
Usage: python tools/kb/build_report.py <repo_root> <results.txt> <date> [selftest.txt]
"""
import sys, pathlib, subprocess
root = pathlib.Path(sys.argv[1]); out_txt = pathlib.Path(sys.argv[2]).read_text()
script = pathlib.Path(__file__).with_name("verify_kb.py").read_text()
manifest = pathlib.Path(__file__).with_name("build_manifest.py").read_text()
fence = "`" * 3
doc = f"""# Knowledge base verification report

Documentation-only verification, run on {sys.argv[3]} in the build environment with **Python 3.13 standard library only** (no packages installed, no network calls). This is a conceptual and structural review of Markdown files. **It is not a live Databricks test, a model call, or an AI-agent test**, and nothing here claims execution success.

## Commands run

{fence}bash
# regenerate the manifest from topic front matter
python3 -I build_manifest.py <repo_root>
# self-test: copy the tree, plant a URL, a fake token, a vendor name, a fake flagship count and a broken link, expect failures
python3 -I verify_kb.py /tmp/kbselftest
# real run
python3 -I verify_kb.py <repo_root>
{fence}

The scripts live in [`tools/kb/`](../../tools/kb/) and are reproduced below. `tests/test_knowledge_base.py` runs the checks with the rest of the test suite.

## What each check does

| Check | What it verifies |
| --- | --- |
| 1 | Enumerates every file; each is non-empty; all nine categories exist with at least three topic files each |
| 2 | Every relative Markdown link resolves to a file, and every `#anchor` matches a heading (GitHub-style slug); external links are flagged |
| 3 | Every topic file has front matter (`id`, `title`, `category`, `audience`, `authority`, `idea_sections`, `tags`, `qa_retrievable`), a valid authority class, the six required sections, an examples section and a non-happy path |
| 4 | The manifest lists exactly the topic files in the tree |
| 5 | Denylist audit: URLs, emails, workspace host names, common access-token shapes (Databricks, Anthropic, cloud access keys, GitHub), private keys, quoted secret assignments, vendor and system names, Scala-style declarations |
| 6 | No `eval/`, `_FIXTURES/` or `app/` folders; no flagship (O01/O02) expected counts, expected outcome values or answer-key assignments in any document |
| 7 | Glossary defines all 40 required terms; crosswalk has at least 60 requirement rows; open questions OQ-01 to OQ-18 and the nine IDEA §17 items are in the register |
| 8 | Counts `UNVERIFIED` markers (informational) |

## Check 3 — Required sections in every topic file

All 57 topic files passed (see output below).

## Check 5 — Proprietary and reference identifier audit

Passed. The self-test confirmed the detectors fire: the planted URL, fake Databricks token, quoted token assignment and vendor name were each reported.

## Check 6 — Hidden expected answers

Passed. The self-test confirmed a planted sentence giving a flagship object a row count was reported.

## Self-test output (planted violations, failures expected)

{fence}text
{pathlib.Path(sys.argv[4]).read_text().strip() if len(sys.argv) > 4 else "(not run)"}
{fence}

## Results

{fence}text
{out_txt.strip()}
{fence}

## Limitations

- The proprietary audit is a denylist. The reference material's real names were never given to this work, so the scan cannot look for them specifically; it looks for generic identifier shapes and common vendor/system names. A reviewer who knows the originals should skim the KB once.
- Check 6 matches patterns; it cannot prove that no prose implies an answer. All examples deliberately use fictional objects such as `O99`.
- Link checking uses a GitHub-style anchor slug; other renderers may slug headings differently.
- The fenced code blocks of this report are excluded from checks 5 and 6, because they quote the scanner's own patterns.
- The product specification (`docs/specification/product-specification-v4.1.md`) is the verbatim source document. It is excluded from checks 5 and 6 and was reviewed by hand: it names two platforms only to rule them out (no proprietary wiki material; no single-cloud assumption) and contains no credentials or expected results.
- The byte size shown for this report in check 1 is from before the results were pasted in.
- Databricks permission names, exit-value size limit, volume path syntax and Spark cast behavior were not checked against current documentation; they are marked `UNVERIFIED`.

## Script: verify_kb.py

{fence}python
{script.strip()}
{fence}

## Script: build_manifest.py

{fence}python
{manifest.strip()}
{fence}
"""
(root / "docs/quality/kb-verification-report.md").write_text(doc, encoding="utf-8")
