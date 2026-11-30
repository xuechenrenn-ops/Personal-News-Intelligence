"""Morning-only policy for ranking, numerical checks and editorial reserves."""
import re
import unicodedata

from experiments.stage2.quality import number_set
from pni import curation


RANK_LANES = """
晨报按候选 topic 评价：骨科 AI、骨科临床/指南和医疗 AI 均属目标。高价值医疗 AI 不因缺少骨科关联而扣相关性分；
考虑临床问题、可迁移的方法和可检验的启发。方法分看设计是否适合问题及证据边界；不以研究类型、样本规模或外部验证作硬门槛。
关注原创研究、真实临床验证、方法创新与有价值的综合证据。possible 是待鉴别材料。逐条返回评分，理由简洁。"""

_PERCENT_RANGE = re.compile(r"(?<![\d.])([+−-]?\d+(?:\.\d+)?)\s*(?:[–—-]|to)\s*([+−-]?\d+(?:\.\d+)?)\s*%", re.I)
_REPEATED_PERCENT = re.compile(r"(?<=%)\s*[-–—]\s*(?=\d+(?:\.\d+)?%)")
_RANGE = re.compile(r"(?<=\d)\s*[-–—]\s*(?=[+−-]?\d)")
_SPACED_SIGN = re.compile(r"(?<![\w\d])([-−–+])\s*(?=\d|\.\d)")
_ONES = "one two three four five six seven eight nine".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORDS = re.compile(r"\b(" + "|".join(_TENS) + r")(?:[- ](" + "|".join(_ONES) + r"))?\b", re.I)


def numbers(text):
    value = unicodedata.normalize("NFKC", text).replace("﹣", "−")
    value = _PERCENT_RANGE.sub(r"\1% 至 \2%", value)
    value = _REPEATED_PERCENT.sub(" 至 ", value)
    value = _RANGE.sub(" 至 ", value)
    value = _SPACED_SIGN.sub(lambda m: "+" if m[1] == "+" else "−", value)
    value = _WORDS.sub(lambda m: str(20 + 10 * _TENS.index(m[1].lower())
                                    + (_ONES.index(m[2].lower()) + 1 if m[2] else 0)), value)
    return number_set(value)


def eligible(card, score):
    dims = score.get("scores", {})
    return (curation.field(card) in curation.SLOT and bool(card.get("original_abstract"))
            and not score.get("unrelated") and dims.get("relevance", 0) >= 3
            and dims.get("methods", 0) >= 2
            and max(dims.get("clinical", 0), dims.get("research", 0)) >= 3)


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
