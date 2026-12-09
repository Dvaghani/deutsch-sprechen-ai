"""Port for fetching bytes over HTTP, so tools that download files can be tested offline."""

from typing import Protocol


class FetchError(Exception):
    """A download failed: network error, bad status, timeout or a body over the size limit."""


class Fetcher(Protocol):
    def get(self, url: str, *, max_bytes: int) -> bytes:
        """Return the body of ``url``. Raise ``FetchError`` on any failure, including a body
        larger than ``max_bytes``."""
        ...
