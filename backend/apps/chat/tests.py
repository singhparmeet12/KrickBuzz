import asyncio
from concurrent.futures import ThreadPoolExecutor
import os
import time
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import MagicMock, patch

from channels.db import database_sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.test import TestCase, TransactionTestCase, override_settings
import redis
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.ai.services.moderation import (
    ModerationResult,
    ModerationServiceUnavailableError,
    moderate_chat_message,
)
from apps.matches.models import Match
from apps.matches.routing import websocket_urlpatterns

from .models import ChatMessage
from .services import (
    LocalDevChatRateLimiter,
    RedisChatRateLimiter,
    post_chat_message,
    reset_local_dev_limiter,
)

TEST_CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    }
}


def _create_match(match_id="demo") -> Match:
    return Match.objects.create(
        id=match_id,
        name="India vs Australia — Chat Test",
        status=Match.Status.LIVE,
        team_a="India",
        team_b="Australia",
        batting_team="India",
        bowling_team="Australia",
        current_innings=1,
        overs_limit=20,
    )


def _auth_client(user: User) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {str(AccessToken.for_user(user))}")
    return client


def _mock_genai_client(response_text: str):
    client = MagicMock()
    client.models.generate_content.return_value = SimpleNamespace(text=response_text)
    return client


class GeminiModerationServiceTests(TestCase):
    """Tests Gemini moderation parsing, harmless banter, malformed JSON, and fail-closed errors."""

    @override_settings(GEMINI_API_KEY="test-key")
    def test_allows_harmless_cricket_banter(self):
        client = _mock_genai_client('{"decision": "allowed", "reason_category": "none"}')
        result = moderate_chat_message("Terrible shot selection, Australia will crush that line!", client=client)
        self.assertEqual(result.decision, "allowed")
        self.assertEqual(result.reason_category, "none")

    @override_settings(GEMINI_API_KEY="test-key")
    def test_blocks_harassment_with_category(self):
        client = _mock_genai_client('{"decision": "blocked", "reason_category": "harassment"}')
        result = moderate_chat_message("Targeted abuse placeholder", client=client)
        self.assertEqual(result.decision, "blocked")
        self.assertEqual(result.reason_category, "harassment")

    @override_settings(GEMINI_API_KEY="test-key")
    def test_malformed_or_inconsistent_response_fails_closed(self):
        for bad_text in (
            "not json at all",
            '{"decision": "maybe", "reason_category": "none"}',
            '{"decision": "blocked", "reason_category": "none"}',
            '{"decision": "allowed", "reason_category": "none", "extra": 1}',
            "",
        ):
            client = _mock_genai_client(bad_text)
            with self.assertRaises(ModerationServiceUnavailableError):
                moderate_chat_message("hello", client=client)

    @override_settings(GEMINI_API_KEY="test-key")
    def test_timeout_or_provider_error_fails_closed(self):
        client = MagicMock()
        client.models.generate_content.side_effect = TimeoutError("request timed out")
        with self.assertRaises(ModerationServiceUnavailableError):
            moderate_chat_message("hello", client=client)

    @override_settings(GEMINI_API_KEY="")
    def test_missing_api_key_fails_closed(self):
        with self.assertRaises(ModerationServiceUnavailableError):
            moderate_chat_message("hello")


