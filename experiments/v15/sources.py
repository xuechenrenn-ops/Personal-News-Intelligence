"""Bounded DeepSeek tools. Search results are leads and Fetch is limited to public sources."""
from datetime import date, datetime, time, timedelta
import re
from urllib.parse import urlsplit

from experiments.discover import CST
from experiments.run import api_json
from experiments.stage2.channels import hints

TOOL_PRICE = 5_000  # Historical experiment compatibility; production does not use cost accounting.
MAX_TOOLS = 8
NEWS = ("chinanews.com.cn", "bbc.co.uk", "bbc.com", "aljazeera.com", "nhsa.gov.cn",
        "nhc.gov.cn", "nmpa.gov.cn", "gov.cn", "miit.gov.cn", "xinhuanet.com", "news.cn", "people.com.cn",
        "reuters.com", "apnews.com", "who.int", "un.org", "europa.eu")
DOMESTIC = ("gov.cn", "chinanews.com.cn", "xinhuanet.com", "news.cn", "people.com.cn")
POLICY_SITES = ("nhsa.gov.cn", "nhc.gov.cn", "nmpa.gov.cn", "gov.cn")
HEALTH_OFFICIAL = (*POLICY_SITES, "chinacdc.cn", "who.int", "fda.gov", "ema.europa.eu")
HEALTH_SITES = (*HEALTH_OFFICIAL, *NEWS, "chinanews.com")
HEALTH_INTERNATIONAL = ("who.int", "fda.gov", "ema.europa.eu", "bbc.co.uk", "bbc.com",
                        "reuters.com", "apnews.com", "aljazeera.com")
FUNDING = ("nsfc.gov.cn",)
MEETINGS = ("sportsmed.org", "aaos.org", "esska.org", "coa.org.cn")
NOTICE = re.compile(r"申报|指南|征集|submission|registration|annual meeting|congress|会议|年会", re.I)
FUNDING_SCOPE = re.compile(r"骨科|运动系统|医学科学|医学人工智能|H06|临床医学", re.I)


def on_site(url, sites):
    if not isinstance(url, str):
        return False
    try:
        u = urlsplit(url)
        host = u.hostname or ""
        return u.scheme == "https" and not u.username and not u.password and u.port in (None, 443) and any(
            host == site or host.endswith("." + site) for site in sites)
    except ValueError:
        return False


class SearchFetch:
    def __init__(self, headers, requests, transport=api_json):
        if type(requests) is not int or not 0 <= requests <= MAX_TOOLS:
            raise ValueError("Invalid tool allotment")
        self.headers = headers
        self.limit = requests
        self.transport = transport
        self.calls = []

    def call(self, name, payload):
        if len(self.calls) >= self.limit:
            return {}
        entry = {"tool": name, "status": "pending"}
        self.calls.append(entry)
        try:
            result = self.transport("https://api.deepseek.com/v1/tools/" + name, self.headers, payload)
        except RuntimeError as exc:
            entry["status"] = str(exc) if re.fullmatch(r"HTTP_\d+", str(exc)) else "transport_error"
            return {}
        if not isinstance(result, dict):
            entry["status"] = "malformed_response"
            return {}
        useful = result.get("results") if name == "search" else result.get("content")
        entry["status"] = "ok" if useful else "empty"
        return result

    def search(self, query):
        return self.call("search", {"query": query, "count": 8, "need_content": False}).get("results", [])

    def fetch(self, url, sites):
        if not on_site(url, sites):
            return ""
        result = self.call("fetch", {"url": url})
        return excerpt(result.get("content", ""), result.get("title", ""))


def excerpt(content, title):
    if not isinstance(content, str):
        return ""
    lines = [
        re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", line.strip())
        for line in content.splitlines()
        if len(line.strip()) >= 55 and not line.lstrip().startswith(("#", "![", "[", "* "))
    ]
    return "\n".join(line for line in lines if line.strip() != title)[:2200]


