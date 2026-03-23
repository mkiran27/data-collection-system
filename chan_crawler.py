# chan_crawler.py
import time
import datetime as dt
from typing import Dict, List, Set, Tuple

from chan_client import ChanClient
from storage import Postgres
from logger_setup import get_logger
from config import (
    BOARDS,
    BOARD_CATALOG_INTERVAL_SEC,
    THREAD_REFRESH_INTERVAL_SEC,
)

logger = get_logger("chan.crawler")

def _ts_to_iso(utc_ts: int) -> str:
    return dt.datetime.utcfromtimestamp(utc_ts).replace(tzinfo=dt.timezone.utc).isoformat()

def parse_catalog_for_threads(catalog_json) -> List[int]:
    """
    catalog.json → list of pages; each page has 'threads': [{ 'no': <thread_id>, ...}, ...]
    """
    if not isinstance(catalog_json, list):
        return []
    thread_ids: Set[int] = set()
    for page in catalog_json:
        for t in page.get("threads", []):
            if "no" in t:
                thread_ids.add(int(t["no"]))
    return sorted(thread_ids)

def parse_thread_posts(board: str, thread_no: int, thread_json) -> List[Tuple[str, int, int, str, dict]]:
    """
    thread.json → {"posts":[{ "no":post_id, "time":unix, ...}, ...]}
    Returns rows ready for DB insert: (board, thread_no, post_no, created_at_iso, data_dict)
    """
    posts = thread_json.get("posts", []) if isinstance(thread_json, dict) else []
    rows: List[Tuple[str, int, int, str, dict]] = []
    for p in posts:
        post_no = int(p["no"])
        created_at_iso = _ts_to_iso(int(p.get("time", 0)))

        # ✅ Add a stable "id" field for deduplication
        # If it's already there (from a previous run), leave it untouched.
        if "id" not in p:
            p["id"] = str(p.get("no"))  # store as string for consistency with Reddit

        rows.append((board, thread_no, post_no, created_at_iso, p))
    return rows

    

class ChanCrawler:
    def __init__(self, boards: List[str], db: Postgres, client: ChanClient):
        self.boards = boards
        self.db = db
        self.client = client

        # per-board scheduling trackers
        self._next_catalog_time: Dict[str, float] = {b: 0.0 for b in boards}
        self._open_threads: Dict[str, Set[int]] = {b: set() for b in boards}
        self._next_thread_check: Dict[Tuple[str, int], float] = {}

    def _due(self, next_time: float) -> bool:
        return time.time() >= next_time

    def run_forever(self):
        logger.info("Starting 4chan crawler on boards=%s", self.boards)
        self.db.init_schema()

        while True:
            work_done = False

            # 1) Poll board catalogs as due
            now = time.time()
            for board in self.boards:
                if self._due(self._next_catalog_time[board]):
                    self._crawl_board_catalog(board)
                    self._next_catalog_time[board] = now + BOARD_CATALOG_INTERVAL_SEC
                    work_done = True

            # 2) Refresh open threads as due
            for board, threads in list(self._open_threads.items()):
                for thread_no in list(threads):
                    key = (board, thread_no)
                    next_check = self._next_thread_check.get(key, 0.0)
                    if self._due(next_check):
                        still_open = self._crawl_thread(board, thread_no)
                        # schedule next refresh or prune if closed
                        if still_open:
                            self._next_thread_check[key] = time.time() + THREAD_REFRESH_INTERVAL_SEC
                        else:
                            threads.discard(thread_no)
                            self._next_thread_check.pop(key, None)
                        work_done = True

            if not work_done:
                # avoid busy spin
                time.sleep(0.2)

    def _crawl_board_catalog(self, board: str):
        logger.info("[catalog] fetching %s", board)
        data = self.client.get_board_catalog(board)
        if not data:
            logger.warning("[catalog] empty or failed for %s", board)
            return

        thread_ids = parse_catalog_for_threads(data)
        logger.info("[catalog] %s: %d threads found", board, len(thread_ids))

        # Track as open threads; schedule initial checks immediately
        for tid in thread_ids:
            if tid not in self._open_threads[board]:
                self._open_threads[board].add(tid)
                self._next_thread_check[(board, tid)] = 0.0  # due now

    def _crawl_thread(self, board: str, thread_no: int) -> bool:
        logger.info("[thread] fetching %s/%s", board, thread_no)
        data = self.client.get_thread(board, thread_no)
        if not data:
            logger.warning("[thread] fetch failed %s/%s", board, thread_no)
            return True  # assume still open; try later

        rows = parse_thread_posts(board, thread_no, data)
        if rows:
            inserted = self.db.insert_posts(rows)
            logger.info("[thread] %s/%s: %d posts (inserted %d)", board, thread_no, len(rows), inserted)

        # Heuristic to determine if thread is closed:
        # If thread endpoint starts returning 404 (handled in client) or data has no posts repeatedly,
        # you could mark closed. For now, if we get 0 posts twice in a row we might consider pruning;
        # here we keep it simple: if posts empty, we still consider it open for a bit.
        return True
