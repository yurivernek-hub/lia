import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import dashboard_widgets as dashboard
import timer_service as timers


class DashboardTests(unittest.TestCase):
    def test_tasks_round_trip(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(dashboard, "TASK_FILE", Path(folder) / "tasks.json"), \
             patch.object(dashboard, "_card") as card:
            added = dashboard.tool_todos("add", "Read report")
            identifier = added["items"][0]["id"]
            self.assertTrue(dashboard.tool_todos("complete", id=identifier)["items"][0]["done"])
            self.assertFalse(dashboard.tool_todos("reopen", id=identifier)["items"][0]["done"])
            self.assertEqual(dashboard.tool_todos("delete", id=identifier)["items"], [])
            self.assertTrue(card.called)

    def test_timer_pause_resume_cancel(self):
        with patch.object(timers, "emit"), patch.object(timers.threading, "Timer") as worker:
            created = timers.tool_timer("start", 60, "Tea")
            identifier = created["timer"]["id"]
            try:
                self.assertEqual(timers.control("pause", identifier)["timer"]["state"], "paused")
                self.assertEqual(timers.control("resume", identifier)["timer"]["state"], "running")
                self.assertEqual(timers.control("cancel", identifier)["timer"]["state"], "cancelled")
                self.assertFalse(timers.control("resume", identifier)["success"])
                self.assertTrue(worker.called)
            finally:
                with timers._lock:
                    timers._timers.pop(identifier, None)

    def test_invalid_timer_duration(self):
        for duration in (0, -1, float("nan"), float("inf"), "bad"):
            self.assertFalse(timers.tool_timer("start", duration)["success"])

    def test_system_snapshot(self):
        with patch.object(dashboard, "_card"):
            result = dashboard.tool_system_status()
        self.assertTrue(result["success"])
        self.assertTrue(0 <= result["cpu"] <= 100)
        self.assertTrue(0 <= result["memory_percent"] <= 100)

    def test_calendar_fallback(self):
        with patch.object(dashboard, "tool_query_calendars", return_value={
            "success": True, "events": "Date: Monday\nStart Time: 09:00\nSummary: Meeting\nLocation: Office"
        }), patch.object(dashboard, "_card") as card:
            dashboard.tool_calendar(1)
            item = card.call_args.args[2]["items"][0]
            self.assertEqual(item["summary"], "Meeting")
            self.assertEqual(item["start time"], "09:00")


if __name__ == "__main__":
    unittest.main()
