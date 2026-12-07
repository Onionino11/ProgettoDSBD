import os
#La funzione os.getenv() legge una variabile d'ambiente. Se non è disponibile, utilizza il valore predefinito.
SERVICE_NAME = os.getenv("SERVICE_NAME", "portfolio")
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

# Obbligatoria: contiene le credenziali, se manca il servizio non deve partire
DATABASE_URL: str = os.environ["PORTFOLIO_DATABASE_URL"]

# Non sensibili: hanno un default valido nella rete Compose
USERS_SERVICE_URL: str = os.getenv("USERS_SERVICE_URL", "http://users:8001")
GRPC_PORT: int = int(os.getenv("PORTFOLIO_GRPC_PORT", "50051"))

HTTP_TIMEOUT = 2.0      # secondi, per ogni chiamata remota
RETRY_PAUSE = 0.2       # pausa prima dell'unico retry
