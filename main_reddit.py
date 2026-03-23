# main_reddit.py
from logger_setup import get_logger
from reddit_client import RedditClient
from reddit_crawler import RedditCrawler
from storage import Postgres
from config import SUBREDDITS

logger = get_logger("main.reddit")

def main():
    logger.info("Booting Reddit collector...")
    db = Postgres()
    client = RedditClient()
    crawler = RedditCrawler(SUBREDDITS, db, client)
    crawler.run_forever()

if __name__ == "__main__":
    main()
