# WORK-2026-11-28-003 — Choose Ask starter questions by what they show

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-11-28 (Asia/Bangkok, +07:00) |
| Work performed | 2026-11-28 |
| Contributor | Claude Code (Claude Sonnet 5.5) |
| Related task | [WORK-2026-11-28-002](2026-11-28-002-chat-first-phase-8.md) |
| Git state | `main` at `79545f7`; changes uncommitted; unrelated edits left alone |

## Objective

User request: show starter questions whose answers visualize best beside the conversation.

## Changes and findings

- All seven recorded answers were replayed at 1920×1080 in the user's running app and compared.
- `Conversation.tsx` now lists, in order: demo-01 (walk, 37 nodes), demo-03 (walk, 33),
  demo-05 (walk, 16; not listed before) and demo-02 (trend chart).
- No longer listed: demo-04 (stops at a two-person name choice), demo-06 (text table, no
  graph or chart), demo-07 (walk of 10 nodes, mostly long paper titles). Their recordings are
  unchanged and still replay when typed. `docs/final-exam/demo-script-draft.md` presents
  demo-04 and demo-06; a presenter now has to type or paste those questions.
- Also corrected the Phase 8 walk-edge test, which had not checked demo-07's walk (see the
  correction in WORK-2026-11-28-002).
- No re-recording, backend or data change.

## Verification

| Command/check | Outcome | Evidence |
| --- | --- | --- |
| Starter list and empty state in the running app, 1440×900 | four buttons in the order above | scratchpad screenshot |
| `conversation.spec.ts`, `navigator.spec.ts` (7690) | 16 passed, 9 passed | 2026-11-28 |
| Contract tests; `tsc --noEmit`; `npm run build` | 19 passed; passed; passed | 2026-11-28 |
| v4 suites, pytest | not run | frontend list change only |

## Decisions

None.

## Open issues and limitations

The ranking is a visual judgment by the agent from those renders, not a measured score.

## Next step

Redesign acceptance pass and finish report.

## Corrections

None.
