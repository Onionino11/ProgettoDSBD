import asyncio
import uuid
import httpx

from app.config import PORTFOLIO_URL
from app.observability import outgoing_http_headers


class PortfolioClientError(Exception):
    pass


async def create_portfolio(user_id: uuid.UUID) -> None:
    url = f"{PORTFOLIO_URL}/portfolios"
    try:
        async with httpx.AsyncClient(timeout=2.0) as http_client:
            response = await http_client.post(
                url,
                json={"user_id": str(user_id)},
                headers=outgoing_http_headers(),
            )
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise PortfolioClientError(
            f"Impossibile creare il portafoglio per l'utente {user_id}: {exc}"
        ) from exc


async def freeze_portfolio(user_id: uuid.UUID) -> None:
    url = f"{PORTFOLIO_URL}/portfolios/{user_id}/freeze"
    headers = outgoing_http_headers()
    last_exc: Exception | None = None

    for attempt in range(2):
        try:
            async with httpx.AsyncClient(timeout=2.0) as http_client:
                response = await http_client.patch(url, headers=headers)
                if response.status_code == 404:
                    return
                response.raise_for_status()
                return
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            last_exc = exc
            if attempt == 0:
                await asyncio.sleep(0.2)
                continue
            break
        except httpx.HTTPStatusError as exc:
            raise PortfolioClientError(
                f"Impossibile congelare il portafoglio per l'utente {user_id}: {exc}"
            ) from exc

    raise PortfolioClientError(
        f"Impossibile congelare il portafoglio per l'utente {user_id}: {last_exc}"
    ) from last_exc