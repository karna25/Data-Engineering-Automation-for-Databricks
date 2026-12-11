# Troubleshooting

Problems met during the first live runs, how each one shows up, and what fixed it. All fixes are in the current code; this page helps when adapting the system to another workspace or model.

| Symptom | Cause | Resolution |
| --- | --- | --- |
| Planning blocks both objects with `400 ... property 'maxItems' is not supported` | Strict tool use rejects length and numeric bounds in tool schemas | Tool schemas sent to the model are reduced to strict-compatible keywords; the Pydantic input models still enforce every bound on each call (`tools.py`) |
| Both objects `scan_rejected` for valid notebooks | The scanner read `WHEN MATCHED THEN UPDATE SET` as a write to a table named `SET`, rejected `dbutils.notebook.exit`, and could not resolve SQL built with `.strip()` on a widget value | Scanner fixed for all three; the prompts now list the allowed imports and how SQL text must be built |
| Object blocked with `model output truncated` | A QA notebook reply exceeded the 15,000-token output limit | Per-request output cap raised to 32,000 tokens; calls stream, and the budget gate lowers the cap to fit the remaining budget |
| A role uses every turn without saving a notebook | One Development notebook needed 12 turns | `max_turns_per_node` raised to 20 |
| Job submission refused for the Development or QA principal | The orchestrator held **Service principal: Manager** but not **User** on the run-as principal | Grant **Service principal: User**. The preflight checks it when `DBX_ACCOUNT_ID` is set |
| Development job fails with `[NOT_SUPPORTED_WITH_SERVERLESS] PERSIST TABLE` | The notebook called `.cache()`; serverless compute does not support caching | The scanner rejects `.cache()`, `.persist()`, `.unpersist()`, `.rdd` and `sparkContext`, and the prompts forbid them |
| A notebook exception was blocked as infrastructure, with no repair | Databricks reports every notebook exception as `INTERNAL_ERROR` | A `Task notebook failed` message is classified as a code exception and gets a repair round |
| Model spend higher than planned | Each turn resent the growing conversation; about 90% of the spend in two uncached runs was resent context | Automatic prompt caching on every call. It cuts a run's input-side cost by about 61% (about 35% of total cost); the next comparable run cost $1.59 against $2.34 and $2.44 for the uncached runs |

## General checks

- Run `START_POC.cmd --preflight`. It is read-only and prints a specific fix for every blocker.
- Look at the run's ledger events in the UI: every state change has a reason, and every job carries its Databricks run ID.
- A job that failed on the platform keeps its error excerpt in the job observation; the UI shows it on the object.
- If the backend was restarted mid-run, the watcher's recorded observations let the graph resume from the last checkpoint. See [run ledger and watcher](../design/run-ledger-and-watcher.md).
