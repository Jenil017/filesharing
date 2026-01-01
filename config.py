from dotenv import load_dotenv
import os
from pathlib import Path

load_dotenv()

# JWT Configuration
SECRET_KEY = os.getenv("SECRET_KEY", "your-super-secret-key-change-this-min-32-chars")
ALGORITHM = os.getenv("ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 15))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", 7))

# Database Configuration
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./files.db")

# Upload Configuration
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "./uploads"))
UPLOAD_DIR.mkdir(exist_ok=True)

# File Validation
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".pdf", ".txt", ".doc", ".docx"}

# Cookie Configuration
COOKIE_SECURE = (
    os.getenv("COOKIE_SECURE", "False").lower() == "true"
)  # Set to True in production with HTTPS
COOKIE_HTTPONLY = True  # Prevent JavaScript access
COOKIE_SAMESITE = "lax"  # CSRF protection: "strict", "lax", or "none"
COOKIE_DOMAIN = os.getenv(
    "COOKIE_DOMAIN", None
)  # Set domain for cross-subdomain cookies
