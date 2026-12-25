"""
ASGI entrypoint for Krikbuzz Live (Daphne + Django Channels).

Routes HTTP requests to Django and WebSocket connections (/ws) to the
native WebSocket consumer added in Phase 4.
"""

import os

from channels.routing import ProtocolTypeRouter, URLRouter
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Initialize Django ASGI app before importing routing/consumers.
django_asgi_app = get_asgi_application()

websocket_urlpatterns = [
    # Populated in Phase 4: path("ws", MatchConsumer.as_asgi())
]

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": URLRouter(websocket_urlpatterns),
    }
)
