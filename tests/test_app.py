import io
import os
import tempfile
import sqlite3
import unittest
from datetime import datetime, timezone

from app import create_app, init_db

class FlaskAppTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test.db")
        self.app = create_app({
            "TESTING": True,
            "DATABASE": self.db_path,
            "UPLOAD_FOLDER": os.path.join(self.temp_dir.name, "uploads"),
            "SECRET_KEY": "test-secret-key",
            "WTF_CSRF_ENABLED": False,  # Bypassed in POST checks for testing
        })
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def get_db_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def test_home_page_renders(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"CareerIntel.ai", response.data)

    def test_register_verification_and_login_2fa_flow(self):
        # 1. Register Account
        reg_response = self.client.post("/register", data={
            "name": "Asha",
            "email": "asha@example.com",
            "password": "SecretPassword123!",
            "target_role": "Software Engineer",
        })
        self.assertEqual(reg_response.status_code, 302) # Redirect to verify-otp
        self.assertIn("/verify-otp", reg_response.headers["Location"])

        # 2. Get Verification OTP Code from DB
        conn = self.get_db_connection()
        otp_row = conn.execute(
            "SELECT code FROM otp_codes WHERE email = ? AND otp_type = ?",
            ("asha@example.com", "verification")
        ).fetchone()
        conn.close()
        self.assertIsNotNone(otp_row)
        otp_code = otp_row["code"]

        # 3. Verify OTP (Logs user in directly to Dashboard)
        verify_resp = self.client.post(
            f"/verify-otp?email=asha@example.com&type=verification",
            data={"otp_code": otp_code},
            follow_redirects=True
        )
        self.assertEqual(verify_resp.status_code, 200)
        self.assertIn(b"Dashboard", verify_resp.data)
        self.assertIn(b"Asha", verify_resp.data)

        # 4. Log out to test subsequent login with 2FA
        self.client.get("/logout")

        # 5. Attempt login with credentials
        login_resp = self.client.post("/login", data={
            "email": "asha@example.com",
            "password": "SecretPassword123!",
        })
        self.assertEqual(login_resp.status_code, 302) # Redirects to 2FA verification
        self.assertIn("/verify-otp", login_resp.headers["Location"])

        # 6. Get 2FA OTP Code from DB
        conn = self.get_db_connection()
        two_fa_row = conn.execute(
            "SELECT code FROM otp_codes WHERE email = ? AND otp_type = ?",
            ("asha@example.com", "2fa")
        ).fetchone()
        conn.close()
        self.assertIsNotNone(two_fa_row)
        two_fa_code = two_fa_row["code"]

        # 7. Verify 2FA code to log in
        final_login_resp = self.client.post(
            f"/verify-otp?email=asha@example.com&type=2fa",
            data={"otp_code": two_fa_code},
            follow_redirects=True
        )
        self.assertEqual(final_login_resp.status_code, 200)
        self.assertIn(b"Dashboard", final_login_resp.data)
        self.assertIn(b"Asha", final_login_resp.data)

    def test_invalid_email_registration_rejected(self):
        # Invalid syntax
        resp = self.client.post("/register", data={
            "name": "Asha",
            "email": "invalid_email_syntax",
            "password": "SecretPassword123!",
            "target_role": "Software Engineer",
        })
        self.assertIn(b"Invalid email address syntax.", resp.data)

        # Typo domain
        resp2 = self.client.post("/register", data={
            "name": "Asha",
            "email": "asha@gamil.com", # typo domain
            "password": "SecretPassword123!",
            "target_role": "Software Engineer",
        })
        self.assertIn(b"It looks like you made a typo in your email domain", resp2.data)

    def test_brute_force_lockout_policy(self):
        # 1. Register and verify account
        self.client.post("/register", data={
            "name": "LockUser",
            "email": "lock@example.com",
            "password": "SecretPassword123!",
            "target_role": "Software Engineer",
        })
        conn = self.get_db_connection()
        otp = conn.execute("SELECT code FROM otp_codes WHERE email = 'lock@example.com'").fetchone()["code"]
        conn.close()
        self.client.post("/verify-otp?email=lock@example.com&type=verification", data={"otp_code": otp})

        # 2. Trigger 5 failed logins
        for i in range(5):
            self.client.post("/login", data={
                "email": "lock@example.com",
                "password": "WrongPassword123!",
            })

        # 3. Assert account is locked
        conn = self.get_db_connection()
        user = conn.execute("SELECT failed_login_attempts, locked_until FROM users WHERE email = 'lock@example.com'").fetchone()
        conn.close()
        self.assertEqual(user["failed_login_attempts"], 5)
        self.assertIsNotNone(user["locked_until"])

        # Try logging in again and verify lockout message
        lock_resp = self.client.post("/login", data={
            "email": "lock@example.com",
            "password": "SecretPassword123!",
        }, follow_redirects=True)
        self.assertIn(b"locked temporarily", lock_resp.data)


if __name__ == "__main__":
    unittest.main()
