import os
from dotenv import load_dotenv

load_dotenv()

SERVICE_NAME: str = os.environ.get("SERVICE_NAME", "orders")
ORDERS_PORT: int = int(os.environ.get("ORDERS_PORT", "8004"))
DATABASE_URL: str = os.environ["ORDERS_DATABASE_URL"]
MARKET_DATA_URL: str = os.environ["MARKET_DATA_SERVICE_URL"]
PORTFOLIO_GRPC_ADDR: str = os.environ["PORTFOLIO_GRPC_ADDR"]
LOG_LEVEL: str = os.environ.get("LOG_LEVEL", "INFO")

REMOTE_TIMEOUT_SECONDS: float = 2.0
RETRY_DELAY_SECONDS: float = 0.2