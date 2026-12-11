# Research paper

**Data Engineering Automation for Databricks: Governed LLM Agents that Build and Independently Verify Lakehouse Tables from Mapping Specifications**

[Read the paper (PDF)](data-engineering-automation-for-databricks.pdf)

## Abstract

Turning a source-to-target mapping document into tested curated tables is a large share of routine data-engineering work. The obstacle to automating it with LLM agents is not whether a model can write PySpark; it is whether an organization can let model-written code run against its data platform and trust what it reports. The paper presents a system in which Claude-based agents read a Data Object Mapping Document (DOMD) and raw CSV sources and produce, for each curated object, a Development notebook that builds the table and an independently designed QA notebook that tests it. Code, not the model, decides every workflow transition; agents act only through twelve typed tools; QA independence is recorded in a hashed input manifest checked before every QA call; every notebook passes a static containment scan; generated code runs as two least-privilege service principals confined to per-run Unity Catalog schemas; failures are classified deterministically before any bounded repair; and business acceptance is a separate human signoff.

In a live evaluation on Databricks serverless jobs, the system built both objects of a synthetic clinical-claims workload in 10 minutes, with 56 of 56 and 63 of 63 QA assertions passing, 4 of 14 permitted job submissions, and an estimated $1.59 of model spend. The paper reports the root cause and fix for each of the four earlier attempts, measures the effect of prompt caching from the run ledger, and sets out the limits of a single-workload study.

## Key results

| Measure | Value |
| --- | --- |
| End-to-end run time (successful run) | 10 min 1 s |
| QA assertions passed | O01: 56 / 56, O02: 63 / 63 |
| Notebook job submissions | 4 of 14 permitted |
| Repair rounds used | 0 |
| Model calls / output tokens | 25 / 52,441 |
| Estimated model cost | $1.59 (run), $7.90 (all billed attempts) |
| Prompt caching | input-side cost down 61%, total run cost down 35% against an uncached counterfactual |

## Contents

| Path | Contents |
| --- | --- |
| `data-engineering-automation-for-databricks.pdf` | The paper |
| `main.tex` | LaTeX source |
| `references.bib` | Bibliography |
| `data/` | Metrics extracted from the run ledger for every live attempt: model calls by run and role, job submissions and durations, run and object transitions, QA evidence summaries and scan verdicts |
| `Makefile` | Build script |

## Building

With a TeX distribution that includes `pdflatex`, `bibtex`, TikZ and pgfplots:

```bash
cd paper
make
```

## Data provenance

Every figure in the paper comes from the local run ledger (`local_runs/ledger.sqlite`, not committed), which records token usage as returned by the model API and job states as observed from Databricks. Costs are estimates from the backend's price table; the provider's invoice is authoritative. Service principal identifiers and workspace details are omitted from the extracted data. All data is synthetic.

## Citation

```bibtex
@techreport{ruthwik2026dea,
  title       = {Data Engineering Automation for Databricks: Governed {LLM} Agents that Build and
                 Independently Verify Lakehouse Tables from Mapping Specifications},
  author      = {Ruthwik},
  year        = {2026},
  month       = dec,
  type        = {Technical report}
}
```
