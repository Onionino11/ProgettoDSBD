import os

MARKET_DATABASE_URL: str = os.environ["MARKET_DATABASE_URL"]
MARKET_PROVIDER: str = os.environ["MARKET_PROVIDER"].strip().lower()
MARKET_DATA_PORT: int = int(os.environ["MARKET_DATA_PORT"])
LOG_LEVEL: str = os.environ["LOG_LEVEL"].strip().upper()