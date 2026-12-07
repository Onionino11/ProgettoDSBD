import time
import uuid

import httpx

from .config import HTTP_TIMEOUT, RETRY_PAUSE, USERS_SERVICE_URL
from .observability import outgoing_http_headers


class UsersUnavailable(Exception):
    pass


def user_exists(user_id: uuid.UUID) -> bool:
    """GET /users/{id}: timeout 2s, 1 solo retry su errori di trasporto."""
    url = f"{USERS_SERVICE_URL}/users/{user_id}"
    for attempt in (1, 2):
        try:
            r = httpx.get(url, headers=outgoing_http_headers(), timeout=HTTP_TIMEOUT)
        except httpx.TransportError:           # include i timeout. Se si verifica un problema al primo tentativo aspetto 0,2 secondi e riprovo. Se anche il secondo tentativo fallisce, sollevo UsersUnavailable.


            if attempt == 1:
                time.sleep(RETRY_PAUSE)
                continue
            raise UsersUnavailable()
        if r.status_code == 200: #se utente esiste 200
            return True
        if r.status_code == 404: #se utente npn esiste 404
            return False
        raise UsersUnavailable()               # 5xx o risposta inattesa: nessun retry