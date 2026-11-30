"""Reproduce the saved morning candidate snapshot without retrieval or production writes."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path

import requests

from experiments.run import Flash
from experiments.v14.pipeline import prepare_preview
from pni.presentation import Message
from pni.production import FILES, PushPlus, V17_MODEL_REQUESTS, deliver_html, edition_messages


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def replay(snapshot, output):
    original = json.loads(snapshot.read_text(encoding="utf-8"))
    papers = [{**row["candidate"], "original_abstract": row["original_abstract"],
               "evidence": row["original_abstract"]} for row in original["run_audit"]["medical"].values()]
    provider = Flash(os.environ["DEEPSEEK_API_KEY"], max_requests=V17_MODEL_REQUESTS)
    output.mkdir(parents=True, exist_ok=True)
    result = prepare_preview(output / "audit.json", provider, edition="morning", final_edit=True,
                             evaluation=(original["day"], papers, [], {}))
    briefs = {kind: (output / "news-preview" / name).read_text(encoding="utf-8") for kind, name in FILES.items()}
    messages, removed = edition_messages(briefs, original["day"], "morning", result)
    save(output / "audit.json", {**result, "source_summary_sha256": sha256(snapshot.read_bytes()).hexdigest(),
                                 "input_count": len(papers), "model_calls": len(provider.calls),
                                 "rendered_articles": [len(x.articles) for x in messages], "removed": removed})
    if len(messages) == 1:
        message = messages[0]
        (output / "morning.html").write_bytes(message.html.encode("utf-8"))
        save(output / "manifest.json", {"day": original["day"], "title": message.title,
                                        "sha256": sha256(message.html.encode("utf-8")).hexdigest(),
                                        "articles": len(message.articles)})
    print(json.dumps({"input_count": len(papers), "model_calls": len(provider.calls), "counts": result["counts"],
                      "selection": result["selection"], "rendered": [len(x.articles) for x in messages]},
                     ensure_ascii=False))


def send(artifact, approval, output):
    expected = json.loads(approval.read_text(encoding="utf-8"))
    html, manifest = reviewed(artifact, expected)
    if manifest["sha256"] != expected["sha256"]:
        raise RuntimeError("Reviewed single morning payload does not match")
    _deliver(html, manifest, output)


def reviewed(artifact, expected):
    manifest = json.loads((artifact / "manifest.json").read_text(encoding="utf-8"))
    if (manifest["sha256"] != expected["source_sha256"] or
            sha256((artifact / "morning.html").read_bytes()).hexdigest() != expected["source_sha256"]):
        raise RuntimeError("Review source does not match")
    briefs = {kind: (artifact / "news-preview" / name).read_text(encoding="utf-8") for kind, name in FILES.items()}
    for old, new in expected["edits"]:
        if briefs["professional"].count(old) != 1:
            raise RuntimeError("Reviewed text does not uniquely match source")
        briefs["professional"] = briefs["professional"].replace(old, new, 1)
    audit = json.loads((artifact / "audit.json").read_text(encoding="utf-8"))
    messages, removed = edition_messages(briefs, manifest["day"], "morning", audit)
    if removed or len(messages) != 1 or len(messages[0].articles) != manifest["articles"]:
        raise RuntimeError("Review changed coverage or payload size")
    html = messages[0].html.encode("utf-8")
    return html, {**manifest, "sha256": sha256(html).hexdigest()}


def _deliver(html, manifest, output):
    sender = PushPlus(os.environ["PUSHPLUS_TOKEN"], os.environ.get("PUSHPLUS_ACCESS_KEY", ""),
                      os.environ.get("PUSHPLUS_SECRET_KEY", ""))
    if not sender.token or os.environ.get("GITHUB_RUN_ATTEMPT") != "1":
        raise RuntimeError("Missing PushPlus token or this is a repeated job attempt")
    claim = requests.post(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/git/refs",
                          headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"]},
                          json={"ref": "refs/tags/pni-morning-special-20261130-send",
                                "sha": os.environ["GITHUB_SHA"]}, timeout=15, allow_redirects=False)
    if claim.status_code != 201:
        raise RuntimeError(f"Single-send claim denied (HTTP {claim.status_code})")
    output.mkdir(parents=True, exist_ok=True)
    batch = {"mode": "morning_special_acceptance", "lanes": {}}

    class Receipt:
        data = {}

        def save(self):
            save(output / "delivery.json", batch)

    message = Message("【晨报专项验收】" + manifest["title"], html.decode("utf-8"), ())
    deliver_html(Receipt(), batch, manifest["day"], [message], [], [], sender)
    print(json.dumps(batch, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("replay", "review", "send"))
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--approval", type=Path)
    args = parser.parse_args()
    if args.mode == "replay":
        replay(args.input, args.output)
    elif args.mode == "review":
        payload, manifest = reviewed(args.input, json.loads(args.approval.read_text(encoding="utf-8")))
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / "morning.html").write_bytes(payload)
        save(args.output / "manifest.json", manifest)
    else:
        send(args.input, args.approval, args.output)
