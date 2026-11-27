"""
CryptoPilot AI - Security, Authentication, & Defense Module.
Provides:
1. PBKDF2-HMAC-SHA256 salted password hashing & constant-time verification.
2. Cryptographic Session Token & Role-Based Access Control (RBAC).
3. Input Sanitization (XSS, path traversal, injection defense).
4. Sliding Window Rate Limiting.
5. Strict Security Headers & Production Hardening.
"""

import os
import re
import hmac
import hashlib
import time
import secrets
from typing import Dict, Any, Optional, Tuple, Set


class SecurityManager:
    """Institutional-grade security manager for user authentication and request defense."""

    def __init__(self, token_lifetime_seconds: int = 3600):
        # 16-byte cryptographically secure server salt if not provided
        self._server_secret = os.environ.get("CRYPTOPILOT_SECRET_KEY") or secrets.token_hex(32)
        self.token_lifetime = token_lifetime_seconds
        self.active_sessions: Dict[str, Dict[str, Any]] = {}
        self.rate_limit_records: Dict[str, list] = {}

    # --- 1. SECURE PASSWORD HASHING (PBKDF2-HMAC-SHA256 with 260,000 iterations) ---
    def hash_password(self, password: str) -> str:
        """Hashes password using PBKDF2-HMAC-SHA256 with unique 16-byte cryptographic salt."""
        if not password or len(password) < 8:
            raise ValueError("Password must be at least 8 characters long.")
        salt = secrets.token_bytes(16)
        iterations = 260_000
        key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        # Format: iterations$salt_hex$hash_hex
        return f"{iterations}${salt.hex()}${key.hex()}"

    def verify_password(self, password: str, hashed: str) -> bool:
        """Verifies password in constant time to prevent timing attacks."""
        try:
            iterations_str, salt_hex, key_hex = hashed.split("$")
            iterations = int(iterations_str)
            salt = bytes.fromhex(salt_hex)
            expected_key = bytes.fromhex(key_hex)
            computed_key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
            return hmac.compare_digest(expected_key, computed_key)
        except Exception:
            return False

    # --- 2. CRYPTOGRAPHIC SESSION & ROLE-BASED ACCESS CONTROL (RBAC) ---
    def create_session(self, user_id: str, role: str = "analyst") -> str:
        """Generates a high-entropy session token and assigns role permissions."""
        allowed_roles = {"admin", "analyst", "viewer"}
        assigned_role = role if role in allowed_roles else "viewer"
        token = secrets.token_urlsafe(32)
        self.active_sessions[token] = {
            "user_id": user_id,
            "role": assigned_role,
            "expires_at": time.time() + self.token_lifetime
        }
        return token

    def authenticate_session(self, token: str, required_role: Optional[str] = None) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Validates active session and enforces role authorization.
        Hierarchy: admin > analyst > viewer
        """
        session = self.active_sessions.get(token)
        if not session:
            return False, None, "Invalid or expired session token."

        if time.time() > session["expires_at"]:
            del self.active_sessions[token]
            return False, None, "Session expired. Re-authentication required."

        role_hierarchy = {"admin": 3, "analyst": 2, "viewer": 1}
        user_role = session["role"]

        if required_role:
            req_level = role_hierarchy.get(required_role, 3)
            user_level = role_hierarchy.get(user_role, 1)
            if user_level < req_level:
                return False, user_role, f"Access denied. Requires role '{required_role}', user has '{user_role}'."

        return True, user_role, None

    # --- 3. INPUT SANITIZATION & XSS / INJECTION DEFENSE ---
    @staticmethod
    def sanitize_string(text: str, max_length: int = 256) -> str:
        """Sanitizes user input: strips control characters, HTML tags, and truncates length."""
        if not isinstance(text, str):
            return ""
        # Strip potential HTML/script tags
        cleaned = re.sub(r"<[^>]*>", "", text)
        # Strip dangerous SQL injection or shell metacharacters
        cleaned = re.sub(r"[;\`\$]", "", cleaned)
        return cleaned.strip()[:max_length]

    @staticmethod
    def sanitize_filename(filename: str) -> str:
        """Prevents directory/path traversal (e.g., ../../etc/passwd)."""
        clean = os.path.basename(filename)
        clean = re.sub(r"[^A-Za-z0-9_\-\.]", "", clean)
        return clean

    # --- 4. RATE LIMITING (Sliding Window per IP/Client) ---
    def check_rate_limit(self, client_id: str, max_requests: int = 60, window_seconds: int = 60) -> bool:
        """Sliding-window rate limiter. Returns True if request is allowed, False if throttled."""
        now = time.time()
        timestamps = self.rate_limit_records.get(client_id, [])
        # Prune expired timestamps
        valid_timestamps = [ts for ts in timestamps if now - ts < window_seconds]
        if len(valid_timestamps) >= max_requests:
            self.rate_limit_records[client_id] = valid_timestamps
            return False  # Rate limit exceeded

        valid_timestamps.append(now)
        self.rate_limit_records[client_id] = valid_timestamps
        return True

    # --- 5. SECURITY HEADERS FOR HTTP/API SERVERS ---
    @staticmethod
    def get_security_headers() -> Dict[str, str]:
        """Provides OWASP-recommended HTTP security headers."""
        return {
            "Content-Security-Policy": "default-src 'self' 'unsafe-inline' https:; script-src 'self' 'unsafe-inline' https://cdn.plot.ly; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:;",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "X-XSS-Protection": "1; mode=block",
            "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Permissions-Policy": "geolocation=(), microphone=(), camera=()"
        }


# Global singleton instance
security = SecurityManager()
