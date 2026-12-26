# GEO / Answer-Gap Playbook — long-tail questions a property *already* ranks for

Source idea: the agency "GEO hack" that filters Search Console queries with the custom regex
`^(\S+\s+){7,}\S+$` to surface long, prompt-like questions, then adds a direct answer to the page
that already ranks for them. This doc is the terminal implementation of that workflow, plus two
corrections that matter.

## The one command

```bash
google-stack gsc longtail sc-domain:example.com --days 90 --max-ctr -1 --rows 1000
# true answer gaps only (page already visible, nobody clicks):
google-stack gsc longtail sc-domain:example.com --days 90 --max-ctr 1.0 --max-position 15
# shorter questions on low-volume properties (see "Correction 2"):
google-stack gsc longtail sc-domain:example.com --days 180 --min-words 4 --max-ctr -1
```

Output is JSON with `questions[]` (query, page, words, impressions, clicks, ctr_pct, position,
answer_gap_score, bucket), `by_page[]` (which page owns the most unanswered questions),
`answer_gaps[]`, `ranking_gaps[]`, and `recommendations[]` written as ready-to-assign fixes.

## What each flag maps to in the Search Console UI

| CLI | Search Console UI |
| --- | --- |
| default `--days 28` | date range picker |
| `--regex` / `--min-words` | Add filter > Query > Custom (regex) |
| `--max-ctr` | sort by CTR, keep the low end |
| `--max-position` | Average position column |
| `dimensions: ["query","page"]` | **API-only**: one row per question *and* the exact URL ranking for it (the UI makes you switch tabs and join by hand) |

## Correction 1 — "high impressions, low clicks" splits into two different problems

Always read position before writing copy:

- **position <= 15, CTR ~0** → real answer gap. The result appeared, the snippet did not answer.
  Fix: add an H2 that is the question verbatim, followed by a 40-60 word answer, plus FAQ schema.
- **position 16-60, CTR ~0** → ranking gap. The page is buried; rewriting the snippet changes nothing.
  Fix: deepen the page (missing subtopic, internal links, canonical/entity cleanup). The tool marks
  these `bucket: "ranking_gap"` and writes them as a separate recommendation list so they are not
  mixed into the answer-gap to-do list.

A real example from this account: `sc-domain:scottselectric.pro` had 11,376 impressions and 2 clicks
across 4+ word queries — but nearly all at position 30-60. That is a ranking problem, not a GEO
problem. The 8+ word queries that sit at position 1-3 (`what are the typical costs for an electrician
in norfolk?` on `/guides/757-electrical-cost-guide/`) are the ones worth answering this week.

## Correction 2 — the 8-word regex returns nothing on young or small properties

`^(\S+\s+){7,}\S+$` is 8+ words. Verified against live properties: works exactly as advertised, but a
site with a few thousand impressions a quarter often has zero queries that long, so the UI just shows
an empty table and the hack looks broken. Step the threshold down (`--min-words 4` or `--min-words 5`)
before concluding a property has no long-tail demand. Verified: the API's `includingRegex` filter
supports `\S` and `\s` (RE2-flavoured), so the expression can be sent as-is — no need to rewrite it as
`[^ ]+`.

## Monthly agency cadence

1. `google-stack gsc sites` — every property, note `permissionLevel` (`siteOwner`/`siteFullUser` only).
2. Per property: `google-stack gsc longtail <site> --days 90 --max-ctr 1.0 --max-position 15`.
2b. `--min-words 4 --max-ctr -1` as a fallback when step 2 is empty.
3. `google-stack gsc audit <site> --days 90` for sitemap errors, low-CTR titles, striking distance.
4. Ship one answer block per page, top 10 by `answer_gap_score`. Re-run in 28 days and diff CTR.

## How to answer the question in the snippet

- H2 = the question, phrased the way people actually typed it (lowercase, conversational is fine).
- First sentence answers it in under 25 words; the paragraph stays under 60.
- Include the local/cost/quantity fact that the query implies (price range, timeframe, city).
- One answer block per question, on the page that already ranks — never a new page for a question
  whose page is already within the top 15.

## Note on "how does ChatGPT answer this?"

Ubersuggest (the Neil Patel link in the original post) is a paid third-party view of AI responses.
Nothing here sends data to it; `longtail` reads only the property's own Search Console data. If AI
answer parity matters, ask the model directly with the same query and compare against the on-page
answer, or use the property's own impression data as the demand signal — that is the ground truth
Google is already reporting.

## Verification log

- `google-stack gsc status` → authenticated, `webmasters` scope, quota project attached.
- Filter round-trips verified on 4 properties: `.*` returns all rows, 2-word and 3-word expressions
  return the expected subsets, 8-word expression returns 0 on properties with no such queries.
- Full run across 53 properties, 2026-12-26.
