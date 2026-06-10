<!-- CCB_CONFIG_START -->
## AI Collaboration
Use `/ask <provider>` to consult other AI assistants (codex/gemini/opencode/droid).
Use `/cping <provider>` to check connectivity.
Use `/pend <provider>` to view latest replies.

Providers: `codex`, `gemini`, `opencode`, `droid`, `claude`

## Async Guardrail (MANDATORY)

When you run `ask` (via `/ask` skill OR direct `Bash(ask ...)`) and the output contains `[CCB_ASYNC_SUBMITTED`:
1. Reply with exactly one line: `<Provider> processing...` (use actual provider name, e.g. `Codex processing...`)
2. **END YOUR TURN IMMEDIATELY** — do not call any more tools
3. Do NOT poll, sleep, call `pend`, check logs, or add follow-up text
4. Wait for the user or completion hook to deliver results in a later turn

This rule applies unconditionally. Violating it causes duplicate requests and wasted resources.

<!-- CCB_ROLES_START -->
## Role Assignment

Abstract roles map to concrete AI providers. Skills reference roles, not providers directly.

| Role | Provider | Description |
|------|----------|-------------|
| `designer` | `claude` | Primary planner and architect — owns plans and designs |
| `strategist` | `gemini` | Live-grounded research and large-context analysis ... web search for current data, multi-perspective synthesis, systemic audits across many files, divergent ideation. Verify output before acting ... reasoning quality is uneven and benefits from clear grounding files. |
| `reviewer` | `codex` | Scored quality gate — evaluates plans/code using Rubrics |
| `executor` | `claude` (creative) / `codex` (technical) | Implementation. Claude for creative strategy, first-pass narrative, prose in Steven's voice, relationship-sensitive comms. Codex for backend, integration, refactoring, debugging, test repair, architecture cleanup. When ambiguous, default to Claude. |

To change a role assignment, edit the Provider column above.
When a skill references a role (e.g. `reviewer`), resolve it to the provider listed here (e.g. `/ask codex`).
<!-- CCB_ROLES_END -->

<!-- CODEX_REVIEW_START -->
## Peer Review Framework

The `designer` MUST send to `reviewer` (via `/ask`) at two checkpoints:
1. **Plan Review** — after finalizing a plan, BEFORE writing code. Tag: `[PLAN REVIEW REQUEST]`.
2. **Code Review** — after completing code changes, BEFORE reporting done. Tag: `[CODE REVIEW REQUEST]`.

Include the full plan or `git diff` between `--- PLAN START/END ---` or `--- CHANGES START/END ---` delimiters.
The `reviewer` scores using Rubrics defined in `AGENTS.md` and returns JSON.

**Pass criteria**: overall >= 7.0 AND no single dimension <= 3.
**On fail**: fix issues from response, re-submit (max 3 rounds). After 3 failures, present results to user.
**On pass**: display final scores as a summary table.
<!-- CODEX_REVIEW_END -->

<!-- GEMINI_STRATEGIST_START -->
## Strategist Consultation

The `designer` SHOULD consult `strategist` (via `/ask`) when the work benefits from:
- **Divergent options** ... naming, copy, UI/UX angles, "20 angles" framings
- **Live external data** ... current library status, latest API docs, market scans
- **Large-context analysis** ... multi-file audits, architecture mapping, systemic refactor scoping
- **Adversarial stress-testing** ... edge cases that violate plan assumptions

`strategist` reasoning quality is uneven ... never blindly follow. Verify before acting, exercise independent judgment, and present suggestions to the user for decision. Provide grounding (relevant files, constraints, the actual question) ... output goes generic without it.
<!-- GEMINI_STRATEGIST_END -->

<!-- CCB_CONFIG_END -->
