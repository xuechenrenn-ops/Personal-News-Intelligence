import unittest

from experiments.stage2.quality import verify_fact
from experiments.v14.pipeline import formatted_copy
from pni.morning import numbers


class MorningTests(unittest.TestCase):
    def test_saved_study_number_formats(self):
        source = "SMD - 0.12 (95% CI -0.61 to 0.36); retear 18%-8%; twenty-two studies."
        draft = "手术时间SMD -0.12（95% CI -0.61至0.36），再撕裂率18%降至8%，共22项研究。"
        self.assertFalse(verify_fact(draft, source))
        self.assertTrue(verify_fact(draft, source, numbers=numbers))
        for wrong in (draft.replace("-0.12", "0.12"), draft.replace("8%", "9%"),
                      draft.replace("22项", "23项")):
            self.assertFalse(verify_fact(wrong, source, numbers=numbers))
        self.assertTrue(numbers("54%至69%") <= numbers("54–69%"))

    def test_verified_analysis_is_separate_and_optional(self):
        card = {"title": "Shoulder study", "lane": "medical"}
        draft = {"result": "共纳入22项研究。", "insight": "可比较不同中心的筛查一致性。",
                 "clinical": "评估结果仅适用于现有观察人群。",
                 "refs": {k: ["u"] for k in ("result", "insight", "clinical")}}
        kept, trace = formatted_copy(card, draft, {"result", "insight"},
                                     {"u": "Twenty-two studies were included."}, morning=True)
        self.assertEqual(set(kept), {"result", "insight"})
        self.assertEqual(trace["clinical"], "semantic_verification_failed")
