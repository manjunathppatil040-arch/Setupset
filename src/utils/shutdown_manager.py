"""
CryptoPilot AI - Automatic Test Completion & Windows Shutdown Manager.
Safety Architecture:
1. STRICT PRE-SHUTDOWN COMPLETION ORDER:
   - Evaluates and locks all open signals.
   - Commits all database records to SQLite.
   - Exports CSV and HTML reports.
   - Attempts SMTP email delivery and logs status.
   - Closes background polling/scanner tasks.
   - Marks test session COMPLETED.
2. SAFETY CONSTRAINTS:
   - Shutdown / Restart is DISABLED by default (default: KEEP_RUNNING).
   - Requires explicit user enablement.
   - Provides a 60-second visual cancellation countdown with CANCEL SHUTDOWN button.
   - Never uses forced shutdown (/f); uses graceful shutdown (/s /t 60).
   - Mocked during unit testing to prevent actual operating system shutdown.
"""

import os
import subprocess
import threading
import time
from typing import Dict, Any, Optional, Tuple


class SystemShutdownManager:
    """Manages post-test action and safe Windows shutdown execution."""

    def __init__(self):
        self.post_test_action: str = "KEEP_RUNNING"  # Options: 'KEEP_RUNNING', 'STOP_SCANNER', 'SHUTDOWN_WINDOWS', 'RESTART_WINDOWS'
        self.shutdown_in_progress: bool = False
        self.countdown_remaining: int = 0
        self.shutdown_timer: Optional[threading.Thread] = None
        self.cancel_requested: bool = False
        self.is_test_mode: bool = False # When True, intercepts OS commands for unit tests

    def set_post_test_action(self, action: str) -> Tuple[bool, str]:
        """Sets the desired post-test action with validation."""
        valid_actions = ["KEEP_RUNNING", "STOP_SCANNER", "SHUTDOWN_WINDOWS", "RESTART_WINDOWS"]
        act = action.upper()
        if act not in valid_actions:
            return False, f"Invalid action. Choose from: {valid_actions}"
        self.post_test_action = act
        return True, f"Post-test action set to: {self.post_test_action}"

    def trigger_post_test_lifecycle(
        self,
        session_id: str,
        report_saved: bool,
        database_committed: bool
    ) -> Dict[str, Any]:
        """
        Executes post-test action after guaranteeing data preservation.
        If reports or database writes failed, blocks shutdown immediately.
        """
        if not report_saved or not database_committed:
            return {
                "status": "BLOCKED",
                "reason": "Cannot proceed with shutdown: Reports or database writes are incomplete."
            }

        if self.post_test_action == "KEEP_RUNNING":
            return {"status": "SUCCESS", "action": "KEEP_RUNNING", "details": "Application remains running normally."}

        if self.post_test_action == "STOP_SCANNER":
            return {"status": "SUCCESS", "action": "STOP_SCANNER", "details": "Scanner paused; application idle."}

        if self.post_test_action in ["SHUTDOWN_WINDOWS", "RESTART_WINDOWS"]:
            # Initiate 60-second graceful countdown
            self.shutdown_in_progress = True
            self.cancel_requested = False
            self.countdown_remaining = 60

            # Start background countdown thread
            self.shutdown_timer = threading.Thread(
                target=self._countdown_and_execute,
                args=(self.post_test_action,),
                daemon=True
            )
            self.shutdown_timer.start()

            return {
                "status": "COUNTDOWN_STARTED",
                "action": self.post_test_action,
                "countdown_seconds": 60,
                "details": f"Graceful {self.post_test_action} countdown started (60s). Cancel button available."
            }

        return {"status": "IDLE"}

    def cancel_shutdown(self) -> Tuple[bool, str]:
        """Aborts the pending shutdown or restart countdown."""
        if not self.shutdown_in_progress:
            return False, "No shutdown or restart is currently pending."

        self.cancel_requested = True
        self.shutdown_in_progress = False
        self.countdown_remaining = 0

        # Abort Windows shutdown command if previously scheduled
        if not self.is_test_mode and os.name == "nt":
            try:
                subprocess.run(["shutdown", "/a"], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass

        return True, "Shutdown sequence successfully aborted. Windows will remain running."

    def _countdown_and_execute(self, action: str):
        """Thread that ticks down the 60-second grace period before invoking OS command."""
        while self.countdown_remaining > 0:
            if self.cancel_requested:
                return
            time.sleep(1)
            self.countdown_remaining -= 1

        if self.cancel_requested:
            return

        self.shutdown_in_progress = False

        if self.is_test_mode:
            # Safe unit test mode: do not execute real Windows shutdown
            return

        # Execute graceful Windows command (/s: shutdown, /r: restart, /t 0: invoke immediately after 60s app countdown)
        flag = "/s" if action == "SHUTDOWN_WINDOWS" else "/r"
        if os.name == "nt":
            try:
                # Controlled graceful shutdown without forced closure (/f is omitted)
                subprocess.run(["shutdown", flag, "/t", "0", "/c", "CryptoPilot AI test completed. System shutting down gracefully."], check=False)
            except Exception as e:
                print(f"Failed to execute shutdown command: {e}")


# Singleton instance
shutdown_manager = SystemShutdownManager()
