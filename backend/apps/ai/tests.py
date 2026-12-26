import asyncio
from io import StringIO
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from channels.db import database_sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.core.management import call_command
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from apps.matches.models import AICommentary, Ball, Match
from apps.matches.realtime import publish_delivery_event
from apps.matches.routing import websocket_urlpatterns
from apps.matches.services import DeliverySpec, record_delivery

from .services import (
    AskServiceUnavailableError,
    build_match_context,
    process_commentary_job,
    process_pending_commentary_batch,
)

TEST_CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    }
}


def _create_match(match_id="demo", overs_limit=20) -> Match:
    return Match.objects.create(
        id=match_id,
        name="India vs Australia — AI Test",
        status=Match.Status.LIVE,
        team_a="India",
        team_b="Australia",
        batting_team="India",
        bowling_team="Australia",
        current_innings=1,
        overs_limit=overs_limit,
        current_striker="Rohit Sharma",
        current_non_striker="Virat Kohli",
        current_bowler="Mitchell Starc",
    )


def _mock_genai(text: str):
    client = MagicMock()
    client.models.generate_content.return_value = SimpleNamespace(text=text)
    return client


@override_settings(CHANNEL_LAYERS=TEST_CHANNEL_LAYERS)
class AsyncCommentaryPipelineTests(TransactionTestCase):
    """Tests async enqueue, worker processing, idempotency, fallback, and WS broadcast."""

    def setUp(self):
        self.match = _create_match("demo")

    def test_ball_persistence_does_not_call_gemini_and_enqueues_after_commit(self):
        with patch("apps.ai.services.commentary._generate_with_gemini") as mock_gemini:
            event = record_delivery(
                "demo",
                DeliverySpec(batter_runs=4),
                on_persisted=publish_delivery_event,
            )
            mock_gemini.assert_not_called()

        ball = Ball.objects.get(match=self.match, seq=event.seq)
        comm = AICommentary.objects.get(ball=ball)
        self.assertEqual(comm.status, AICommentary.Status.PENDING)

    def test_rollback_does_not_enqueue_commentary(self):
        with patch.object(Match, "save", side_effect=RuntimeError("DB failure")):
            with self.assertRaises(RuntimeError):
                record_delivery(
                    "demo",
                    DeliverySpec(batter_runs=6),
                    on_persisted=publish_delivery_event,
                )
        self.assertEqual(AICommentary.objects.count(), 0)

    def test_commentary_persists_broadcasts_ws_and_ignores_duplicates(self):
        async def run():
            comm_ws = WebsocketCommunicator(
                URLRouter(websocket_urlpatterns),
                "/ws?matchId=demo&since=0",
            )
            self.assertTrue((await comm_ws.connect())[0])

            event = await database_sync_to_async(record_delivery)(
                "demo",
                DeliverySpec(batter_runs=4),
                on_persisted=publish_delivery_event,
            )
            ball_msg = await comm_ws.receive_json_from()
            self.assertEqual(ball_msg["type"], "ball")

            ball = await database_sync_to_async(Ball.objects.get)(
                match=self.match, seq=event.seq
            )
            fake_client = _mock_genai("Cracked through the covers for a crisp four.")

            saved = await database_sync_to_async(process_commentary_job)(
                ball.id,
                client=fake_client,
            )
            self.assertEqual(saved.status, AICommentary.Status.GENERATED)
            self.assertEqual(saved.text, "Cracked through the covers for a crisp four.")

            ws_comm = await comm_ws.receive_json_from()
            self.assertEqual(ws_comm["type"], "commentary")
            self.assertEqual(ws_comm["matchId"], "demo")
            self.assertEqual(ws_comm["seq"], event.seq)
            self.assertEqual(ws_comm["text"], "Cracked through the covers for a crisp four.")
            self.assertEqual(ws_comm["source"], "ai")
            self.assertIn("createdAt", ws_comm)

            # Duplicate invocation must NOT call Gemini again or emit a second WS event.
            again = await database_sync_to_async(process_commentary_job)(
                ball.id,
                client=fake_client,
            )
            self.assertEqual(again.id, saved.id)
            self.assertEqual(fake_client.models.generate_content.call_count, 1)
            self.assertTrue(await comm_ws.receive_nothing(timeout=0.1))

            await comm_ws.disconnect()

        asyncio.run(run())

    def test_failed_commentary_retries_then_marks_failed_without_ws_broadcast(self):
        async def run():
            comm_ws = WebsocketCommunicator(
                URLRouter(websocket_urlpatterns),
                "/ws?matchId=demo&since=0",
            )
            self.assertTrue((await comm_ws.connect())[0])

            event = await database_sync_to_async(record_delivery)(
                "demo",
                DeliverySpec(batter_runs=1),
                on_persisted=publish_delivery_event,
            )
            await comm_ws.receive_json_from()  # consume ball msg

            ball = await database_sync_to_async(Ball.objects.get)(
                match=self.match, seq=event.seq
            )
            failing = MagicMock()
            failing.models.generate_content.side_effect = TimeoutError("timeout")

            # Attempt 1 -> stays PENDING
            r1 = await database_sync_to_async(process_commentary_job)(
                ball.id, client=failing, allow_fallback=False, max_retries=2
            )
            self.assertEqual(r1.status, AICommentary.Status.PENDING)
            self.assertEqual(r1.retry_count, 1)

            # Attempt 2 -> FAILED, NOT broadcast!
            r2 = await database_sync_to_async(process_commentary_job)(
                ball.id, client=failing, allow_fallback=False, max_retries=2
            )
            self.assertEqual(r2.status, AICommentary.Status.FAILED)
            self.assertEqual(r2.retry_count, 2)
            self.assertTrue(await comm_ws.receive_nothing(timeout=0.1))

            # Attempt 3 -> capped, does NOT call Gemini again (no infinite loop!)
            await database_sync_to_async(process_commentary_job)(
                ball.id, client=failing, allow_fallback=False, max_retries=2
            )
            self.assertEqual(failing.models.generate_content.call_count, 2)

            await comm_ws.disconnect()

        asyncio.run(run())

    def test_gemini_outage_does_not_stop_simulation_and_uses_labeled_fallback(self):
        # Record 2 balls even with Gemini completely unconfigured
        with override_settings(GEMINI_API_KEY=""):
            e1 = record_delivery("demo", DeliverySpec(batter_runs=6), on_persisted=publish_delivery_event)
            e2 = record_delivery("demo", DeliverySpec(is_wicket=True, dismissal_type=Ball.DismissalType.BOWLED), on_persisted=publish_delivery_event)

        self.assertEqual([e1.seq, e2.seq], [1, 2])
        self.assertEqual(AICommentary.objects.filter(status=AICommentary.Status.PENDING).count(), 2)

        failing = MagicMock()
        failing.models.generate_content.side_effect = RuntimeError("provider down")
        # Exhaust retries -> explicitly labeled FALLBACK
        process_pending_commentary_batch(limit=10, client=failing, allow_fallback=True, max_retries=1)

        c1 = AICommentary.objects.get(ball__seq=1)
        c2 = AICommentary.objects.get(ball__seq=2)
        self.assertEqual(c1.status, AICommentary.Status.FALLBACK)
        self.assertEqual(c1.model_name, "deterministic-fallback")
        self.assertIn("SIX", c1.text)
        self.assertEqual(c2.status, AICommentary.Status.FALLBACK)
        self.assertIn("Wicket", c2.text)

    @override_settings(GEMINI_API_KEY="")
    def test_commentary_worker_command_once(self):
        record_delivery("demo", DeliverySpec(batter_runs=0), on_persisted=publish_delivery_event)
        with patch("apps.ai.services.commentary._generate_with_gemini", return_value=("Quiet dot ball.", "gemini-3.5-flash-lite")):
            call_command("run_commentary_worker", "--once", "--batch-size", "5", stdout=StringIO())

        comm = AICommentary.objects.get(ball__seq=1)
        self.assertEqual(comm.status, AICommentary.Status.GENERATED)
        self.assertEqual(comm.text, "Quiet dot ball.")

    def test_rate_limit_429_fast_fallback_and_enters_cooldown(self):
        class FakeRateLimitError(RuntimeError):
            code = 429
            status = "RESOURCE_EXHAUSTED"
            message = "Quota exceeded for quota metric"

        record_delivery("demo", DeliverySpec(batter_runs=1), on_persisted=publish_delivery_event)
        record_delivery("demo", DeliverySpec(batter_runs=4), on_persisted=publish_delivery_event)
        record_delivery("demo", DeliverySpec(batter_runs=0), on_persisted=publish_delivery_event)

        failing = MagicMock()
        failing.models.generate_content.side_effect = FakeRateLimitError("429")
        worker_state = {"last_ai_call_at": None, "cooldown_until": 0.0}

        with override_settings(GEMINI_API_KEY="test-key"):
            count = process_pending_commentary_batch(
                limit=10,
                client=failing,
                allow_fallback=True,
                max_retries=3,
                min_interval_seconds=6.0,
                rate_limit_cooldown_seconds=30.0,
                state=worker_state,
            )

        self.assertEqual(count, 3)
        # Only 1 Gemini call fired across all 3 pending jobs; cooldown halted the rest!
        self.assertEqual(failing.models.generate_content.call_count, 1)
        self.assertGreater(worker_state["cooldown_until"], 0.0)
        # All 3 jobs are finalized with labeled FALLBACK (no PENDING backlog, no 3x retry spam).
        self.assertEqual(
            AICommentary.objects.filter(status=AICommentary.Status.FALLBACK).count(), 3
        )
        self.assertEqual(
            AICommentary.objects.filter(model_name="deterministic-fallback").count(), 3
        )

    def test_non_retryable_400_falls_back_immediately(self):
        class FakeBadRequestError(RuntimeError):
            code = 400
            status = "INVALID_ARGUMENT"
            message = "Bad request"

        event = record_delivery("demo", DeliverySpec(batter_runs=2), on_persisted=publish_delivery_event)
        ball = Ball.objects.get(match=self.match, seq=event.seq)
        failing = MagicMock()
        failing.models.generate_content.side_effect = FakeBadRequestError("400")

        saved = process_commentary_job(
            ball.id,
            client=failing,
            allow_fallback=True,
            max_retries=3,
        )
        self.assertEqual(saved.status, AICommentary.Status.FALLBACK)
        self.assertEqual(saved.retry_count, 1)
        self.assertEqual(failing.models.generate_content.call_count, 1)

    def test_pacing_min_interval_limits_ai_calls_without_backlog(self):
        record_delivery("demo", DeliverySpec(batter_runs=0), on_persisted=publish_delivery_event)
        record_delivery("demo", DeliverySpec(batter_runs=6), on_persisted=publish_delivery_event)

        fake_client = _mock_genai("Smashed over long-on for a massive six!")
        worker_state = {"last_ai_call_at": None, "cooldown_until": 0.0}

        with override_settings(GEMINI_API_KEY="test-key"):
            count = process_pending_commentary_batch(
                limit=10,
                client=fake_client,
                allow_fallback=True,
                max_retries=3,
                min_interval_seconds=60.0,
                rate_limit_cooldown_seconds=30.0,
                state=worker_state,
            )

        self.assertEqual(count, 2)
        self.assertEqual(fake_client.models.generate_content.call_count, 1)
        # Newest ball (seq=2, the six!) got AI commentary; older ball got labeled FALLBACK.
        c2 = AICommentary.objects.get(ball__seq=2)
        c1 = AICommentary.objects.get(ball__seq=1)
        self.assertEqual(c2.status, AICommentary.Status.GENERATED)
        self.assertEqual(c1.status, AICommentary.Status.FALLBACK)
        self.assertEqual(c1.error_message, "Paced")


