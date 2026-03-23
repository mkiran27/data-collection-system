# main.py
import threading
import time
import signal
import sys
from logger_setup import get_logger
from storage import Postgres
from chan_client import ChanClient
from chan_crawler import ChanCrawler
from reddit_client import RedditClient
from reddit_crawler import RedditCrawler
from config import BOARDS, SUBREDDITS

logger = get_logger("main")

# --- Graceful shutdown support ---
shutdown_flag = False

def handle_signal(sig, frame):
    global shutdown_flag
    logger.info("Received signal %s — shutting down gracefully...", sig)
    shutdown_flag = True

signal.signal(signal.SIGINT, handle_signal)
signal.signal(signal.SIGTERM, handle_signal)

# --- Thread targets ---
def run_4chan(db):
    try:
        logger.info("Starting 4chan collector on boards=%s", BOARDS)
        client = ChanClient()
        crawler = ChanCrawler(BOARDS, db, client)
        crawler.run_forever()
    except Exception as e:
        logger.exception("4chan crawler stopped unexpectedly: %s", e)

def run_reddit(db):
    try:
        logger.info("Starting Reddit collector on subreddits=%s", SUBREDDITS)
        client = RedditClient()
        crawler = RedditCrawler(SUBREDDITS, db, client)
        crawler.run_forever()
    except Exception as e:
        logger.exception("Reddit crawler stopped unexpectedly: %s", e)

# --- Main entry ---
def main():
    logger.info("Booting combined 4chan + Reddit data collector...")
    db = Postgres()

    # Launch threads
    t1 = threading.Thread(target=run_4chan, args=(db,), daemon=True, name="4chan-thread")
    t2 = threading.Thread(target=run_reddit, args=(db,), daemon=True, name="reddit-thread")
    t1.start()
    t2.start()

    # Keep main thread alive; check for shutdown flag
    try:
        while not shutdown_flag:
            time.sleep(5)
    except KeyboardInterrupt:
        handle_signal("KeyboardInterrupt", None)

    logger.info("Waiting for crawler threads to finish...")
    t1.join(timeout=5)
    t2.join(timeout=5)
    logger.info("Collectors stopped cleanly. Exiting.")
    sys.exit(0)

if __name__ == "__main__":
    main()
