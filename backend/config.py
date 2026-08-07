import os
import secrets
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", secrets.token_hex(32))
    
    # Database
    DATABASE = os.environ.get("DATABASE", os.path.join(PROJECT_ROOT, "instance", "career_intelligence.db"))
    
    # File Uploads
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", os.path.join(PROJECT_ROOT, "instance", "uploads"))
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5MB Max upload size
    
    # Mail Config (SMTP)
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "smtp.gmail.com")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", 587))
    MAIL_USE_TLS = os.environ.get("MAIL_USE_TLS", "True").lower() in ("true", "1", "t")
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER", "noreply@careerintel.ai")
    
    # Security Policies
    MAX_LOGIN_ATTEMPTS = 5
    LOCKOUT_DURATION_MINUTES = 10
    OTP_EXPIRY_MINUTES = 5
    MAX_OTP_ATTEMPTS = 3
