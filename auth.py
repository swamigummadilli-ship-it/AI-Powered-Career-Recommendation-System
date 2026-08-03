import re
import smtplib
import secrets
from email.mime.text import MIMEText
import bcrypt
from datetime import datetime, timedelta, timezone

# Blacklist of common domain typos
TYPO_DOMAINS = {
    "gamil.com", "gmai.com", "gmail.con", "gamil.co", "gmai.co",
    "yahoo.co", "yaho.com", "yhoo.com", "yahoo.con",
    "hotmial.com", "hotmial.co", "hotma.com", "hotmai.co",
    "outlok.com", "outlok.co", "outlok.con", "outlook.con"
}

def normalize_email(email):
    """Normalize the email address by trimming spaces and converting to lowercase."""
    if not email:
        return ""
    return email.strip().lower()

def validate_email_rfc(email):
    """
    Validate email structure using standard RFC pattern.
    """
    email_regex = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
    if not email:
        return False
    # Validate structure
    if not re.match(email_regex, email):
        return False
    # Double check for double @ symbols or trailing spaces
    if email.count("@") != 1:
        return False
    return True

def check_domain_typos(email):
    """
    Detects if the email domain is in the typo domain list.
    Returns True if a typo domain is detected (invalid), False otherwise.
    """
    if "@" not in email:
        return True
    domain = email.split("@")[-1]
    return domain in TYPO_DOMAINS

def validate_password_strength(password):
    """
    Validates that a password satisfies strength criteria:
    - Minimum 8 characters
    - At least 1 uppercase letter
    - At least 1 lowercase letter
    - At least 1 number
    - At least 1 special character
    """
    if len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not re.search(r"[A-Z]", password):
        return False, "Password must contain at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return False, "Password must contain at least one lowercase letter."
    if not re.search(r"\d", password):
        return False, "Password must contain at least one number."
    if not re.search(r"[!@#$%^&*(),.?\":{}|<>]", password):
        return False, "Password must contain at least one special character (!@#$%^&* etc.)."
    return True, ""

def hash_password(password):
    """Hashes a password using bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
    return hashed.decode('utf-8')

def verify_password(password, hashed_password):
    """Verifies a password against its bcrypt hash."""
    if not password or not hashed_password:
        return False
    try:
        return bcrypt.checkpw(password.encode('utf-8'), hashed_password.encode('utf-8'))
    except Exception:
        return False

def generate_otp():
    """Generates a cryptographically secure 6-digit OTP code."""
    # Generate random number between 100000 and 999999
    return str(100000 + secrets.randbelow(900000))

def send_otp_email(config, email, code, purpose="verification"):
    """
    Attempts to send OTP using SMTP. Fallbacks to printing to console and 
    logging to server console if credentials are empty or failing.
    """
    subject = f"CareerIntel.ai - Your One-Time Passcode (OTP) for {purpose.capitalize()}"
    body = f"""
Hello,

Your 6-digit One-Time Passcode (OTP) for account {purpose} is:

------------------------
{code}
------------------------

This code will expire in 5 minutes. If you did not request this code, please ignore this email.

Best regards,
The CareerIntel.ai Team
"""
    
    # Check if SMTP is configured
    if not config.get("MAIL_USERNAME") or not config.get("MAIL_PASSWORD"):
        print(f"\n==================================================")
        print(f"               [MOCK MAIL CLIENT]                 ")
        print(f"To: {email}")
        print(f"Subject: {subject}")
        print(f"OTP Code: {code}")
        print(f"Expiry: 5 minutes")
        print(f"==================================================\n")
        return True, "Mock sent successfully (printed to server logs)."
        
    try:
        msg = MIMEText(body)
        msg['Subject'] = subject
        msg['From'] = config.get("MAIL_DEFAULT_SENDER", "noreply@careerintel.ai")
        msg['To'] = email
        
        server = smtplib.SMTP(config.get("MAIL_SERVER"), config.get("MAIL_PORT", 587))
        server.ehlo()
        if config.get("MAIL_USE_TLS", True):
            server.starttls()
            server.ehlo()
        server.login(config.get("MAIL_USERNAME"), config.get("MAIL_PASSWORD"))
        server.sendmail(msg['From'], [msg['To']], msg.as_string())
        server.close()
        return True, "OTP sent successfully."
    except Exception as e:
        error_msg = f"Failed to send email SMTP: {str(e)}"
        print(error_msg)
        # Still log to server console for dev usability
        print(f"\n==================================================")
        print(f"        [SMTP FAIL - FALLBACK OTP PRINT]          ")
        print(f"To: {email}")
        print(f"OTP Code: {code}")
        print(f"==================================================\n")
        return False, error_msg
