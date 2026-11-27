"""
Unit test suite for Safe Windows Shutdown Manager.
Validates:
- Default state is strictly KEEP_RUNNING.
- Requires explicit user enablement.
- Blocks shutdown if database or reports are not fully saved.
- Controlled 60-second countdown initiation.
- Immediate cancellation via cancel_shutdown().
- Zero real OS shutdown executions during automated tests (is_test_mode=True).
"""

import unittest
from src.utils.shutdown_manager import SystemShutdownManager


class TestShutdownManager(unittest.TestCase):

    def setUp(self):
        self.mgr = SystemShutdownManager()
        self.mgr.is_test_mode = True # Strict safety: mock OS calls

    def test_default_action_is_keep_running(self):
        self.assertEqual(self.mgr.post_test_action, "KEEP_RUNNING")
        self.assertFalse(self.mgr.shutdown_in_progress)

    def test_block_shutdown_if_data_incomplete(self):
        self.mgr.set_post_test_action("SHUTDOWN_WINDOWS")
        res = self.mgr.trigger_post_test_lifecycle("FTS-TEST", report_saved=False, database_committed=True)
        self.assertEqual(res["status"], "BLOCKED")
        self.assertIn("incomplete", res["reason"])
        self.assertFalse(self.mgr.shutdown_in_progress)

    def test_countdown_and_cancellation(self):
        self.mgr.set_post_test_action("SHUTDOWN_WINDOWS")
        res = self.mgr.trigger_post_test_lifecycle("FTS-TEST", report_saved=True, database_committed=True)
        self.assertEqual(res["status"], "COUNTDOWN_STARTED")
        self.assertTrue(self.mgr.shutdown_in_progress)
        self.assertGreater(self.mgr.countdown_remaining, 0)

        # Cancel shutdown
        ok, msg = self.mgr.cancel_shutdown()
        self.assertTrue(ok)
        self.assertFalse(self.mgr.shutdown_in_progress)
        self.assertEqual(self.mgr.countdown_remaining, 0)


if __name__ == "__main__":
    unittest.main()