@override_settings(DEBUG=True, REDIS_URL="")
class ChatAPITests(TestCase):
    """Tests POST/GET /api/matches/:id/chat, validation, 422, 429, 503, and privacy."""

    def setUp(self):
        reset_local_dev_limiter()
        self.match = _create_match("demo")
        self.fan = User.objects.create_user(
            email="chatter@example.com",
            password="StrongPassword123!",
            name="Virat Fan",
        )
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="StrongAdminPassword123!",
            name="Match Admin",
        )
        self.url = "/api/matches/demo/chat"

    def tearDown(self):
        reset_local_dev_limiter()

    @patch(
        "apps.chat.services.chat_service.moderate_chat_message",
        return_value=ModerationResult("allowed", "none", "gemini-2.5-flash"),
    )
    def test_successful_authenticated_chat_persists_and_normalizes(self, _mock_mod):
        client = _auth_client(self.fan)
        res = client.post(
            self.url,
            {
                "text": "  What   a  brilliant\nshot!  ",
                "userId": "forged-id",
                "moderationStatus": "APPROVED",
                "role": "ADMIN",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.json()
        self.assertEqual(data["matchId"], "demo")
        self.assertEqual(data["displayName"], "Virat Fan")
        self.assertEqual(data["text"], "What a brilliant shot!")
        self.assertEqual(data["moderationStatus"], "APPROVED")
        self.assertIn("id", data)
        self.assertIn("createdAt", data)
        self.assertNotIn("email", data)

        msg = ChatMessage.objects.get(pk=data["id"])
        self.assertEqual(msg.user, self.fan)

    def test_anonymous_submission_rejected(self):
        res = APIClient().post(self.url, {"text": "Hello!"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_empty_and_overlength_messages_rejected(self):
        client = _auth_client(self.fan)
        self.assertEqual(
            client.post(self.url, {"text": "   \n\t  "}, format="json").status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            client.post(self.url, {"text": "a" * 501}, format="json").status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    @patch(
        "apps.chat.services.chat_service.moderate_chat_message",
        return_value=ModerationResult("blocked", "harassment", "gemini-2.5-flash"),
    )
    def test_blocked_message_returns_422_and_is_not_persisted(self, _mock_mod):
        client = _auth_client(self.fan)
        res = client.post(self.url, {"text": "Abusive test message"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)
        data = res.json()
        self.assertEqual(data["error"], "message_rejected")
        self.assertEqual(data["category"], "harassment")
        self.assertEqual(ChatMessage.objects.count(), 0)

    @patch(
        "apps.chat.services.chat_service.moderate_chat_message",
        side_effect=ModerationServiceUnavailableError("Moderation service unavailable."),
    )
    def test_moderation_outage_returns_503_and_does_not_persist(self, _mock_mod):
        client = _auth_client(self.fan)
        res = client.post(self.url, {"text": "Normal message"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(res.json()["error"], "moderation_unavailable")
        self.assertEqual(ChatMessage.objects.count(), 0)

    @override_settings(DEBUG=False, REDIS_URL="")
    def test_production_refuses_in_memory_rate_limiter(self):
        client = _auth_client(self.fan)
        res = client.post(self.url, {"text": "Hello!"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    @patch(
        "apps.chat.services.chat_service.moderate_chat_message",
        return_value=ModerationResult("allowed", "none", "gemini-2.5-flash"),
    )
    def test_sixth_message_within_window_returns_429_and_resets_after_window(self, _mock_mod):
        client = _auth_client(self.fan)
        for i in range(5):
            res = client.post(self.url, {"text": f"Msg {i + 1}"}, format="json")
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        sixth = client.post(self.url, {"text": "Msg 6"}, format="json")
        self.assertEqual(sixth.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertIn("Retry-After", sixth.headers)
        self.assertEqual(ChatMessage.objects.count(), 5)

        # Verify reset after short window
        limiter = LocalDevChatRateLimiter(max_messages=5, window_seconds=1)
        for _ in range(5):
            self.assertTrue(limiter.check_and_reserve(str(self.fan.id)).allowed)
        self.assertFalse(limiter.check_and_reserve(str(self.fan.id)).allowed)
        time.sleep(1.05)
        self.assertTrue(limiter.check_and_reserve(str(self.fan.id)).allowed)

    def test_blocked_and_failed_moderation_do_not_consume_quota(self):
        client = _auth_client(self.fan)
        with patch(
            "apps.chat.services.chat_service.moderate_chat_message",
            return_value=ModerationResult("blocked", "spam", "gemini-2.5-flash"),
        ):
            for _ in range(6):
                res = client.post(self.url, {"text": "spam"}, format="json")
                self.assertEqual(res.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)

        # All 5 accepted-message slots must still be available!
        with patch(
            "apps.chat.services.chat_service.moderate_chat_message",
            return_value=ModerationResult("allowed", "none", "gemini-2.5-flash"),
        ):
            for i in range(5):
                res = client.post(self.url, {"text": f"Good {i}"}, format="json")
                self.assertEqual(res.status_code, status.HTTP_201_CREATED)

    def test_concurrent_rate_limit_cannot_be_bypassed(self):
        limiter = LocalDevChatRateLimiter(max_messages=5, window_seconds=10)

        def try_reserve(_):
            return limiter.check_and_reserve("same-user").allowed

        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(try_reserve, range(20)))

        self.assertEqual(results.count(True), 5)
        self.assertEqual(results.count(False), 15)

    def test_chat_history_public_bounded_and_hides_private_data(self):
        for i in range(4):
            ChatMessage.objects.create(
                user=self.fan,
                match=self.match,
                text=f"Message {i + 1}",
                moderation_status=ChatMessage.ModerationStatus.APPROVED,
            )

        res = APIClient().get(f"{self.url}?limit=2")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        messages = res.json()["messages"]
        self.assertEqual([m["text"] for m in messages], ["Message 3", "Message 4"])
        for m in messages:
            for forbidden in ("email", "password", "passwordHash", "token", "role"):
                self.assertNotIn(forbidden, m)

        # Invalid limit rejected
        self.assertEqual(
            APIClient().get(f"{self.url}?limit=500").status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        # Unknown match -> 404
        self.assertEqual(
            APIClient().get("/api/matches/missing/chat").status_code,
            status.HTTP_404_NOT_FOUND,
        )


@override_settings(DEBUG=True, REDIS_URL="", CHANNEL_LAYERS=TEST_CHANNEL_LAYERS)
class ChatWebSocketTests(TransactionTestCase):
    """Verifies accepted chat commits broadcast `chat` WS events and blocked ones do not."""

    def setUp(self):
        reset_local_dev_limiter()
        self.match = _create_match("demo")
        self.fan = User.objects.create_user(
            email="ws@chat.test",
            password="StrongPassword123!",
            name="Chat Fan",
        )

    def tearDown(self):
        reset_local_dev_limiter()

    def test_accepted_message_broadcasts_ws_chat_event_and_blocked_does_not(self):
        async def run():
            comm = WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/ws?matchId=demo&since=0")
            self.assertTrue((await comm.connect())[0])

            # Blocked message -> must NOT broadcast
            with self.assertRaises(Exception):
                await database_sync_to_async(post_chat_message)(
                    user=self.fan,
                    match_id="demo",
                    raw_text="Abusive text",
                    moderation_fn=lambda _: ModerationResult("blocked", "harassment", "gemini-2.5-flash"),
                )
            self.assertTrue(await comm.receive_nothing(timeout=0.1))

            # Accepted message -> broadcasts exact `chat` event schema
            msg = await database_sync_to_async(post_chat_message)(
                user=self.fan,
                match_id="demo",
                raw_text="What a yorker!",
                moderation_fn=lambda _: ModerationResult("allowed", "none", "gemini-2.5-flash"),
            )
            event = await comm.receive_json_from()
            self.assertEqual(event["type"], "chat")
            self.assertEqual(event["matchId"], "demo")
            self.assertEqual(event["message"]["id"], str(msg.id))
            self.assertEqual(event["message"]["displayName"], "Chat Fan")
            self.assertEqual(event["message"]["text"], "What a yorker!")
            self.assertIn("createdAt", event["message"])
            self.assertNotIn("email", event["message"])

            await comm.disconnect()

        asyncio.run(run())


@skipUnless(os.getenv("TEST_REDIS_URL"), "Set TEST_REDIS_URL to run live Redis rate limiter test")
class RedisRateLimiterIntegrationTests(TestCase):
    """Live Redis Lua sliding-window integration test (skipped when TEST_REDIS_URL unset)."""

    def test_redis_sliding_window_enforces_five_per_ten_seconds(self):
        client = redis.from_url(os.environ["TEST_REDIS_URL"], decode_responses=True)
        user_id = f"test-rl-{int(time.time() * 1000)}"
        limiter = RedisChatRateLimiter(client, max_messages=5, window_seconds=10)
        try:
            tokens = []
            for _ in range(5):
                r = limiter.check_and_reserve(user_id)
                self.assertTrue(r.allowed)
                tokens.append(r.token)
            denied = limiter.check_and_reserve(user_id)
            self.assertFalse(denied.allowed)
            self.assertGreaterEqual(denied.retry_after_seconds, 1)

            limiter.release(user_id, tokens[0])
            self.assertTrue(limiter.check_and_reserve(user_id).allowed)
        finally:
            client.delete(f"krikbuzz:chat:rl:{user_id}")
