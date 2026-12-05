"""Editorial shortlist for the evening health slot."""
from datetime import date
import re

from news_push import _normalized_title

INSURANCE = re.compile(r"医保|医疗保障|长期护理保险|报销|DRG|DIP", re.I)
HEALTH = re.compile(
    r"医院|医共体|医联体|医疗|卫健|卫生|疾控|医改|医务|医师|医生|护士|护理|"
    r"疫苗|传染病|流感|健康风险|健康优先|全民健康|优生优育|药品|药监|药企|创新药|医药|药械|诊疗|就医|用药|接种|"
    r"hospital|health care|healthcare|public health|outbreak|vaccin|health workers?|medical device|drug recall",
    re.I,
)
ROUTINE = re.compile(r"一图(?:读懂|看懂|速览)|图解(?:政策|规划)|政策(?:回顾|汇编|解读)|"
                     r"竞赛|大赛|比赛|义诊|颁奖|表彰|圆满|科普讲座|专家支招|进补|单例|成功救治")
CHANGE = re.compile(r"暂停|停用|召回|短缺|获批|撤回|上线|开通|实施|施行|试点|投入使用|落地|扩围|"
                    r"改革|门诊开放|服务基层|转诊|调价|减负|权益|薪酬|执业|预警|阳性率|流行情况|监测报告|"
                    r"开设.{0,15}门诊|巡回医疗|下沉.{0,10}(?:医师|医生)|新增|增至|增加到|"
                    r"重新开放|关闭|罢工|新规|批准|法律|扩面|发布.*(?:数据|监测|方案|指引|规范)|"
                    r"warning|surveillance|recall|shortage|approv|launch|strike|outbreak|new guidance", re.I)
REACH = re.compile(r"全国|全省|全域|跨省|多地|基层|哨点|多中心|医务人员|患者|居民|"
                   r"national|global|multicountr|patients|health workers", re.I)
INTERNATIONAL = re.compile(r"\b(?:WHO|FDA|EMA|CDC)\b|世界卫生组织|世卫组织", re.I)
TRANSCRIPT_DATE = re.compile(r"(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日[^。！？\n]{0,85}"
                             r"(?:召开|举行)[^。！？\n]{0,65}发布会")


def story(card):
    title = card["title"]
    evidence = card.get("evidence", "")
    return (not ROUTINE.search(title) and bool(HEALTH.search(title) or INSURANCE.search(title)
                                              or ("发布会" in title and HEALTH.search(evidence[:240])))
            and len(evidence) >= 80 and bool(CHANGE.search(title + " " + evidence[:360])))


def stale_transcript(card, as_of):
    if "发布会实录" not in card["title"] and "发布会文字实录" not in card["title"]:
        return False
    match = TRANSCRIPT_DATE.search(card.get("evidence", "")[:500])
    if not match:
        return False
    try:
        event = date(*(int(part) for part in match.groups()))
    except ValueError:
        return False
    return (date.fromisoformat(as_of) - event).days > 3


def shortlist(cards, as_of, *, recent_titles=(), excluded_cards=()):
    today = date.fromisoformat(as_of)
    recent_insurance = sum(bool(INSURANCE.search(title)) for title in recent_titles) >= 2
    seen_titles = {_normalized_title(card["title"]) for card in excluded_cards}
    seen_urls = {card["url"] for card in excluded_cards}
    ranked = []
    for card in cards:
        if card["lane"] != "policy" or not card.get("primary") or not story(card):
            continue
        title = card["title"]
        evidence = card["evidence"]
        age = (today - date.fromisoformat(card["date"])).days
        if not 0 <= age <= 3 or stale_transcript(card, as_of):
            continue
        score = (2 * bool(CHANGE.search(title)) + bool(REACH.search(title + " " + evidence[:360]))
                 + (2 if age == 0 else 1 if age == 1 else 0) + bool(card.get("official")))
        if card.get("international") or INTERNATIONAL.search(title):
            score -= 1
        ranked.append((score, not (recent_insurance and INSURANCE.search(title)), -age, card))
    ranked.sort(key=lambda row: row[:3], reverse=True)
    chosen = []
    for *_, card in ranked:
        key = _normalized_title(card["title"])
        if key not in seen_titles and card["url"] not in seen_urls:
            chosen.append(card)
            seen_titles.add(key)
            seen_urls.add(card["url"])
    return chosen
