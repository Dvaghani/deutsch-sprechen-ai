"""Learner dictionary endpoint (``GET /api/lexicon``).

Loaded once at startup from ``content/lexicon/`` via ``read_lexicon`` and pre-serialised with an
ETag so the browser downloads the dictionary once and revalidates cheaply with 304 Not Modified.
"""

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.adapters.content.lexicon_files import read_lexicon

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/lexicon", tags=["lexicon"])

LEXICON_CACHE_CONTROL = "public, max-age=300"


@dataclass(frozen=True)
class LexiconPayload:
    """Pre-serialised JSON bytes and strong ETag computed once at startup."""

    body: bytes
    etag: str


def get_lexicon_payload(request: Request) -> LexiconPayload:
    payload: LexiconPayload = request.app.state.lexicon_payload
    return payload


LexiconPayloadDep = Annotated[LexiconPayload, Depends(get_lexicon_payload)]


def build_lexicon_payload(content_dir: Path) -> LexiconPayload:
    """Load the lexicon from ``content_dir`` and serialise it into one compact JSON payload."""
    lexicon, issues = read_lexicon(content_dir)
    if issues:
        logger.warning("Lexicon loaded with %d issue(s); invalid entries skipped", len(issues))
    if lexicon is None:
        document: dict[str, object] = {"entries": {}, "forms": {}}
    else:
        entries = {
            key: entry.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
            for key, entry in sorted(lexicon.entries.items())
        }
        forms = {
            form: [link.model_dump(mode="json", exclude_none=True) for link in links]
            for form, links in sorted(lexicon.forms.items())
        }
        document = {"entries": entries, "forms": forms}
    body = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    etag = f'"{hashlib.sha256(body).hexdigest()[:16]}"'
    logger.info(
        "Loaded lexicon (%d entries, %d forms, %d bytes, etag=%s)",
        len(lexicon.entries) if lexicon else 0,
        len(lexicon.forms) if lexicon else 0,
        len(body),
        etag,
    )
    return LexiconPayload(body=body, etag=etag)


def _etag_matches(if_none_match: str | None, etag: str) -> bool:
    if not if_none_match:
        return False
    for raw_tag in if_none_match.split(","):
        candidate = raw_tag.strip()
        if candidate == "*":
            return True
        if candidate.startswith("W/"):
            candidate = candidate[2:].strip()
        if candidate == etag:
            return True
    return False


@router.get("")
def get_lexicon(request: Request, payload: LexiconPayloadDep) -> Response:
    headers = {
        "ETag": payload.etag,
        "Cache-Control": LEXICON_CACHE_CONTROL,
    }
    if _etag_matches(request.headers.get("if-none-match"), payload.etag):
        return Response(status_code=304, headers=headers)
    return Response(content=payload.body, media_type="application/json", headers=headers)
