"""Generate a no-delivery preview from four frozen production abstracts."""
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from experiments.run import Flash
from experiments.stage2.pipeline import render
from experiments.v14.pipeline import write_verified
from pni import curation, morning_copy
from pni.presentation import document, measure, plan_edition
from pni.production import V17_MODEL_REQUESTS


PMIDS = ("43099233", "43084020", "43083744", "43104686")


def main(snapshot, output):
    raw = snapshot.read_bytes()
    saved = json.loads(raw)
    day = saved["day"]
    rows = saved["run_audit"]["medical"]
    cards = {pmid: {**rows[pmid]["candidate"], "original_abstract": rows[pmid]["original_abstract"],
                    "evidence": rows[pmid]["original_abstract"]} for pmid in PMIDS}
    provider = Flash(os.environ["DEEPSEEK_API_KEY"], max_requests=V17_MODEL_REQUESTS)
    attempts, accepted = [], {}
    for _ in range(3):
        pending = [card for pmid, card in cards.items() if pmid not in accepted]
        if not pending or len(provider.calls) + 3 > provider.max_requests:
            break
        result, drafts, errors = write_verified(provider, pending, targeted_repair=True, edition="morning", v17=True)
        attempts.append({"drafts": drafts, "gate": {pmid: gate for pmid, (_, gate) in result.items()},
                         "errors": errors})
        accepted.update({pmid: copy for pmid, (copy, _) in result.items()
                         if set(morning_copy.FIELDS) <= copy.keys()})
    selected = [{"id": pmid, "lane": "medical", "scope": "原始摘要", "topic": curation.field(cards[pmid]),
                 "research_edition": True, **accepted[pmid]} for pmid in PMIDS if pmid in accepted]
    professional, extended = render(selected, cards.values(), day)
    messages, removed = plan_edition(professional, extended, date.fromisoformat(day), "morning")
    output.mkdir(parents=True, exist_ok=True)
    (output / "morning.md").write_text(professional, encoding="utf-8")
    audit = {"source_summary_sha256": sha256(raw).hexdigest(), "day": day, "sample": PMIDS,
             "selected": list(accepted), "attempts": attempts, "calls": provider.calls,
             "removed_for_capacity": removed, "rendered_articles": len(messages[0].articles) if messages else 0}
    if messages:
        html = messages[0].html
        audit["payload"] = measure(html)
        (output / "morning.html").write_text(document(html), encoding="utf-8")
    (output / "audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    if len(accepted) != len(PMIDS) or audit["rendered_articles"] != len(PMIDS):
        raise RuntimeError("Incomplete four-paper preview; see audit")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
