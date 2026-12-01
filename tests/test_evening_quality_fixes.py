"""Regression tests for the evening content-quality fixes (2026-11-27).

Driven by the REAL round4-evening artifacts that exposed the defects:
- 3 of 6 generated rows were the input packet echoed back (core_field_missing)
- an HTTP 404 Fetch was billed CNY 0.005 although only successful requests are
  billed ("每 1,000 次成功请求 5元")
- channel_contribution was empty for news (no `channels` field)
- generation raw content was not persisted

Nothing here calls the network: model and tool layers are stubbed with the
real response shapes taken from references/live-run/round4-evening/.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from experiments.v14.pipeline import (evening_policy_refill_candidates, evening_refill_candidates, is_input_echo,
                                      unsupported_news_status)
from experiments.v15.sources import SearchFetch, evening_supplements

DRAFTS = json.loads(Path(__file__).with_name("fixtures").joinpath(
    "cloud_regressions.json").read_text(encoding="utf-8"))["round4_drafts"]

# Real round4 rows: input echoes vs real drafts.
ECHO_W1O1 = DRAFTS["W-1-O1"]
ECHO_G22 = DRAFTS["G2-2"]
ECHO_G42 = DRAFTS["G4-2"]
OK_G27 = DRAFTS["G2-7"]
OK_POLICY = DRAFTS["policy-O1"]


class EchoDetection(TestCase):
    def test_round4_echo_rows_are_detected(self):
        """The 3 real round4 input echoes must be recognised."""
        for row in (ECHO_W1O1, ECHO_G22, ECHO_G42):
            self.assertTrue(is_input_echo(row),
                            "round4 echo must be detected: %s" % sorted(row))

    def test_round4_real_drafts_are_not_flagged(self):
        for row in (OK_G27, OK_POLICY):
            self.assertFalse(is_input_echo(row),
                             "real draft must not be flagged: %s" % sorted(row))

    def test_requires_evidence_and_type_and_no_output_field(self):
        self.assertTrue(is_input_echo({"id": "x", "type": "world",
                                       "evidence": {"s": "y"}, "title": "t"}))
        self.assertFalse(is_input_echo({"id": "x", "type": "world",
                                        "evidence": {"s": "y"}, "summary": "有内容"}))
        self.assertFalse(is_input_echo({"id": "x", "summary": "s"}))
        self.assertFalse(is_input_echo("not-a-dict"))


class EchoRetry(TestCase):
    def _run_generate_with_echo(self, retried):
        """Drive write_verified with a scripted provider that echoes first."""
        from experiments.v14.pipeline import write_verified

        class Scripted:
            def __init__(self):
                self.calls = []
            def __call__(self, phase, prompt, candidates, *, thinking=False,
                         max_tokens=0):
                self.calls.append((phase, [c["id"] for c in candidates]))
                if phase == "v14-generate":
                    return [dict(ECHO_G22), dict(OK_G27)]
                return retried

        card_a = {"id": "G2-2", "lane": "world", "title": "配备星链终端", "date": "2026-11-27",
                  "evidence": "中新网11月27日电 乌克兰无人艇袭击俄方舰船。"}
        card_b = {"id": "G2-7", "lane": "world", "title": "欧盟货物贸易", "date": "2026-11-27",
                  "evidence": "今年三季度欧盟货物贸易进口总额7300亿欧元。"}
        provider = Scripted()
        data, proposals, failures = write_verified(
            provider, [card_a, card_b], v17=True, edition="evening")
        return data, proposals, failures, provider

    def test_echo_is_retried_once_and_recovered(self):
        retried = [{"id": "G2-2", "summary": "发生了什么。", "why": "值得关注。"
                     , "impact": "实际影响。", "refs": {"summary": ["s"]}}]
        data, proposals, failures, provider = self._run_generate_with_echo(retried)
        self.assertIn("G2-2", proposals, "recovered row must be kept")
        self.assertEqual(proposals["G2-2"].get("summary"), "发生了什么。")
        phases = [p for p, _ in provider.calls]
        self.assertIn("v14-generate-echo-retry", phases, "retry must run once")
        retry_calls = [ids for p, ids in provider.calls if p == "v14-generate-echo-retry"]
        self.assertEqual(retry_calls, [["G2-2"]], "retry must target only the echoed ids")

    def test_unrecovered_echo_is_dropped_not_treated_as_draft(self):
        retried = [dict(ECHO_G22)]  # echoes again
        data, proposals, failures, provider = self._run_generate_with_echo(retried)
        self.assertNotIn("G2-2", proposals,
                         "still-echoed row must not become a draft")
        self.assertIn("G2-7", proposals)

    def test_no_retry_when_no_echo(self):
        from experiments.v14.pipeline import write_verified

        class Scripted:
            def __init__(self):
                self.calls = []
            def __call__(self, phase, prompt, candidates, **kwargs):
                self.calls.append(phase)
                return [{"id": c["id"], "summary": "s", "why": "w", "impact": "i",
                         "refs": {"summary": ["s"]}} for c in candidates]

        card = {"id": "G1", "lane": "world", "title": "t", "date": "2026-11-27",
                "evidence": "e"}
        provider = Scripted()
        write_verified(provider, [card], v17=True, edition="evening")
        self.assertNotIn("v14-generate-echo-retry", provider.calls,
                         "retry must not run when the first pass is clean")


class FetchAudit(TestCase):
    def test_http_error_is_recorded_without_cost_fields(self):
        def fail(url, headers, payload):
            raise RuntimeError("HTTP_404")
        tools = SearchFetch({"Authorization": "Bearer x"}, 5, transport=fail)
        tools.fetch("https://www.aljazeera.com/a", ("aljazeera.com",))
        entry = tools.calls[-1]
        self.assertEqual(entry["status"], "HTTP_404")
        self.assertFalse(any("cny" in key or "cost" in key for key in entry))

    def test_transport_error_is_not_billed(self):
        def fail(url, headers, payload):
            raise RuntimeError("boom")
        tools = SearchFetch({"Authorization": "Bearer x"}, 5, transport=fail)
        tools.fetch("https://www.aljazeera.com/a", ("aljazeera.com",))
        self.assertEqual(tools.calls[-1]["status"], "transport_error")

    def test_successful_request_is_recorded(self):
        def ok(url, headers, payload):
            return {"content": "x" * 200, "title": "t"}
        tools = SearchFetch({"Authorization": "Bearer x"}, 5, transport=ok)
        tools.fetch("https://www.aljazeera.com/a", ("aljazeera.com",))
        entry = tools.calls[-1]
        self.assertEqual(entry["status"], "ok")
        self.assertFalse(any("cny" in key or "cost" in key for key in entry))

    def test_empty_200_is_still_a_successful_request(self):
        def empty(url, headers, payload):
            return {"content": "", "title": ""}
        tools = SearchFetch({"Authorization": "Bearer x"}, 5, transport=empty)
        tools.fetch("https://www.aljazeera.com/a", ("aljazeera.com",))
        entry = tools.calls[-1]
        self.assertEqual(entry["status"], "empty")

    def test_off_site_fetch_is_never_sent(self):
        def ok(url, headers, payload):
            return {"content": "x" * 200}
        tools = SearchFetch({"Authorization": "Bearer x"}, 5, transport=ok)
        self.assertEqual(tools.fetch("https://evil.example.com/a", ("aljazeera.com",)), "")
        self.assertEqual(tools.calls, [], "off-site url must not consume a call")


class EveningGapRecovery(TestCase):
    def test_intended_appeal_cannot_be_reported_as_already_filed(self):
        evidence = "His lawyers say he will appeal to the highest court."
        self.assertTrue(unsupported_news_status("辩护方已启动最高一级司法救济。", evidence))
        self.assertFalse(unsupported_news_status("辩护方表示将提出上诉。", evidence))

    def test_failed_major_keeps_major_and_technology_backups_eligible(self):
        cards = [
            {"id": "kept", "lane": "world", "title": "重大国际事件", "date": "2026-11-29"},
            {"id": "failed", "lane": "world", "title": "另一重大事件", "date": "2026-11-29"},
            {"id": "backup", "lane": "world", "title": "第三项重大国际事件", "date": "2026-11-29"},
            {"id": "tech", "lane": "world", "title": "人工智能芯片取得新进展", "date": "2026-11-29"},
        ]
        results = {"kept": ({"summary": "已核验"}, {}), "failed": ({}, {})}
        remaining = evening_refill_candidates(cards, ["kept", "failed"], results)
        self.assertEqual({row["id"] for row in remaining}, {"backup", "tech"})

    def test_missing_policy_uses_bounded_official_search(self):
        class Tools:
            def __init__(self):
                self.queries = []
            def search(self, query):
                self.queries.append(query)
                return [{"title": "国家医保局发布医疗服务新规", "url": "https://www.nhsa.gov.cn/art/x",
                         "date": "2026-11-29", "snippet": "新规明确全国医疗服务办理要求、实施时间、适用机构、患者查询渠道和后续配套安排，并要求各地按期落实。"}]
        tools = Tools()
        cards, trace = evening_supplements(tools, "2026-11-29", set(), {"policy"})
        self.assertEqual(len(tools.queries), 1)
        self.assertEqual(cards[0]["lane"], "policy")
        self.assertTrue(cards[0]["official"])
        self.assertEqual(trace["added"], 1)

    def test_failed_policy_uses_one_untried_recent_backup(self):
        cards = [
            {"id": "failed", "lane": "policy", "date": "2026-11-29"},
            {"id": "older", "lane": "policy", "date": "2026-11-27"},
            {"id": "newer", "lane": "policy", "date": "2026-11-28"},
        ]
        self.assertEqual(
            [row["id"] for row in evening_policy_refill_candidates(cards, {"failed": ({}, {})})],
            ["newer"],
        )
        incomplete = {"failed": ({"summary": "已核验"}, {})}
        self.assertEqual([row["id"] for row in evening_policy_refill_candidates(cards, incomplete)], ["newer"])
        complete = {"failed": ({"summary": "已核验", "why": "背景已核验", "impact": "影响已核验"}, {})}
        self.assertEqual(evening_policy_refill_candidates(cards, complete), [])


class ChannelContributionAudit(TestCase):
    def test_news_without_channels_uses_source(self):
        from tests.test_editions import replay
        with TemporaryDirectory() as t:
            result, _ = replay(Path(t), "evening")
        contribution = result["run_audit"]["channel_contribution"]
        self.assertTrue(contribution, "news channels must be recorded via source")
        self.assertTrue(any(k.startswith("source:") for k in contribution),
                        "source-based channels must appear")

    def test_raw_calls_are_persisted(self):
        from tests.test_editions import replay
        with TemporaryDirectory() as t:
            result, _ = replay(Path(t), "evening")
        raw_calls = result["run_audit"].get("raw_calls")
        self.assertTrue(raw_calls, "generation/verification raw responses must persist")
        self.assertTrue(all("phase" in c and "raw_content" in c for c in raw_calls))


class EveningPromptContract(TestCase):
    def test_fetch_does_not_replace_a_fuller_official_source_with_a_shorter_excerpt(self):
        from experiments.v15.sources import enrich_news

        original = "原始公文节选，包括执行条件及后续安排。" * 30
        card = {"id": "O1", "url": "https://example.gov.cn/notice", "evidence": original, "official": True}
        tools = Mock()
        tools.fetch.return_value = "简短抓取节选。" * 30
        enrich_news(tools, [card])
        self.assertEqual(card["evidence"], original)

    def test_recent_news_prioritizes_latest_editions_and_excludes_papers(self):
        from datetime import date
        from experiments.v14.pipeline import recent_news_titles

        history = [
            {"day": "2026-11-30", "keys": ["title:z-old-news"]},
            {"day": "2026-12-01", "keys": ["pmid:1", "title:a-paper"]},
            {"day": "2026-12-01", "keys": ["title:a-new-news"]},
            {"day": "2026-11-27", "keys": ["title:out-of-window"]},
        ]
        self.assertEqual(recent_news_titles(history, date(2026, 12, 1)), ("a-new-news", "z-old-news"))

    def test_robotics_industry_story_is_a_technology_candidate(self):
        from pni.editions import news_topic

        self.assertEqual(news_topic({"title": "工业机器人行业发布新版认证规范"}), "technology")
        self.assertEqual(news_topic({"title": "地方推进就业帮扶", "evidence": "政策推进帮扶产业与就业。"}), "major")

    def test_one_secondary_headline_cannot_establish_a_historical_first(self):
        from experiments.v14.pipeline import news_title_needs_verification

        story = {"title": "A leader makes first state visit abroad", "evidence": "A state visit was announced."}
        self.assertTrue(news_title_needs_verification(story))
        self.assertFalse(news_title_needs_verification({**story, "official": True}))

    def test_regulatory_duty_does_not_become_an_option(self):
        self.assertTrue(unsupported_news_status("持有人可主动申请注销", "持有人应当主动申请注销注册证书。"))

    def test_reopening_one_site_cannot_imply_both_are_open(self):
        source = "两处市场暂时关闭。其中一处已于18时重新开放。"
        self.assertTrue(unsupported_news_status("两处市场关闭后重开", source))
        self.assertFalse(unsupported_news_status("两处市场暂时关闭", source))

    def test_closed_interview_is_distinct_from_the_committee_public_hearing(self):
        source = "An interview is behind closed doors. The Senate Banking Committee hosts his first public testimony."
        self.assertTrue(unsupported_news_status("将在参议院银行委员会闭门作证", source))
        self.assertFalse(unsupported_news_status("将先接受闭门问询，再参加参议院委员会公开作证", source))

    def test_suspected_attack_requires_an_attribution_qualifier_in_the_same_clause(self):
        source = "The office said unauthorised activity appeared to be the result of malicious cyber threat actors."
        self.assertTrue(unsupported_news_status("称遭AI辅助攻击，服务可能暂时关闭", source))
        self.assertTrue(unsupported_news_status("称遭AI辅助攻击 服务可能暂时关闭", source))
        self.assertFalse(unsupported_news_status("疑遭AI辅助攻击，服务可能暂时关闭", source))

    def test_context_repair_requires_verification_and_preserves_existing_copy(self):
        from experiments.v14.pipeline import restore_news_context

        card = {"id": "N", "lane": "policy", "evidence": "新办法适用于参加居民医保的门诊患者。"}
        draft = {"id": "N", "why": "新办法明确了参加居民医保的门诊患者适用范围。",
                 "impact": "医院下月可以停止提供门诊服务。", "refs": {"why": ["s"], "impact": ["s"]}}
        calls = []

        def provider(phase, prompt, records, **kwargs):
            calls.append(phase)
            return [draft] if len(calls) == 1 else [{"id": "N", "valid": ["why"]}]

        copy = {"summary": "新办法已经公布。", "lead": "公布居民医保新办法。"}
        restore_news_context(provider, [card], {"N": (copy, {})})
        self.assertEqual(calls, ["evening-context-repair", "evening-context-verify"])
        self.assertEqual(copy, {"summary": "新办法已经公布。", "lead": "公布居民医保新办法。", "why": draft["why"]})

    def test_evening_write_demands_chinese_title_and_no_echo(self):
        from experiments.v14.pipeline import EVENING_WRITE
        self.assertIn("中文题名", EVENING_WRITE, "title translation must be requested")
        self.assertIn("不编造", EVENING_WRITE, "causality must not be fabricated")
        self.assertIn("不得回传输入", EVENING_WRITE, "input echo must be forbidden")
        self.assertIn("refs", EVENING_WRITE)


class RssCooldown(TestCase):
    def test_failed_feed_records_cooldown_and_is_skipped(self):
        import news_push
        recorded = {}

        class FakeHealth:
            def __init__(self):
                self._cool = {}
            def status(self, key):
                return self._cool.get(key, False)
            def record(self, key, ok, cooldown=False):
                recorded[key] = ok
                if not ok:
                    self._cool[key] = True

        health = FakeHealth()
        trace = []
        with patch("news_push.requests.get", side_effect=Exception("SSLError")):
            rows = news_push.fetch_candidates([("BBC-World", "https://x")], "G0-", 48,
                                              trace=trace, health=health)
        self.assertEqual(rows, [])
        self.assertEqual(trace[0]["outcome"], "fetch_error")
        self.assertIs(recorded.get("rss:BBC-World"), False, "failure must be recorded")
        # Second call must be skipped by cooldown.
        trace.clear()
        rows2 = news_push.fetch_candidates([("BBC-World", "https://x")], "G0-", 48,
                                           trace=trace, health=health)
        self.assertEqual(rows2, [])
        self.assertEqual(trace[0]["outcome"], "cooldown")


class MorningStillFrozen(TestCase):
    def test_morning_replay_unchanged(self):
        from tests.test_editions import replay
        with TemporaryDirectory() as t:
            result, _ = replay(Path(t), "morning")
        self.assertEqual(result["counts"]["medical"], 3)
        audit = result["run_audit"]
        for row in audit["medical"].values():
            self.assertEqual(set(row["evidence"]), {"u"},
                             "morning evidence must remain the full abstract")
        self.assertFalse(result["selection"]["missing_professional"])
