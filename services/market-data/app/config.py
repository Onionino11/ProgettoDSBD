import os
from dotenv import load_dotenv

load_dotenv()

SERVICE_NAME: str = os.getenv("SERVICE_NAME", "market-data")
MARKET_DATABASE_URL: str = os.environ["MARKET_DATABASE_URL"]
MARKET_PROVIDER: str = os.getenv("MARKET_PROVIDER", "mock").strip().lower()
MARKET_DATA_PORT: int = int(os.getenv("MARKET_DATA_PORT", "8002"))
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").strip().upper()

PROVIDER_TIMEOUT_SECONDS: float = 10.0
RETRY_DELAY_SECONDS: float = 0.2
