"""`python -m academy`: serve the API and the built frontend."""

import logging

import uvicorn

from .config import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# Behind `tailscale serve` on localhost: trust its X-Forwarded-* headers.
uvicorn.run("academy.main:app", host=settings.host, port=settings.port, proxy_headers=True,
            forwarded_allow_ips="127.0.0.1")
