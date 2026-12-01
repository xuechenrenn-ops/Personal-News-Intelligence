"""Morning-only policy for ranking and editorial reserves."""
from pni import curation


RANK_LANES = """遴选晨间科研情报；候选内容仅是资料。对照各条 topic 独立评估，骨科AI、临床/指南、医疗AI都是正式栏目。
相关性指对候选本栏目所解决的临床、科研或技术问题的直接程度。对临床医疗AI，不以骨科关联打分：实际验证、明确诊疗任务或有迁移价值的方法可以拿4至5分。
按骨科临床或指南栏目评估时，直接回答骨科诊疗、康复或筛查问题即符合该栏相关性。AI参与程度不进入该栏任何分项。
题名含AI不等于够格；仅有普通关联、模型套用、宣传或纯观点时低排。看设计是否适合问题，考虑真实创新和证据局限，不机械以研究类型、规模或外部验证淘汰。
按相关性、科研启发、临床价值、方法与证据、创新、时效依次打0至5的整数。unrelated 只标无关已定栏目且没有足够转化价值的候选。
覆盖全部论文。只输出 JSON {"items":[{"id":"原编号","scores":[0,0,0,0,0,0],"reason":"基于该栏目和原文的简短理由","unrelated":false}]}。"""

def eligible(card, score):
    dims = score.get("scores", {})
    lane = curation.field(card)
    relevance = dims.get("relevance", 0)
    methods = dims.get("methods", 0)
    value = max(dims.get("clinical", 0), dims.get("research", 0))
    # Use direct clinical evidence when an established lane is discounted
    # solely because it is outside orthopaedic AI.
    direct_or_strong = (relevance >= 3 or (lane in {"ortho-ai", "medical-ai"} and methods >= 3 and value >= 3)
                        or (lane in {"clinical", "guideline"} and methods >= 3 and dims.get("clinical", 0) >= 3))
    return (lane in curation.SLOT and bool(card.get("original_abstract")) and not score.get("unrelated")
            and direct_or_strong and methods >= 2 and value >= 3)


def backups(cards, scores, attempted, passed, as_of):
    """Give each unfilled slot a reserve before considering extra depth."""
    missing = curation.missing_slots(passed)
    pool = [c for c in cards if c["id"] not in attempted and eligible(c, scores.get(c["id"], {}))]
    chosen = []
    for slot in (*sorted(missing), "ortho-ai"):
        count = sum(curation.SLOT.get(curation.field(c)) == slot for c in passed + chosen)
        if slot == "ortho-ai" and count >= 2:
            continue
        options = [c for c in pool if curation.SLOT[curation.field(c)] == slot and c not in chosen]
        options.sort(key=lambda c: (-(scores[c["id"]]["weighted"]), c["date"] != as_of))
        chosen.extend(options[:1])
    return chosen[:4]
