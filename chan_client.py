# chan_client.py
import time
import requests
from typing import Any, Dict, Optional
from logger_setup import get_logger
from config import USER_AGENT, PER_HOST_MIN_INTERVAL_SEC

API_BASE_URL = "https://a.4cdn.org"  
HEADERS = {"User-Agent": USER_AGENT}

logger = get_logger("chan.client")

class RateLimiter:
    """
    Simple per-host min-interval limiter.
    Ensures we wait at least X seconds between requests to the same host.
    """
    def __init__(self, min_interval_sec: float):
        self.min_interval = float(min_interval_sec)
        self._last_ts: Optional[float] = None

    def wait(self):
        now = time.time()
        if self._last_ts is None:
            self._last_ts = now
            return
        elapsed = now - self._last_ts
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self._last_ts = time.time()

class ChanClient:
    def __init__(self, session: Optional[requests.Session] = None):
        self.sess = session or requests.Session()
        self.sess.headers.update(HEADERS)
        self._rl = RateLimiter(PER_HOST_MIN_INTERVAL_SEC)

    def _get_json(self, path: str, *, retries: int = 3, timeout: float = 15.0) -> Any:
        url = f"{API_BASE_URL}{path}"
        for attempt in range(1, retries + 1):
            self._rl.wait()
            try:
                resp = self.sess.get(url, timeout=timeout)
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code in (429, 503, 502, 500):
                    logger.warning("Transient %s on %s (attempt %d/%d)",
                                   resp.status_code, url, attempt, retries)
                    time.sleep(1.5 * attempt)
                    continue
                logger.error("Non-retryable status %s for %s", resp.status_code, url)
                return None
            except requests.RequestException as e:
                logger.warning("Request failed %s (attempt %d/%d): %s", url, attempt, retries, e)
                time.sleep(1.5 * attempt)
        logger.error("Failed to fetch after retries: %s", url)
        return None

    # Public API

    def get_board_catalog(self, board: str) -> Optional[Any]:
        # catalog returns list of pages, each with 'threads'
        return self._get_json(f"/{board}/catalog.json")

    def get_thread(self, board: str, thread_no: int) -> Optional[Dict[str, Any]]:
        # thread returns {"posts": [...]}
        return self._get_json(f"/{board}/thread/{thread_no}.json")