def academic(tools, as_of, verify):
    lower = date.fromisoformat(as_of) - timedelta(days=21)
    rows = tools.search(f"骨科 骨折 脊柱 手术规划 智能康复 machine learning prediction OR multimodal OR 外部验证 lang:zh,en after:{lower}")
    pmids, dois = hints([{"url": row.get("url"), "title": row.get("title"),
                         "content": row.get("snippet")} for row in rows if isinstance(row, dict)])
    cards = []
    for key, values in (("pmid", pmids), ("doi", dois)):
        for value in sorted(values)[:4]:
            try:
                item = verify({key: value})
            except (OSError, RuntimeError, TypeError, ValueError, KeyError):
                continue
            if item and lower <= date.fromisoformat(item["date"]) <= date.fromisoformat(as_of):
                cards.append({**item, "channels": ["deepseek-search"]})
    return cards, {"results": len(rows), "identifiers": len(pmids) + len(dois),
                   "verified": [card["id"] for card in cards]}


def enrich_news(tools, cards):
    trace = []
    for card in cards:
        url = card["url"]
        data = tools.fetch(url, HEALTH_SITES if card.get("lane") == "policy" else NEWS)
        if len(data) >= 160 and (card.get("requires_body") or not card.get("official")
                                  or len(data) > len(card.get("evidence", ""))):
            card["evidence"] = data
            card["source_scope"] = "报道正文节选"
            card.pop("requires_body", None)
        trace.append({"id": card["id"], "body_chars": len(data)})
    return trace


def evening_supplements(tools, as_of, seen_urls, missing):
    """Run at most one targeted search per missing evening section."""
    day = date.fromisoformat(as_of)
    health_cutoff = min(datetime.now(CST), datetime.combine(day, time(19, 30), CST))
    cards = []
    result_count = 0
    queries = {
        "policy": ("医院 医疗服务 医师 疾控 药品 site:gov.cn OR site:news.cn OR site:chinanews.com.cn OR site:who.int "
                   f"after:{day - timedelta(days=3)} before:{day + timedelta(days=1)}", HEALTH_SITES),
        "major": (f"国内外 重大事件 公共卫生 重要决定 lang:zh,en after:{day - timedelta(days=3)}", NEWS),
        "domestic": (f"中国 国内 国务院 民生 社会 重要政策 公共事件 新进展 after:{day - timedelta(days=3)}", DOMESTIC),
        "technology": (f"人工智能 芯片 科技产业 重大进展 lang:zh,en after:{day - timedelta(days=3)}", NEWS),
    }
    for lane in ("policy", "domestic", "major", "technology"):
        if lane not in missing:
            continue
        query, sites = queries[lane]
        # Medical discovery must not consume an event from another section's search.
        lane_urls = seen_urls.copy() if lane == "policy" else seen_urls
        rows = tools.search(query)
        result_count += len(rows)
        for row in rows:
            if not isinstance(row, dict):
                continue
            title, url = row.get("title"), row.get("url")
            if not isinstance(title, str) or not isinstance(url, str) or url in lane_urls or not on_site(url, sites):
                continue
            raw_date = str(row.get("date") or "")
            try:
                if lane == "policy" and "T" in raw_date:
                    timestamp = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                    timestamp = timestamp.astimezone(CST) if timestamp.tzinfo else timestamp.replace(tzinfo=CST)
                    if not timedelta(0) <= health_cutoff - timestamp <= timedelta(hours=72):
                        continue
                    published = timestamp.date()
                else:
                    published = date.fromisoformat(raw_date[:10])
            except ValueError:
                continue
            raw_evidence = str(row.get("content") or (row.get("summary") if lane == "policy" else "")
                               or row.get("snippet") or "")
            evidence = excerpt(raw_evidence, title)[:720] or re.sub(r"\s+", " ", raw_evidence).strip()[:720]
            if not day - timedelta(days=3) <= published <= day or len(evidence) < 20:
                continue
            policy = lane == "policy"
            official = policy and on_site(url, HEALTH_OFFICIAL)
            cards.append({"id": ("POL-" if policy else "EVT-") + re.sub(r"\W+", "", url)[-12:],
                          "lane": "policy" if policy else "world", "title": title,
                          "source": urlsplit(url).hostname or "", "date": published.isoformat(), "url": url,
                          "primary": True, "official": official, "evidence": evidence,
                          "source_scope": "官方搜索线索" if official else "DeepSeek Search 节选",
                          **({"requires_body": True, "international": on_site(url, HEALTH_INTERNATIONAL)} if policy else {}),
                          "domestic_search": lane == "domestic"})
            lane_urls.add(url)
    return cards, {"results": result_count, "added": len(cards), "missing": sorted(missing)}


