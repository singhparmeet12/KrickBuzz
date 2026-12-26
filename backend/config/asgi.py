"""
ASGI entrypoint for Krikbuzz Live (Daphne + Django Channels).

Routes HTTP requests to Django and native WebSocket connections (/ws) to
MatchConsumer.
"""

import os

from channels.routing import ProtocolTypeRouter, URLRouter
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Initialize Django ASGI app before importing routing/consumers.
django_asgi_app = get_asgi_application()

from apps.matches.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": URLRouter(websocket_urlpatterns),
    }
)
