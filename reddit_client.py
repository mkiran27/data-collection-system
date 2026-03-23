# reddit_client.py
import time
import requests
from typing import Any, Optional
from logger_setup import get_logger
from config import USER_AGENT, REDDIT_RATE_LIMIT_SEC

logger = get_logger("reddit.client")

BASE_URL = "https://www.reddit.com"
HEADERS = {"User-Agent": USER_AGENT}

class RateLimiter:
    def __init__(self, min_interval_sec: float):
        self.min_interval = min_interval_sec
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

class RedditClient:
    def __init__(self, session: Optional[requests.Session] = None):
        self.sess = session or requests.Session()
        self.sess.headers.update(HEADERS)
        self._rl = RateLimiter(REDDIT_RATE_LIMIT_SEC)

    def _get_json(self, url_path: str, retries: int = 3, timeout: float = 15.0) -> Optional[Any]:
        url = f"{BASE_URL}{url_path}"
        for attempt in range(1, retries + 1):
            self._rl.wait()
            try:
                resp = self.sess.get(url, timeout=timeout)
                if resp.status_code == 200:
                    return resp.json()
                elif resp.status_code == 429:
                    logger.warning("Rate limited (429), sleeping %d sec", attempt * 2)
                    time.sleep(attempt * 2)
                else:
                    logger.warning("Non-200 %s from %s", resp.status_code, url)
                    return None
            except requests.RequestException as e:
                logger.warning("Request error: %s", e)
                time.sleep(attempt)
        logger.error("Failed after retries: %s", url)
        return None

    def get_subreddit_posts(self, subreddit: str, sort: str = "new", limit: int = 100) -> Optional[Any]:
        """
        Fetch latest posts from a subreddit using the JSON endpoint.
        """
        return self._get_json(f"/r/{subreddit}/{sort}.json?limit={limit}")
        

    def get_subreddit_top(self, subreddit: str, limit: int = 100, time_range: str = "all"):
        """
        Fetch top posts of all time from a subreddit.
        time_range can be 'all', 'year', 'month', 'week', etc.
        """
        return self._get_json(f"/r/{subreddit}/top.json?t={time_range}&limit={limit}")

    def get_post_comments(self, subreddit: str, post_id: str, limit: int = 100):
        """
        Fetch comments for a specific post.
        """
        return self._get_json(f"/r/{subreddit}/comments/{post_id}.json?limit={limit}")

