# config.py
import os

def getenv_str(name: str, default: str = "") -> str:
    val = os.getenv(name, default)
    return val.strip()

def getenv_int(name: str, default: int) -> int:
    try:
        return int(getenv_str(name, str(default)))
    except ValueError:
        return default

LOG_LEVEL = getenv_str("LOG_LEVEL", "INFO").upper()
DATABASE_URL = getenv_str("DATABASE_URL", "")
USER_AGENT = getenv_str("USER_AGENT", "SMDP-Collector/0.1")
BOARDS = [b.strip() for b in getenv_str("BOARDS", "v,sp").split(",") if b.strip()]

# rate limiting: seconds between requests to same host
PER_HOST_MIN_INTERVAL_SEC = float(getenv_str("PER_HOST_MIN_INTERVAL_SEC", "1.0"))

# crawl cadence: seconds between board catalog polls
BOARD_CATALOG_INTERVAL_SEC = float(getenv_str("BOARD_CATALOG_INTERVAL_SEC", "60"))

# thread refresher cadence (polling open threads)
THREAD_REFRESH_INTERVAL_SEC = float(getenv_str("THREAD_REFRESH_INTERVAL_SEC", "45"))


# config.py (add at end)

SUBREDDITS = [s.strip() for s in getenv_str("SUBREDDITS", "memes,football").split(",") if s.strip()]
REDDIT_RATE_LIMIT_SEC = float(getenv_str("REDDIT_RATE_LIMIT_SEC", "10.0"))
REDDIT_FETCH_INTERVAL_SEC = float(getenv_str("REDDIT_FETCH_INTERVAL_SEC", "300"))
