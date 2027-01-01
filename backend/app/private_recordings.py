"""Explicit single-owner recording access; no implicit hosted trust or legacy ownership."""
import base64
import binascii
import hmac
import uuid
from urllib.parse import urlsplit

from fastapi import Request, HTTPException
from backend.app.config import settings

LOCAL_OWNER = "00000000-0000-4000-a000-000000000002"
LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def private_owner(request: Request) -> str:
    mode = settings.PRIVATE_RECORDING_MODE
    if mode == "local":
        # A reverse proxy must never accidentally turn a public service into
        # trusted local access. Require the explicitly configured loopback binding.
        peer = request.client.host if request.client else ""
        if (settings.HOST not in LOOPBACK or peer not in LOOPBACK
            or request.url.hostname not in LOOPBACK or settings.is_supabase_configured
            or any(header in request.headers for header in ("forwarded","x-forwarded-for","x-real-ip","x-forwarded-host","x-forwarded-proto"))):
            raise HTTPException(403, "Local recording access is restricted to the explicit loopback installation.")
        if request.method not in {"GET","HEAD","OPTIONS"} and request.headers.get("origin"):
            origin = urlsplit(request.headers["origin"])
            if origin.scheme not in {"http","https"} or origin.hostname not in LOOPBACK:
                raise HTTPException(403,"Local recording changes require a loopback origin.")
        return LOCAL_OWNER
    if mode != "owner":
        raise HTTPException(403, "Private recording access is disabled. The bundled demo is still available.")
    try:
        owner = str(uuid.UUID(settings.PRIVATE_RECORDING_OWNER_ID))
    except (ValueError,TypeError,AttributeError):
        raise HTTPException(503,"Private recording ownership is not configured.")
    password=settings.PRIVATE_RECORDING_TOKEN
    if (owner==LOCAL_OWNER or len(password)<32 or len(set(password))<12 or
        any(word in password.lower() for word in ("placeholder","change-me","changeme","your_","example"))):
        raise HTTPException(503,"Private recording ownership is not configured.")
    origin = urlsplit(settings.PRIVATE_RECORDING_ORIGIN)
    if (request.url.scheme != "https" or origin.scheme != "https" or
        not origin.netloc or origin.netloc != request.url.netloc or origin.path not in ("","/") or
        origin.query or origin.fragment or origin.username or origin.password):
        raise HTTPException(403,"Private hosted recordings require HTTPS and an exact configured origin.")
    # Basic auth supports browser media range requests on the same authenticated
    # origin. Never put the secret in a URL or frontend build.
    try:
        scheme,encoded=request.headers.get("authorization","").split(" ",1)
        name,supplied=base64.b64decode(encoded,validate=True).decode("utf-8").split(":",1)
        valid=scheme.lower()=="basic" and name=="owner" and hmac.compare_digest(supplied.encode(),password.encode())
    except (ValueError,UnicodeError,binascii.Error):
        valid=False
    if not valid:
        raise HTTPException(401,"Private recording authorization required.",headers={"WWW-Authenticate":'Basic realm="ClassTrace private recordings", charset="UTF-8"'})
    if request.method not in {"GET","HEAD","OPTIONS"}:
        # Browsers may send ambient Basic credentials; reject cross-site writes.
        if request.headers.get("origin") != settings.PRIVATE_RECORDING_ORIGIN.rstrip("/"):
            raise HTTPException(403,"Private recording changes require the configured same origin.")
    return owner
