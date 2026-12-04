import uuid
import httpx

from app.config import PORTFOLIO_URL


class PortfolioClientError(Exception):
    pass


async def create_portfolio(user_id: uuid.UUID) -> None:
    url = f"{PORTFOLIO_URL}/portfolios"
    try:
        async with httpx.AsyncClient(timeout=5.0) as http_client:
            response = await http_client.post(url, json={"user_id": str(user_id)})
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise PortfolioClientError(
            f"Impossibile creare il portafoglio per l'utente {user_id}: {exc}"
        ) from exc


async def freeze_portfolio(user_id: uuid.UUID) -> None:
    url = f"{PORTFOLIO_URL}/portfolios/{user_id}/freeze"
    try:
        async with httpx.AsyncClient(timeout=5.0) as http_client:
            response = await http_client.post(url)
            if response.status_code == 404:
                return
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise PortfolioClientError(
            f"Impossibile congelare il portafoglio per l'utente {user_id}: {exc}"
        ) from exc