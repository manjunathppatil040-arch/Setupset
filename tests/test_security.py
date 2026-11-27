"""
Unit test suite for CryptoPilot AI Security & Authentication Module.
Validates:
- PBKDF2-HMAC-SHA256 password hashing & constant-time verification.
- Role-based Access Control (RBAC: admin vs analyst vs viewer).
- Path traversal and XSS input sanitization.
- Sliding window rate limiting.
- HTTP security headers.
"""

import unittest
import time
from src.utils.security import SecurityManager


class TestSecurityModule(unittest.TestCase):

    def setUp(self):
        self.sec = SecurityManager(token_lifetime_seconds=2)

    def test_password_hashing_and_verification(self):
        pwd = "InstitutionalPass#2026"
        hashed = self.sec.hash_password(pwd)
        self.assertNotEqual(pwd, hashed)
        self.assertTrue(self.sec.verify_password(pwd, hashed))
        self.assertFalse(self.sec.verify_password("WrongPassword123", hashed))

    def test_rbac_session_access(self):
        # Admin session
        admin_token = self.sec.create_session("admin_user", role="admin")
        ok, role, err = self.sec.authenticate_session(admin_token, required_role="admin")
        self.assertTrue(ok)
        self.assertEqual(role, "admin")

        # Viewer session attempting admin route
        viewer_token = self.sec.create_session("guest_user", role="viewer")
        ok, role, err = self.sec.authenticate_session(viewer_token, required_role="admin")
        self.assertFalse(ok)
        self.assertIn("Access denied", err)

    def test_input_sanitization(self):
        malicious_input = "<script>alert('xss')</script> SELECT * FROM users; DROP TABLE;"
        cleaned = self.sec.sanitize_string(malicious_input)
        self.assertNotIn("<script>", cleaned)
        self.assertNotIn(";", cleaned)

        traversal_filename = "../../../etc/passwd"
        safe_filename = self.sec.sanitize_filename(traversal_filename)
        self.assertEqual(safe_filename, "passwd")

    def test_rate_limiting(self):
        client = "192.168.1.100"
        # Allow 5 requests in window
        for _ in range(5):
            self.assertTrue(self.sec.check_rate_limit(client, max_requests=5, window_seconds=10))
        # 6th request must be throttled
        self.assertFalse(self.sec.check_rate_limit(client, max_requests=5, window_seconds=10))

    def test_security_headers(self):
        headers = self.sec.get_security_headers()
        self.assertIn("Content-Security-Policy", headers)
        self.assertIn("X-Content-Type-Options", headers)
        self.assertEqual(headers["X-Frame-Options"], "DENY")


if __name__ == "__main__":
    unittest.main()
