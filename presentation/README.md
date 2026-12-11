# Presentation

The proof-of-concept presentation for Data Engineering Automation for Databricks.

| File | Format |
| --- | --- |
| [`data-engineering-automation-for-databricks.pptx`](data-engineering-automation-for-databricks.pptx) | PowerPoint, editable, with speaker notes |
| [`data-engineering-automation-for-databricks.pdf`](data-engineering-automation-for-databricks.pdf) | PDF, for viewing and sharing |

## Contents

| # | Slide | Message |
| --- | --- | --- |
| 1 | Title | Data Engineering Automation for Databricks |
| 2 | Problem | Curated tables are still built by hand |
| 3 | Solution | From mapping workbook to tested Delta tables |
| 4 | Architecture | People, the automation app and the Databricks workspace |
| 5 | Agents | Planning, Development and Independent QA, kept apart on purpose |
| 6 | Workflow | Fourteen stages, two human gates |
| 7 | Governance | Least privilege, per-run isolation, scanning, caps, evidence, signoff |
| 8 | Results | The live run passed every QA check |
| 9 | Cost | Model spend for the successful run and across all attempts |
| 10 | Issues | Five issues found and fixed on the way |
| 11 | Lessons learned | What to carry into a production rollout |
| 12 | Roadmap | Harden, scale, team rollout |
| 13 | Summary | Key messages and discussion |

The deck uses a theme with named layouts and sections, so colours and fonts can be changed in one place in PowerPoint (Design, Variants). All figures come from run `r202612115npd` on the synthetic sample data in [`sample-data/`](../sample-data/README.md).
