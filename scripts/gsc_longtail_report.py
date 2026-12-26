"""Generate GEO answer-gap reports for every Search Console property this account owns."""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/home/zoth/NullAITech/google-stack-hub/src")
from google_stack_hub import gsc  # noqa: E402

OUT = Path("/home/zoth/NullAITech/google-stack-hub/reports")
OUT.mkdir(parents=True, exist_ok=True)
DAYS = 180


def slug(site: str) -> str:
    s = site.replace("sc-domain:", "").replace("https://", "").replace("http://", "")
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def render(site: str, res4: dict, res8: dict) -> str:
    t = res4["totals"]
    lines = [
        f"# GEO answer-gap report — {site}",
        "",
        f"Window: {res4['startDate']} to {res4['endDate']} | generated {datetime.now().date().isoformat()}",
        f"Regex: `{res4['regex']}` (>= {res4['min_words']} words)",
        "",
        f"- questions matched: **{res4['count']}** across {t['pages']} pages"
        f"{' (row cap hit — raise --rows)' if res4['truncated'] else ''}",
        f"- impressions: **{t['impressions']}** | clicks: **{t['clicks']}** | CTR: **{t['ctr_pct']}%**",
        f"- 8+ word questions: **{res8['count']}**",
        "",
    ]
    if res4["answer_gaps"]:
        lines += ["## True answer gaps — page visible (position <= 15), nobody clicks", "",
                  "| impressions | CTR | position | page | question |", "| --- | --- | --- | --- | --- |"]
        for q in res4["answer_gaps"][:15]:
            page = q["page"].replace("https://", "").replace("http://", "")
            lines.append(f"| {q['impressions']} | {q['ctr_pct']}% | {q['position']} | {page} | {q['query']} |")
        lines.append("")
    else:
        lines += ["## True answer gaps", "", "None in this window — nothing ranks inside position 15 with unanswered demand.", ""]
    if res4["ranking_gaps"]:
        lines += ["## Ranking gaps — buried (position 16+), fix depth before copy", "",
                  "| impressions | CTR | position | page | question |", "| --- | --- | --- | --- | --- |"]
        for q in res4["ranking_gaps"][:15]:
            page = q["page"].replace("https://", "").replace("http://", "")
            lines.append(f"| {q['impressions']} | {q['ctr_pct']}% | {q['position']} | {page} | {q['query']} |")
        lines.append("")
    if res4["by_page"]:
        lines += ["## Where the questions land", "", "| impressions | questions | best position | page |", "| --- | --- | --- | --- |"]
        for p in res4["by_page"][:10]:
            page = p["page"].replace("https://", "").replace("http://", "")
            lines.append(f"| {p['impressions']} | {p['questions']} | {p['best_position']} | {page} |")
        lines.append("")
    lines += ["## Assignable fixes", ""] + [f"{i}. {r}" for i, r in enumerate(res4["recommendations"][:12], 1)]
    if res8["questions"]:
        lines += ["", "## 8+ word questions (the exact playbook filter)", ""]
        for q in res8["questions"][:15]:
            lines.append(f"- {q['impressions']} imp, {q['ctr_pct']}% CTR, pos {q['position']} — {q['query']}")
    lines += ["", "---", "Regenerate: `google-stack gsc longtail " + site + f" --days {DAYS} --min-words 4 --max-ctr -1 --rows 1000`", ""]
    return "\n".join(lines)


sites = [s["siteUrl"] for s in gsc.gsc_list_sites()["sites"] if s["permissionLevel"] in ("siteOwner", "siteFullUser")]
summary = []
for site in sites:
    try:
        r4 = gsc.gsc_long_tail_queries(site, days=DAYS, min_words=4, min_impressions=1, max_ctr_pct=None, row_count=25000)
        r8 = gsc.gsc_long_tail_queries(site, days=DAYS, min_words=8, min_impressions=1, max_ctr_pct=None, row_count=25000)
    except Exception as exc:  # noqa: BLE001
        print(f"{site:40} ERROR {exc}")
        continue
    f = OUT / f"{slug(site)}.md"
    f.write_text(render(site, r4, r8), encoding="utf-8")
    (OUT / f"{slug(site)}.json").write_text(json.dumps({"four_plus_words": r4, "eight_plus_words": r8}, indent=2), encoding="utf-8")
    summary.append({
        "site": site, "questions_4w": r4["count"], "questions_8w": r8["count"],
        "impressions": r4["totals"]["impressions"], "clicks": r4["totals"]["clicks"],
        "answer_gaps": len(r4["answer_gaps"]), "report": f.name,
    })
    print(f"{site:40} 4w={r4['count']:5} 8w={r8['count']:4} imp={r4['totals']['impressions']:7} ansgaps={len(r4['answer_gaps']):3}")

summary.sort(key=lambda x: (-x["impressions"], -x["questions_4w"]))
lines = ["# Search Console GEO answer-gap sweep", "",
         f"Generated {datetime.now().date().isoformat()} | window {DAYS} days | {len(summary)} properties", "",
         "| property | 4+ word q | 8+ word q | impressions | clicks | true answer gaps | report |",
         "| --- | --- | --- | --- | --- | --- | --- |"]
for s in summary:
    lines.append(f"| {s['site']} | {s['questions_4w']} | {s['questions_8w']} | {s['impressions']} | {s['clicks']} | {s['answer_gaps']} | [{s['report']}]({s['report']}) |")
lines += ["", "Properties with zero rows simply have no 4+ word query in this window (young properties still accumulating impressions).", ""]
(OUT / "SUMMARY.md").write_text("\n".join(lines), encoding="utf-8")
print("\nwrote", OUT / "SUMMARY.md")
