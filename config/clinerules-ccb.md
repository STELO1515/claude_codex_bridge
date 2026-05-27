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
When a skill references a role (e.g. `reviewer`), resolve it to the provider listed here.
<!-- CCB_ROLES_END -->
