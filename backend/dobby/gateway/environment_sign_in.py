"""How to sign in to the gateway that the environment names."""

import json

from pydantic import SecretStr

from dobby.contract import EntraCloud, GatewaySignInWrite, SignInMethod
from dobby.core.config import Settings
from dobby.core.errors import Invalid

from .sign_in.google import read_file


def read_sign_in(settings: Settings) -> GatewaySignInWrite | None:
    """None for a key, or for nothing."""
    match _method(settings):
        case SignInMethod.AWS:
            return GatewaySignInWrite(
                method=SignInMethod.AWS,
                access_key_id=settings.aws_access_key_id or "",
                secret_access_key=read_secret(settings.aws_secret_access_key) or "",
                session_token=read_secret(settings.aws_session_token) or "",
                region=settings.gateway_region or "",
            )
        case SignInMethod.GOOGLE:
            return GatewaySignInWrite(
                method=SignInMethod.GOOGLE,
                service_account=read_secret(settings.google_service_account) or "",
            )
        case SignInMethod.ENTRA:
            return GatewaySignInWrite(
                method=SignInMethod.ENTRA,
                cloud=_cloud(settings.entra_cloud),
                tenant_id=settings.entra_tenant_id or "",
                client_id=settings.entra_client_id or "",
                client_secret=read_secret(settings.entra_client_secret) or "",
                scope=settings.entra_scope or "",
            )
        case SignInMethod.OAUTH:
            return GatewaySignInWrite(
                method=SignInMethod.OAUTH,
                token_url=settings.oauth_token_url or "",
                client_id=settings.oauth_client_id or "",
                client_secret=read_secret(settings.oauth_client_secret) or "",
                scope=settings.oauth_scope or "",
                audience=settings.oauth_audience or "",
            )
    return None


def _method(settings: Settings) -> SignInMethod:
    """What was named, or what the filled in lines can only mean."""
    if named := (settings.gateway_auth or "").strip().lower():
        try:
            return SignInMethod(named)
        except ValueError:
            known = ", ".join(SignInMethod)
            raise Invalid(f'DOBBY_GATEWAY_AUTH is "{named}". Use one of: {known}.') from None
    if settings.gateway_key:
        return SignInMethod.KEY
    if settings.aws_access_key_id:
        return SignInMethod.AWS
    if settings.google_service_account:
        return SignInMethod.GOOGLE
    if settings.entra_client_id:
        return SignInMethod.ENTRA
    return SignInMethod.OAUTH if settings.oauth_client_id else SignInMethod.KEY


def _cloud(named: str | None) -> EntraCloud:
    try:
        return EntraCloud((named or EntraCloud.PUBLIC).strip().lower())
    except ValueError:
        known = ", ".join(EntraCloud)
        raise Invalid(f'DOBBY_ENTRA_CLOUD is "{named}". Use one of: {known}.') from None


def project_of(sign_in: GatewaySignInWrite | None) -> str:
    """The Google Cloud project that a service account's file names."""
    if sign_in is None or not sign_in.service_account:
        return ""
    return read_file(sign_in.service_account)["project_id"]


def read_headers(settings: Settings) -> dict[str, str | None]:
    text = read_secret(settings.gateway_secret_headers)
    if not text:
        return {}
    try:
        headers = json.loads(text)
    except ValueError:
        headers = None
    if not isinstance(headers, dict) or not all(isinstance(v, str) for v in headers.values()):
        raise Invalid('DOBBY_GATEWAY_SECRET_HEADERS must look like {"Name": "value"}.')
    return headers


def read_secret(secret: SecretStr | None) -> str | None:
    return None if secret is None else secret.get_secret_value().strip()