def evening_events(tools, as_of, seen_urls):
    """Compatibility wrapper for historical experiments."""
    return evening_supplements(tools, as_of, seen_urls, {"major", "technology"})


def alerts(tools, as_of, old):
    """Separate the two discovery queries to retain domestic and society coverage."""
    day = date.fromisoformat(as_of)
    lower = day - timedelta(days=21)
    collections = (
        ("国自然动态", FUNDING, tools.search(f"医学科学部 项目指南 申报 site:nsfc.gov.cn after:{lower}")),
        ("会议公告", MEETINGS, tools.search("orthopaedic sports medicine annual meeting registration site:sportsmed.org")),
    )
    matches = []
    for kind, sites, rows in collections:
        for row in rows:
            if not isinstance(row, dict):
                continue
            title, url = row.get("title"), row.get("url")
            if (not isinstance(title, str) or not NOTICE.search(title) or not on_site(url, sites)
                    or "url:" + url.casefold() in old):
                continue
            stamp = str(row.get("date") or "")[:10]
            try:
                published = date.fromisoformat(stamp)
            except ValueError:
                continue
            if lower <= published <= day and (kind != "国自然动态" or FUNDING_SCOPE.search(title)):
                matches.append({"title": title, "url": url, "date": stamp, "kind": kind})
    return matches[:2], sum(len(rows) for _, _, rows in collections)


AOSSM_CALENDAR = "https://events.sportsmed.org/am2023/about-the-meeting/future-meeting-dates"
AOSSM_ENTRY = re.compile(
    r"<h[23][^>]*>\s*Annual Meeting (20\d{2})\s*</h[23]>\s*"
    r"<p[^>]*>\s*(?:<strong>)?([A-Z][a-z]+)\s+(\d{1,2})[-–]\d{1,2},\s*\1",
    re.I,
)


def aossm_calendar(as_of, *, state=None):
    """Read the society's official meeting dates. Announce only near-term events."""
    from datetime import datetime
    import requests

    source = "calendar:aossm"
    if state and state.status(source):
        return [], {"status": "cooldown"}
    try:
        response = requests.get(AOSSM_CALENDAR, timeout=8, allow_redirects=False)
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError("Unsupported response")
        found = []
        for year, month, day in AOSSM_ENTRY.findall(response.text):
            stamp = datetime.strptime(f"{month} {day} {year}", "%B %d %Y").date()
            found.append(stamp)
        if state:
            state.record(source, bool(found))
        current = date.fromisoformat(as_of)
        upcoming = [{"title": "AOSSM 年度会议", "url": AOSSM_CALENDAR, "date": d.isoformat(), "kind": "会议提醒"}
                    for d in sorted(set(found)) if 0 <= (d - current).days <= 90]
        return upcoming, {"status": "ok", "dated_entries": len(found),
                          "next_meeting": min((d.isoformat() for d in found if d >= current), default=None)}
    except (requests.RequestException, ValueError) as exc:
        code = getattr(getattr(exc, "response", None), "status_code", None)
        if state:
            state.record(source, False, code in {401, 403, 429})
        return [], {"status": code or type(exc).__name__}
