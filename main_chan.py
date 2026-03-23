# main.py
from chan_client import ChanClient
from storage import Postgres
from chan_crawler import FourChanCrawler
from config import BOARDS
from logger_setup import get_logger

logger = get_logger("main")

def main():
    logger.info("Booting 4chan collector...")
    db = Postgres()
    client = ChanClient()
    crawler = FourChanCrawler(BOARDS, db, client)
    crawler.run_forever()

if __name__ == "__main__":
    main()
