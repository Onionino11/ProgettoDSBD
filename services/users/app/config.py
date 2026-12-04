import os
from dotenv import load_dotenv

load_dotenv()


DATABASE_URL: str = os.environ["USERS_DATABASE_URL"]
PORTFOLIO_URL: str = os.environ["PORTFOLIO_HTTP_URL"]
USERS_PORT: int = int(os.environ["USERS_PORT"])
LOG_LEVEL: str = os.environ["LOG_LEVEL"]
SERVICE_NAME: str = "users"
RETENTION_MONTHS: int = 12