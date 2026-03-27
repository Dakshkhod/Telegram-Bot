import os
from dotenv import load_dotenv

load_dotenv()

API_ID = int(os.getenv("API_ID", "0"))
API_HASH = os.getenv("API_HASH", "")
PHONE_NUMBER = os.getenv("PHONE_NUMBER", "")

MONITOR_CHANNELS = [
    c.strip() for c in os.getenv("MONITOR_CHANNELS", "").split(",") if c.strip()
]
KEYWORDS = [
    k.strip().lower() for k in os.getenv("KEYWORDS", "").split(",") if k.strip()
]
ALERT_DESTINATION = os.getenv("ALERT_DESTINATION", "saved")

SESSION_DIR = os.path.join(os.path.dirname(__file__), "sessions")
BACKUP_DIR = os.path.join(os.path.dirname(__file__), "backups")

# Optional: also forward backups to this channel (username or id). You must be able to post there.
BACKUP_FORWARD_TO = (os.getenv("BACKUP_FORWARD_TO") or "").strip() or None
BACKUP_FORWARD_BATCH = max(1, min(100, int(os.getenv("BACKUP_FORWARD_BATCH", "12"))))

os.makedirs(SESSION_DIR, exist_ok=True)
os.makedirs(BACKUP_DIR, exist_ok=True)
