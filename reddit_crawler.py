# reddit_crawler.py
import time
import datetime as dt
from typing import List, Tuple
from logger_setup import get_logger
from reddit_client import RedditClient
from storage import Postgres
from config import SUBREDDITS, REDDIT_FETCH_INTERVAL_SEC

logger = get_logger("reddit.crawler")

def _ts_to_iso(utc_ts: float) -> str:
    return dt.datetime.utcfromtimestamp(utc_ts).replace(tzinfo=dt.timezone.utc).isoformat()

def parse_reddit_posts(subreddit: str, json_data) -> List[Tuple[str, int, int, str, dict]]:
    """
    Convert Reddit JSON into DB rows.
    Each top-level Reddit post becomes its own thread.
    Returns: (board_name, thread_number, post_number, created_at_iso, data_dict)
    """
    rows = []
    if not json_data:
        return rows

    children = json_data.get("data", {}).get("children", [])
    for item in children:
        post = item.get("data", {})
        if not post:
            continue
        # numeric surrogate for Reddit's base36 id
        post_id_num = hash(post.get("id")) % (10**10)
        created_utc = post.get("created_utc", time.time())
        created_iso = _ts_to_iso(created_utc)

        filtered = {
            "id": post.get("id"),
            "title": post.get("title"),
            "author": post.get("author"),
            "score": post.get("score"),
            "num_comments": post.get("num_comments"),
            "permalink": post.get("permalink"),
            "url": post.get("url"),
            "created_utc": post.get("created_utc"),
        }

        # Each post is both the thread and the top-level post
        rows.append((subreddit, post_id_num, post_id_num, created_iso, filtered))
    return rows


def parse_reddit_comments(subreddit: str, post_id: str, json_data) -> List[Tuple[str, int, int, str, dict]]:
    """
    Recursively parse all comments (and replies) from Reddit JSON.
    Each comment record links back to its parent post/thread.
    Returns (board_name, thread_number, post_number, created_at_iso, data_dict)
    """
    rows = []
    if not json_data or len(json_data) < 2:
        return rows

    thread_id_num = hash(post_id) % (10**10)
    comment_tree = json_data[1].get("data", {}).get("children", [])

    def _flatten(comment_list):
        for c in comment_list:
            kind = c.get("kind")
            data = c.get("data", {})

            # Skip deleted/placeholder or "more" nodes
            if kind != "t1" or not data.get("body"):
                # You can log 'more' nodes for diagnostics if you want
                continue

            comment_id = data.get("id")
            comment_id_num = hash(comment_id) % (10**10)
            created_utc = data.get("created_utc", time.time())
            created_iso = _ts_to_iso(created_utc)

            filtered = {
                "id": comment_id,
                "parent_id": data.get("parent_id"),
                "link_id": data.get("link_id"),
                "author": data.get("author"),
                "body": data.get("body"),
                "score": data.get("score"),
                "created_utc": data.get("created_utc"),
            }

            rows.append((subreddit, thread_id_num, comment_id_num, created_iso, filtered))

            # Recurse into nested replies
            replies = data.get("replies")
            if isinstance(replies, dict):
                children = replies.get("data", {}).get("children", [])
                _flatten(children)

    _flatten(comment_tree)
    return rows


class RedditCrawler:
    def __init__(self, subreddits: List[str], db: Postgres, client: RedditClient):
        self.subreddits = subreddits
        self.db = db
        self.client = client
        self._next_fetch: dict = {s: 0.0 for s in subreddits}

    def run_forever(self):
        logger.info("Starting Reddit crawler on subreddits=%s", self.subreddits)
        self.db.init_schema()
        while True:
            work_done = False
            now = time.time()
            for sub in self.subreddits:
                if now >= self._next_fetch[sub]:
                    self._crawl_subreddit(sub)
                    self._next_fetch[sub] = now + REDDIT_FETCH_INTERVAL_SEC
                    work_done = True
            if not work_done:
                time.sleep(0.2)

    def _crawl_subreddit(self, subreddit: str):
        logger.info("[subreddit] fetching /r/%s (new + top)", subreddit)

        # Fetch NEW posts
        new_data = self.client.get_subreddit_posts(subreddit)
        new_rows = parse_reddit_posts(subreddit, new_data)
        inserted_new = self.db.insert_posts(new_rows) if new_rows else 0
        logger.info("[subreddit] %s: %d new posts (inserted %d)", subreddit, len(new_rows), inserted_new)

        # Fetch TOP posts of all time
        top_data = self.client.get_subreddit_top(subreddit, limit=50, time_range="all")
        top_rows = parse_reddit_posts(subreddit, top_data)
        inserted_top = self.db.insert_posts(top_rows) if top_rows else 0
        logger.info("[subreddit] %s: %d top posts (inserted %d)", subreddit, len(top_rows), inserted_top)

        # Fetch COMMENTS for each new post (limit to first few for speed)
        client = self.client
        for i, row in enumerate(new_rows[:10]):  
            post_data = row[4]
            post_id = post_data.get("id")
            if not post_id:
                continue
            logger.info("[comments] fetching for post %s in /r/%s", post_id, subreddit)
            comments_json = client.get_post_comments(subreddit, post_id)
            comment_rows = parse_reddit_comments(subreddit, post_id, comments_json)
            inserted_comments = self.db.insert_posts(comment_rows) if comment_rows else 0
            logger.info("[comments] %s/%s: %d comments (inserted %d)", subreddit, post_id, len(comment_rows), inserted_comments)

