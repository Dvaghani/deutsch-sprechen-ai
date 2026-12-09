"""``Fetcher`` over urllib: HTTPS only, hosts allow-listed, every call with a timeout and a size
limit, and a generic User-Agent."""

import logging
import urllib.error
import urllib.request
from typing import IO
from urllib.parse import urlsplit

from app.ports.http import FetchError

logger = logging.getLogger(__name__)

ALLOWED_HOSTS = frozenset({"api.github.com", "raw.githubusercontent.com"})
USER_AGENT = "german-tutor-content-tools"
DEFAULT_TIMEOUT_SECONDS = 30.0
_CHUNK_BYTES = 64 * 1024


class UrllibFetcher:
    def __init__(self, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        self._timeout = timeout_seconds

    def get(self, url: str, *, max_bytes: int) -> bytes:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
            raise FetchError(f"refusing to fetch {url!r}: only https://{sorted(ALLOWED_HOSTS)}")
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310  # scheme and host checked above
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:  # noqa: S310  # same request
                body = _read_limited(response, max_bytes)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise FetchError(f"cannot fetch {url}: {exc}") from exc
        logger.debug("fetched %s (%d bytes)", url, len(body))
        return body


def _read_limited(response: IO[bytes], max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while chunk := response.read(_CHUNK_BYTES):
        total += len(chunk)
        if total > max_bytes:
            raise FetchError(f"response is larger than the {max_bytes} byte limit")
        chunks.append(chunk)
    return b"".join(chunks)
