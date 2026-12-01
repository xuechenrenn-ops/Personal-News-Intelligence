"""Local edition settings. The deployed schedule is configured separately."""
import re

DOMESTIC_EVENT = re.compile(r"国务院|中国(?:央行|政府|内地|多地|市场)|全国(?:人大|政协|实施|部署)|国家(?:发展改革委|统计局|金融监管总局)|"
                            r"商务部(?:会同|公告|发布)|新华社北京|省(?:政府|卫健委|医保局)|应急管理部|"
                            r"\bChina(?:'s)? (?:government|central bank|parliament|cabinet)\b", re.I)


def domestic_event(title):
    return bool(DOMESTIC_EVENT.search(title))

EDITIONS = {
    "morning": {"title": "晨间科研情报", "cron": "30 22 * * *", "tools": 6, "search_limit": 4},
    "evening": {"title": "晚间实时新闻", "cron": "30 11 * * *", "tools": 8},
}

TECH = re.compile(r"半导体|芯片|人工智能|大模型|算力|先进制造|商业航天|科技|新能源|通信网|工业互联网|"
                  r"卫星互联网|万兆光网|6G|5G-A|量子|脑机接口|具身智能|机器人|光刻|晶圆|"
                  r"智能网联|自动驾驶|低空经济|信息无障碍|"
                  r"semiconductor|\bchips?\b|artificial intelligence|\bAI\b|quantum|technology|"
                  r"renewable energ|advanced manufactur|space technolog|\brobot(?:s|ics)?\b|\bNvidia\b|英伟达", re.I)


def news_topic(card):
    if card.get("topic") in {"major", "technology"}:
        return card["topic"]
    return "technology" if TECH.search(card["title"]) or TECH.search(card.get("evidence", "")[:240]) else "major"


def edition_for_cron(cron):
    for edition, config in EDITIONS.items():
        if config["cron"] == cron:
            return edition
    raise ValueError("Unrecognized PNI schedule")
