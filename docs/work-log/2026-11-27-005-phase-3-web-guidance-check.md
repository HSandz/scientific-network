# WORK-2026-11-27-005 — Phase 3 checked against modern web guidance

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-11-27 +07:00 (Asia/Bangkok) |
| Work performed | 2026-11-27 |
| Contributor | Agent (Claude Code, Claude Sonnet 5.5) |
| Related task | WORK-2026-11-27-004 (its note that the guidance search was denied is superseded here) |
| Git state | Branch `main`, base `2789646`; unrelated uncommitted files left untouched |

## Objective

User invoked `/modern-web-guidance` with "check it again": retry the search denied in Phase 3 and
check the conversation component against the guides.

## Changes and findings

The search ran this time. Retrieved `ime-safe-enter-submit`, `form-fields-automatically-fit-contents`,
`dialog`, `menu` and `scroll-target-on-load` (skill version `2026_11_10-47b4c80e`; the tool reports
`2026_11_16-268fb9ea` as newer; not updated). The question box already matched the field-sizing guide.

- Enter also ignores `keyCode 229` (Safari's confirming input-method keystroke).
- Settings and thread popups close when focus leaves them; focus moving to a container of the popup
  (a label click) does not count. Picking a thread returns focus to the thread button.
- Settings popup is a named `group`, not a `dialog`.
- An opened or docked thread starts at its latest question (script, because
  `scroll-initial-target` is Chrome/Edge only).
- Escape closes the dock from the page too at 769–1199px, where it covers the page (brief: "Esc
  closes overlays"); open dialogs keep their own Escape.

Not adopted: native `popover`. The guides require a fallback for its newer parts (a popover
polyfill dependency, and scripted placement for the menu's anchor positioning); the repo has no
browser-support policy. The existing dismissal now covers outside click, focus leaving and Escape.
Not changed: Enter handlers in the search and entity pickers (outside the conversation) lack the
input-method check.

## Verification (this session)

| Check | Result |
| --- | --- |
| Five new or changed conversation tests on the code before the fix | 5 failed |
| `tests/conversation.spec.ts` after (7690, API 8001) | 16 passed; the first run had 1 failure from a bug in the new close rule, fixed |
| Navigator + API-guard Playwright (7690, live local model) | 14 passed |
| `npm run build`; contract, token and route tests | passed; 17 passed |
| `uv run pytest -q` | 796 passed, 1 skipped |
| Safari or a real input method; v4 suites (7689) | **not run** (key events simulated in Chromium) |

## Next step

Redesign Phase 4, the live canvas. Consider the input-method check in the search pickers in Phase 5,
and a browser-support line in `AGENTS.md` if native popovers are wanted.