class AskTheMatchAPITests(TestCase):
    """Tests POST /api/matches/:id/ask grounding, validation, fake-input defense, and 503."""

    def setUp(self):
        self.client = APIClient()
        self.match = _create_match("demo")
        self.url = "/api/matches/demo/ask"

        # Persist real deliveries:
        # Ball 1: Rohit 4 (stays on strike)
        # Ball 2: Rohit 6 (stays on strike)
        # Ball 3: Rohit 1 (total 11 runs for Rohit; strike rotates to Virat)
        # Ball 4: Virat bowled by Mitchell Starc
        record_delivery("demo", DeliverySpec(batter_runs=4))
        record_delivery("demo", DeliverySpec(batter_runs=6))
        record_delivery("demo", DeliverySpec(batter_runs=1))
        record_delivery("demo", DeliverySpec(is_wicket=True, dismissal_type=Ball.DismissalType.BOWLED))

    def test_ask_validation_and_unknown_match(self):
        self.assertEqual(
            self.client.post(self.url, {"question": "   "}, format="json").status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post(self.url, {"question": "x" * 301}, format="json").status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post(
                "/api/matches/nonexistent/ask",
                {"question": "What is the score?"},
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_build_match_context_computes_exact_database_stats(self):
        ctx = build_match_context("demo")
        self.assertEqual(ctx["scoreboard"]["totalRuns"], 11)
        self.assertEqual(ctx["scoreboard"]["totalWickets"], 1)
        self.assertEqual(ctx["scoreboard"]["oversDisplay"], "0.4")
        self.assertEqual(ctx["totalFours"], 1)
        self.assertEqual(ctx["totalSixes"], 1)
        self.assertEqual(ctx["totalBoundaries"], 2)
        self.assertEqual(ctx["topScorer"]["player"], "Rohit Sharma")
        self.assertEqual(ctx["topScorer"]["runs"], 11)
        self.assertEqual(ctx["topWicketTaker"]["player"], "Mitchell Starc")
        self.assertEqual(ctx["topWicketTaker"]["wickets"], 1)
        self.assertIn("toss decision", ctx["unavailableData"])

    @override_settings(GEMINI_API_KEY="test-key")
    def test_ask_ignores_client_fake_scores_and_passes_db_context(self):
        captured_prompts = []

        def fake_generate_content(*, model, contents, config):
            captured_prompts.append(contents)
            return SimpleNamespace(text="India are 11/1 after 0.4 overs. Rohit Sharma leads with 11 runs.")

        fake_client = MagicMock()
        fake_client.models.generate_content.side_effect = fake_generate_content

        with patch("apps.ai.services.ask_the_match._create_genai_client", return_value=fake_client):
            res = self.client.post(
                self.url,
                {
                    "question": "Who is the top scorer and what is the score?",
                    "score": "500/0",
                    "context": {"topScorer": "Fake Player"},
                },
                format="json",
            )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            res.json()["answer"],
            "India are 11/1 after 0.4 overs. Rohit Sharma leads with 11 runs.",
        )

        # Ensure fake client data was NEVER sent to Gemini and real DB stats WERE sent.
        sent = captured_prompts[0]
        self.assertNotIn("500/0", sent)
        self.assertNotIn("Fake Player", sent)
        ctx_json = sent.split("MATCH_CONTEXT:\n", 1)[1].split("\n\nUSER_QUESTION:", 1)[0]
        parsed = json.loads(ctx_json)
        self.assertEqual(parsed["scoreboard"]["totalRuns"], 11)
        self.assertEqual(parsed["topScorer"]["player"], "Rohit Sharma")

    @override_settings(GEMINI_API_KEY="test-key")
    def test_ask_unknown_statistic_refusal(self):
        fake_client = _mock_genai("The available match data does not contain that information.")
        with patch("apps.ai.services.ask_the_match._create_genai_client", return_value=fake_client):
            res = self.client.post(
                self.url,
                {"question": "Who won the toss and what is the humidity?"},
                format="json",
            )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            res.json()["answer"],
            "The available match data does not contain that information.",
        )

    @override_settings(GEMINI_API_KEY="")
    def test_ask_outage_returns_controlled_503(self):
        res = self.client.post(
            self.url,
            {"question": "What is the current run rate?"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(res.json()["error"], "ask_unavailable")
        self.assertNotIn("GEMINI_API_KEY", res.json()["detail"])
