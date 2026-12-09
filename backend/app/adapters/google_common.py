"""Credentials and error translation shared by the Google Cloud speech adapters.

The Google libraries are imported inside the functions so the app starts without them being
configured. Credentials are never logged; error messages carry the service's reason only.
"""

import logging
from pathlib import Path
from typing import NamedTuple

from google.auth.credentials import Credentials

from app.ports.speech import (
    SpeechAuthError,
    SpeechCredentialsError,
    SpeechError,
    SpeechNetworkError,
    SpeechQuotaError,
)

logger = logging.getLogger(__name__)

CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
CREDENTIALS_HELP = (
    "Set GOOGLE_APPLICATION_CREDENTIALS to a service-account JSON key file "
    "(or TUTOR_GOOGLE_CREDENTIALS_FILE); see the README speech section"
)


class GoogleIdentity(NamedTuple):
    credentials: Credentials
    project_id: str | None


def load_google_identity(credentials_file: Path | None) -> GoogleIdentity:
    """Load service-account credentials once; raise ``SpeechCredentialsError`` when unusable."""
    import google.auth
    from google.auth.exceptions import DefaultCredentialsError
    from google.oauth2 import service_account

    scopes = [CLOUD_PLATFORM_SCOPE]
    try:
        if credentials_file is not None:
            if not credentials_file.is_file():
                raise SpeechCredentialsError(
                    f"Google credentials file not found: {credentials_file}. {CREDENTIALS_HELP}"
                )
            service_account_credentials = service_account.Credentials.from_service_account_file(
                str(credentials_file), scopes=scopes
            )
            credentials, project_id = (
                service_account_credentials,
                service_account_credentials.project_id,
            )
        else:
            credentials, project_id = google.auth.default(scopes=scopes)
    except (DefaultCredentialsError, ValueError) as exc:
        raise SpeechCredentialsError(
            f"No usable Google credentials ({exc}). {CREDENTIALS_HELP}"
        ) from exc
    return GoogleIdentity(credentials, project_id)


def google_call_errors() -> tuple[type[Exception], ...]:
    """Exception types a Google client call raises for service, auth and transport failures."""
    from google.api_core.exceptions import GoogleAPICallError, RetryError
    from google.auth.exceptions import GoogleAuthError

    return (GoogleAPICallError, RetryError, GoogleAuthError)


def translate_google_error(exc: Exception, action: str) -> SpeechError:
    """Map a Google client exception to the speech error that says what to fix."""
    from google.api_core import exceptions as api
    from google.auth import exceptions as auth

    reason = f"{type(exc).__name__}: {exc}"
    if isinstance(exc, api.Unauthenticated | api.PermissionDenied | auth.RefreshError):
        return SpeechAuthError(
            f"Google rejected the credentials for {action}; check the key file, that the API is "
            f"enabled for the project and that billing is on ({reason})"
        )
    if isinstance(exc, api.ResourceExhausted | api.TooManyRequests):
        return SpeechQuotaError(f"Google quota or rate limit reached for {action} ({reason})")
    if isinstance(
        exc,
        api.ServiceUnavailable
        | api.DeadlineExceeded
        | api.GatewayTimeout
        | api.RetryError
        | auth.TransportError,
    ):
        return SpeechNetworkError(f"Could not reach Google for {action} ({reason})")
    return SpeechError(f"Google {action} failed ({reason})")
