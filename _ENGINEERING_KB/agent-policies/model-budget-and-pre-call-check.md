---
id: agent-policies.model-budget-and-pre-call-check
title: Claude model budget and the pre-call worst-case check
category: agent-policies
audience: [planning, backend-orchestrator, reporting, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§9", "§12A", "§15 T9", "§17", "C8"]
tags: [budget, $5, tokens, output-limit, pre-call-check, allocation, prompt-caching]
qa_retrievable: false
---

# Claude model budget and the pre-call worst-case check

## Purpose and applicability

How model spend is bounded per run. For the model gateway (Phase 6), Planning (forecasting), Reporting and reviewers.

## Definitions and authority

*Policy (IDEA §12A, C8):*
- **Estimated Claude API cap: $5 USD per workflow run.** Not a workspace, lifetime, billing-account or Databricks cap. The guard **does not guarantee** the provider's bill equals the estimate.
- **Per-request output limit: up to 15,000 output tokens per individual request**, where the selected model/API supports it. Not per run.
- **Illustrative allocation** (planning targets, **not separate hard caps**; the $5 total wins): Planning 10% ($0.50), Development 35% ($1.75), QA 30% ($1.50), repairs 20% ($1.00), reporting 5% ($0.25).
- **Pre-call worst-case check:** worst case = counted input tokens × input rate + requested max output tokens × output rate (adjusted for verified cache rates). It must fit **remaining run budget − reserve still needed for the other object(s)**. If not, lower the output limit; if no useful limit fits, pause for approval or stop.
- Model ID, prices and prompt-caching availability: **verify at Phase 5/6 design review**; never fabricated here. All rates in examples are placeholders.

## Decision rules

1. Record per call: input, output, cache tokens, estimated cost, cumulative run spend.
2. Run the worst-case check before every call; log the inputs to the check.
3. Detect truncation; continue safely; never assume one response holds all notebooks.
4. When a phase's allocation is spent but the total is not, continue only if the pre-call check (with reserve) passes.
5. Exhausted budget → stop new paid work, preserve evidence, run → `budget_exhausted` per roll-up.

## Synthetic examples

*Example (illustrative; placeholder rates `a` per input token and `b` per output token).* Remaining $2.10, reserve for the other object $1.20, so $0.90 available. Request: 40,000 input, 15,000 max output. If 40,000a + 15,000b > $0.90, lower max output to ⌊(0.90 − 40,000a)/b⌋ if that is still useful.

*Non-happy path.* Even with output lowered to a minimum useful size the call does not fit. Gateway pauses for approval (raise cap = re-approval) or stops; it never silently overruns.

## Edge cases, failure conditions and escalation

- What output size counts as "useful" is not defined in IDEA (open question OQ-16).
- How the reserve for other objects is computed is not defined (open question OQ-17).
- Provider-reported usage differs from estimate: record both; the cap logic uses the larger (proposal).

## Provenance

IDEA v4.1 §9 item 1, §12A, §15 T9, §17 (model ID, pricing, caching to confirm), change C8.

## Related pages

- [Approval envelope](approval-envelope.md)
- [Compute cap policy](compute-cap-policy.md)
- [Run states and roll-up](run-states-and-roll-up.md)
