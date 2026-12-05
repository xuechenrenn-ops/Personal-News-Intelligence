from unittest import TestCase

from experiments.v15.sources import SearchFetch, enrich_news, evening_supplements
from pni.evening_health import shortlist


DAY = "2026-12-04"


def card(headline, *, key, day=DAY, **fields):
    return {"id": key, "title": headline, "date": day, "lane": "policy", "primary": True,
            "url": "https://www.chinanews.com.cn/" + key, "evidence": "报道交代了制度适用范围、实施阶段与涉及机构。" * 5,
            **fields}


class EveningHealthTest(TestCase):
    def test_recent_insurance_breaks_ties_but_does_not_block_stronger_insurance(self):
        policy = card("全国医保支付新规实施", key="insurance", official=True)
        hospital = card("全省公立医院改革试点落地", key="hospital", official=True)
        history = ("全国医保支付办法调整", "跨省异地就医医保报销")
        self.assertEqual(shortlist([policy, hospital], DAY, recent_titles=history), [hospital, policy])
        old = {**hospital, "date": "2026-12-02"}
        self.assertEqual(shortlist([policy, old], DAY, recent_titles=history)[0], policy)
        self.assertEqual(shortlist([policy], DAY, recent_titles=history), [policy])

    def test_fresh_substantive_international_news_can_compete(self):
        international = card("WHO issues global public health warning", key="who", international=True)
        local = card("地方医疗保障政策解读", key="recap")
        future = card("全国医疗服务改革落地", key="future", day="2026-12-05")
        marketing = card("医院义诊比赛获奖", key="noise")
        self.assertEqual(shortlist([local, international, future, marketing], DAY), [international])

    def test_press_conference_can_qualify_with_specific_health_changes(self):
        item = card("省政府举行年度系列新闻发布会", key="provincial")
        item["evidence"] = "卫生部门介绍基层药品配备，把社区卫生服务中心的药品种类增加到数百种。发布会还介绍了慢病随访、家庭医生长期上门服务和社区就医的具体办理渠道。" * 2
        self.assertEqual(shortlist([item], DAY), [item])

    def test_health_does_not_take_article_already_ranked_for_another_section(self):
        hospital = card("公立医院改革试点落地", key="hospital")
        world = {**hospital, "id": "general", "lane": "world", "title": "某省开展公立医院改革试点"}
        self.assertEqual(shortlist([hospital], DAY, excluded_cards=[world]), [])

    def test_new_listing_date_does_not_refresh_old_press_conference(self):
        item = card("《医疗保障基金使用监督管理条例实施细则》新闻发布会实录", key="archive", official=True)
        item["evidence"] = ("2026年3月31日上午，国家医保局召开《医疗保障基金使用监督管理条例实施细则》新闻发布会。"
                            "发布会交代了细则适用范围和执法要求，细则将于2026年4月1日起施行。")
        self.assertEqual(shortlist([item], DAY), [])
        item["evidence"] = item["evidence"].replace("3月31日", "12月3日")
        self.assertEqual(shortlist([item], DAY), [item])

    def test_new_search_uses_one_call_and_needs_verified_source_body(self):
        article = card("五部门开展银龄医务人员服务基层行动", key="medical")

        def transport(url, headers, payload):
            if url.endswith("/search"):
                self.assertLessEqual(len(payload["query"]), 128)
                result = {"title": article["title"], "url": article["url"],
                          "date": "2026-12-03T18:30:00Z", "summary": article["evidence"], "snippet": "短摘要"}
                return {"results": [{**result, "date": "2026-12-04T12:30:00Z"}, result]}
            return {"content": article["evidence"] * 3}

        tools = SearchFetch({}, 2, transport=transport)
        rows, _ = evening_supplements(tools, DAY, set(), {"policy"})
        self.assertEqual(len(tools.calls), 1)
        self.assertFalse(rows[0]["official"])
        self.assertEqual(rows[0]["date"], DAY)
        self.assertEqual(rows[0]["evidence"], article["evidence"])
        self.assertTrue(rows[0]["requires_body"])
        enrich_news(tools, rows)
        self.assertNotIn("requires_body", rows[0])
        self.assertEqual(rows[0]["source_scope"], "报道正文节选")

    def test_health_search_cannot_remove_same_url_from_other_sections(self):
        article = card("五部门开展银龄医务人员服务基层行动", key="overlap")
        result = {"title": article["title"], "url": article["url"], "date": DAY, "snippet": article["evidence"]}
        tools = SearchFetch({}, 2, transport=lambda *_: {"results": [result, result]})
        rows, _ = evening_supplements(tools, DAY, set(), {"policy", "domestic"})
        self.assertEqual([r["lane"] for r in rows], ["policy", "world"])
