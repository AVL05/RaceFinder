"""Protege las escrituras frente a otras páginas web abiertas en el mismo navegador.

CORS impide a otra web leer las respuestas, pero un formulario o una subida de archivos llegan a localhost sin
consulta previa. El navegador sí indica quién los envía en la cabecera Origin."""
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

READ_METHODS = {"GET", "HEAD", "OPTIONS"}


class OriginGuardMiddleware:
    """Admite escrituras del mismo origen, de los orígenes configurados y de clientes sin Origin (scripts)."""

    def __init__(self, app, allowed_origins):
        self.app, self.allowed = app, set(allowed_origins)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] not in READ_METHODS:
            headers = Headers(scope=scope)
            origin = headers.get("origin")
            if origin is not None and origin not in self.allowed and urlsplit(origin).netloc != headers.get("host"):
                response = JSONResponse({"detail": "Petición rechazada: llega desde otra página web"}, status_code=403)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


class SecurityHeadersMiddleware:
    """Impide que otra web incruste las fotos o la interfaz, y que el navegador adivine tipos de archivo."""

    HEADERS = [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"),
               (b"cross-origin-resource-policy", b"same-origin"), (b"referrer-policy", b"no-referrer")]

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        async def add(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), *self.HEADERS]
            await send(message)

        await self.app(scope, receive, add if scope["type"] == "http" else send)
