# WORK-2026-12-10-008 — Sunburst artwork for the final-exam deck

| Field | Value |
| --- | --- |
| Status | completed |
| Recorded | 2026-12-10 17:28 +07:00 (Asia/Bangkok) |
| Finalized | 2026-12-10 17:32 +07:00 (Asia/Bangkok) |
| Work performed | 2026-12-10 |
| Contributor | Codex |
| Related task | [Slide artwork review](2026-12-10-007-slide-art-review.md) |
| Git state | `main` at `2ce1dd9`, source deck untracked |

## Objective

Generate the slide 01 and 04 artwork using 9Router, prepare the five WebP assets and verify a separate HTML deck with embedded artwork.

## Changes and findings

- 9Router confirmed `cx/gpt-image-2.6-sunburst`. Three requests for 1024 × 1024 each returned a valid 1254 × 1254 RGB PNG. The [manifest](../../slides-assets/generated/sunburst-manifest.json) records original prompts, actual dimensions, source hashes and crop bounds.
- Selected the radial cover with one amber focal hub. Cropped it to 1107 × 1026 and feathered its edges. The four icons come from a single sheet and were exported as transparent 256 × 256 WebPs.
- The [separate HTML deck](../../slides-assets/Research%20Trend%20Navigator%20-%20Sunburst.html) embeds the five images. Cover art is static. Slide 04 keeps its animated connector and editable slide text.

## Verification

| Check | Outcome |
| --- | --- |
| `GET /v1/models/image` and `GET /v1/models/info?id=cx%2Fgpt-image-2.6-sunburst` | HTTP 200 for both. Model info exposed `size` without a size enumeration. |
| `python3 reports/runs/WORK-2026-12-10-008/generate.py slide01-cover-a slide01-cover-b slide04-icon-sheet` | Exit 0. Three HTTP 200 responses. All sources passed Pillow verification and decoding. |
| `python3 reports/runs/WORK-2026-12-10-008/build.py` | Exit 0. Source SHA-256 verified. All 49 slide IDs retained. Only image tags on slides 01 and 04 changed. Five WebPs passed validation. |
| `node reports/runs/WORK-2026-12-10-008/verify.cjs` | Exit 0. Rendered 49 slides at 1920 × 1080. Compared slides 01, 04 and 27 with the original at both 1920 × 1080 and 1280 × 720. Checked text, image decoding, icon alignment and browser errors. Visually reviewed the before/after renders. |
| Chromium ArrowRight from slide 03 with normal motion | Passed. Slide 04 kept the animated SVG connector and showed all four icons. |
| `uv run --offline --no-project --with pillow --with zxing-cpp python` on the slide 27 renders | Exit 0. All three QR codes decoded to the expected destinations at both resolutions. |

## Decisions

Chose the radial variant for its clearer focal point. The icon sheet arrived with an opaque paper background, so the derived icons use luminance masks to remove it.

## Open issues and limitations

The separate layout and screenshot fixes listed in the review plan remain open. Application and graph tests were outside the artwork task.

## Next step

Use the Sunburst HTML for rehearsal. The slide 13 footer collision and slide 22 repeated build are the highest-priority layout items.
