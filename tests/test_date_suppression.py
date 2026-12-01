from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from pni.production import delivery_suppressed, execute


class DeliverySuppressionTest(TestCase):
    def test_only_december_first_in_beijing_is_suppressed(self):
        for value, expected in (
            ("2026-11-30T15:59:59+00:00", False),
            ("2026-11-30T16:00:00+00:00", True),
            ("2026-12-01T19:30:00+08:00", True),
            ("2026-12-01T15:59:59+00:00", True),
            ("2026-12-01T16:00:00+00:00", False),
            ("2026-12-02T06:30:00+08:00", False),
            ("2026-12-02T19:30:00+08:00", False),
        ):
            with self.subTest(value=value):
                self.assertEqual(delivery_suppressed(datetime.fromisoformat(value)), expected)

    def test_suppressed_dispatch_still_enters_live_acquisition_without_delivery(self):
        with (TemporaryDirectory() as directory,
              patch("pni.production.datetime") as clock,
              patch.dict("os.environ", {"DEEPSEEK_API_KEY": "fixture", "GITHUB_REPOSITORY": "owner/repo", "GH_TOKEN": "fixture"}, clear=True),
              patch("pni.production.GitHubState") as ledger,
              patch("pni.production.claim") as claim,
              patch("pni.production.PushPlus") as sender,
              patch("pni.production.prepare_preview", side_effect=RuntimeError("live acquisition reached")) as acquire):
            clock.now.return_value = datetime.fromisoformat("2026-12-01T19:30:00+08:00")
            ledger.return_value.data = {}
            with self.assertRaisesRegex(RuntimeError, "live acquisition reached"):
                execute("daily", Path(directory), "evening")
            acquire.assert_called_once()
            sender.assert_not_called()
            claim.assert_not_called()
            ledger.return_value.save.assert_not_called()
