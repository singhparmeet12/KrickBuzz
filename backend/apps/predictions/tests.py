import asyncio
from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless
from unittest.mock import AsyncMock, patch

from channels.db import database_sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.matches.models import Ball, Match
from apps.matches.realtime import publish_delivery_event
from apps.matches.routing import websocket_urlpatterns
from apps.matches.services import DeliverySpec, record_delivery

from .models import Prediction
from .services import (
    DuplicatePredictionError,
    get_leaderboard,
    score_completed_over,
    score_prediction,
    submit_prediction,
)

TEST_CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    }
}


def _create_match(match_id="demo", overs_limit=5, **overrides) -> Match:
    defaults = {
        "id": match_id,
        "name": "India vs Australia — Predictions Test",
        "status": Match.Status.LIVE,
        "team_a": "India",
        "team_b": "Australia",
        "batting_team": "India",
        "bowling_team": "Australia",
        "current_innings": 1,
        "overs_limit": overs_limit,
        "current_striker": "Rohit Sharma",
        "current_non_striker": "Virat Kohli",
        "current_bowler": "Mitchell Starc",
    }
    defaults.update(overrides)
    return Match.objects.create(**defaults)


def _auth_client(user: User) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {str(AccessToken.for_user(user))}")
    return client


class PredictionScoringRulesTests(TestCase):
    """Tests exact prompt examples for bucket scoring."""

    def test_scoring_matrix_examples(self):
        cases = [
            (4, "0-5", 10, "0-5"),
            (5, "6-10", 3, "0-5"),
            (8, "6-10", 10, "6-10"),
            (11, "6-10", 3, "11+"),
            (15, "0-5", 0, "11+"),
            (12, "11+", 10, "11+"),
        ]
        for actual_runs, predicted_bucket, expected_points, expected_actual_bucket in cases:
            points, actual_bucket = score_prediction(predicted_bucket, actual_runs)
            self.assertEqual(
                (points, actual_bucket),
                (expected_points, expected_actual_bucket),
                msg=f"actual={actual_runs}, pred={predicted_bucket}",
            )


class PredictionsAPITests(TestCase):
    """Tests POST /api/matches/:id/predictions and GET /api/matches/:id/leaderboard."""

    def setUp(self):
        self.match = _create_match(overs_limit=5)
        self.fan1 = User.objects.create_user(
            email="fan1@pred.test",
            password="StrongPassword123!",
            name="Aarav",
        )
        self.fan2 = User.objects.create_user(
            email="fan2@pred.test",
            password="StrongPassword123!",
            name="Zoya",
        )
        self.fan3 = User.objects.create_user(
            email="fan3@pred.test",
            password="StrongPassword123!",
            name="Kabir",
        )
        self.url = "/api/matches/demo/predictions"
        self.leaderboard_url = "/api/matches/demo/leaderboard"

    def test_successful_prediction_ignores_client_scoring_fields(self):
        client = _auth_client(self.fan1)
        res = client.post(
            self.url,
            {
                "innings": 1,
                "over": 2,
                "bucket": "6-10",
                "points": 100,
                "status": "SCORED",
                "isCorrect": True,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.json()
        self.assertEqual(data["matchId"], "demo")
        self.assertEqual(data["innings"], 1)
        self.assertEqual(data["over"], 2)
        self.assertEqual(data["bucket"], "6-10")
        self.assertEqual(data["status"], "PENDING")
        self.assertIsNone(data["points"])

    def test_anonymous_user_rejected(self):
        res = APIClient().post(
            self.url,
            {"innings": 1, "over": 2, "bucket": "6-10"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_invalid_bucket_and_invalid_over_rejected(self):
        client = _auth_client(self.fan1)
        self.assertEqual(
            client.post(
                self.url,
                {"innings": 1, "over": 2, "bucket": "20+"},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            client.post(
                self.url,
                {"innings": 1, "over": 99, "bucket": "0-5"},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_unknown_match_and_completed_match_rejected(self):
        client = _auth_client(self.fan1)
        self.assertEqual(
            client.post(
                "/api/matches/missing/predictions",
                {"innings": 1, "over": 1, "bucket": "0-5"},
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        self.match.status = Match.Status.COMPLETED
        self.match.save()
        self.assertEqual(
            client.post(
                self.url,
                {"innings": 1, "over": 2, "bucket": "0-5"},
                format="json",
            ).status_code,
            status.HTTP_409_CONFLICT,
        )

    def test_duplicate_prediction_rejected(self):
        client = _auth_client(self.fan1)
        payload = {"innings": 1, "over": 3, "bucket": "0-5"}
        self.assertEqual(
            client.post(self.url, payload, format="json").status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(
            client.post(self.url, {**payload, "bucket": "11+"}, format="json").status_code,
            status.HTTP_409_CONFLICT,
        )

    def test_over_locks_when_first_delivery_persisted_even_if_wide(self):
        client = _auth_client(self.fan1)
        # First ball of over 1 is a WIDE (illegal) — over 1 has started and must lock.
        record_delivery(
            self.match.id,
            DeliverySpec(extra_runs=1, extra_type=Ball.ExtraType.WIDE),
        )
        res = client.post(
            self.url,
            {"innings": 1, "over": 1, "bucket": "0-5"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)

        # Over 2 has NOT started yet — prediction succeeds.
        res2 = client.post(
            self.url,
            {"innings": 1, "over": 2, "bucket": "6-10"},
            format="json",
        )
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)

    def test_looped_demo_match_does_not_lock_future_overs(self):
        """Old Ball rows from a previous demo loop must NOT lock future overs in the current loop."""
        # Simulate historical loop #1 balls for innings 2, over 5 (seq 10..15)
        for idx in range(6):
            Ball.objects.create(
                match=self.match,
                innings=2,
                seq=10 + idx,
                over_number=5,
                ball_number=idx + 1,
                batter_runs=4,
                total_runs=4,
                striker="Rohit Sharma",
                non_striker="Virat Kohli",
                bowler="Mitchell Starc",
            )
        # Current match state is loop #2, innings 2, 1.1 overs (7 legal balls -> over 2 in progress)
        self.match.current_innings = 2
        self.match.legal_balls = 7
        self.match.last_seq = 100
        self.match.save()
        Ball.objects.create(
            match=self.match,
            innings=2,
            seq=100,
            over_number=2,
            ball_number=1,
            batter_runs=1,
            total_runs=1,
            striker="Pat Cummins",
            non_striker="Glenn Maxwell",
            bowler="Arshdeep Singh",
        )

        client = _auth_client(self.fan1)
        # Over 2 has started in current loop -> 409 locked
        locked_res = client.post(self.url, {"innings": 2, "over": 2, "bucket": "6-10"}, format="json")
        self.assertEqual(locked_res.status_code, status.HTTP_409_CONFLICT)

        # Over 5 has NOT started in current loop despite old loop #1 rows -> 201 unlocked!
        future_res = client.post(self.url, {"innings": 2, "over": 5, "bucket": "6-10"}, format="json")
        self.assertEqual(future_res.status_code, status.HTTP_201_CREATED)

        # Scoring a fresh loop #2 over 5 (total 6 runs) must NOT include old loop #1's 24 runs!
        for idx in range(6):
            Ball.objects.create(
                match=self.match,
                innings=2,
                seq=120 + idx,
                over_number=5,
                ball_number=idx + 1,
                batter_runs=1,
                total_runs=1,
                striker="Pat Cummins",
                non_striker="Glenn Maxwell",
                bowler="Arshdeep Singh",
            )
        scored = score_completed_over("demo", 2, 5)
        self.assertIsNotNone(scored)
        self.assertEqual(scored["actualRuns"], 6)
        self.assertEqual(scored["actualBucket"], "6-10")

    def test_incomplete_over_with_six_deliveries_including_wide_not_scored(self):
        submit_prediction(
            user=self.fan1,
            match_id="demo",
            innings=1,
            over_number=1,
            bucket="6-10",
        )
        # 5 legal singles + 1 wide = 6 deliveries, only 5 legal balls -> NOT complete!
        for _ in range(5):
            record_delivery(self.match.id, DeliverySpec(batter_runs=1))
        record_delivery(
            self.match.id,
            DeliverySpec(extra_runs=1, extra_type=Ball.ExtraType.WIDE),
        )
        self.assertIsNone(score_completed_over("demo", 1, 1))
        pred = Prediction.objects.get(user=self.fan1)
        self.assertEqual(pred.status, Prediction.Status.PENDING)
        self.assertIsNone(pred.points)

        # 6th legal ball (4 runs) completes the over; total = 5 + 1(wide) + 4 = 10 -> "6-10"
        record_delivery(self.match.id, DeliverySpec(batter_runs=4))
        scored = score_completed_over("demo", 1, 1)
        self.assertIsNotNone(scored)
        self.assertEqual(scored["actualRuns"], 10)
        self.assertEqual(scored["actualBucket"], "6-10")

        pred.refresh_from_db()
        self.assertEqual(pred.status, Prediction.Status.SCORED)
        self.assertEqual(pred.points, 10)
        self.assertEqual(pred.actual_runs, 10)
        self.assertEqual(pred.actual_bucket, "6-10")
        self.assertIsNotNone(pred.scored_at)

    def test_extras_included_and_scoring_is_idempotent(self):
        submit_prediction(user=self.fan1, match_id="demo", innings=1, over_number=1, bucket="11+")
        submit_prediction(user=self.fan2, match_id="demo", innings=1, over_number=1, bucket="6-10")
        submit_prediction(user=self.fan3, match_id="demo", innings=1, over_number=1, bucket="0-5")

        # 1 wide (1) + 1 no-ball w/4 (5) + 5 dots (0) + 1 leg-bye (2) + 1 four (4) = 12 runs ("11+")
        deliveries = [
            DeliverySpec(extra_runs=1, extra_type=Ball.ExtraType.WIDE),
            DeliverySpec(batter_runs=4, extra_runs=1, extra_type=Ball.ExtraType.NO_BALL),
            DeliverySpec(batter_runs=0),
            DeliverySpec(batter_runs=0),
            DeliverySpec(batter_runs=0),
            DeliverySpec(batter_runs=0),
            DeliverySpec(extra_runs=2, extra_type=Ball.ExtraType.LEG_BYE),
            DeliverySpec(batter_runs=4),
        ]
        for spec in deliveries:
            record_delivery(self.match.id, spec)

        first = score_completed_over("demo", 1, 1)
        second = score_completed_over("demo", 1, 1)
        self.assertEqual(first["scoredCount"], 3)
        self.assertEqual(first["actualRuns"], 12)
        self.assertIsNone(second)

        self.assertEqual(Prediction.objects.get(user=self.fan1).points, 10)
        self.assertEqual(Prediction.objects.get(user=self.fan2).points, 3)
        self.assertEqual(Prediction.objects.get(user=self.fan3).points, 0)

        # Leaderboard totals must not double after repeated scoring call.
        rankings = get_leaderboard("demo")
        self.assertEqual([r["totalPoints"] for r in rankings], [10, 3, 0])

    def test_leaderboard_ordering_tiebreak_and_privacy(self):
        # Over 1: 4 runs ("0-5")
        submit_prediction(user=self.fan1, match_id="demo", innings=1, over_number=1, bucket="0-5")   # 10
        submit_prediction(user=self.fan2, match_id="demo", innings=1, over_number=1, bucket="6-10")  # 3
        submit_prediction(user=self.fan3, match_id="demo", innings=1, over_number=1, bucket="0-5")   # 10
        for _ in range(5):
            record_delivery(self.match.id, DeliverySpec(batter_runs=0))
        record_delivery(self.match.id, DeliverySpec(batter_runs=4))
        score_completed_over("demo", 1, 1)

        # Over 2: 8 runs ("6-10") — fan1 & fan3 tie at 13 pts (both 1 correct); fan2 at 13 pts (1 correct).
        # Deterministic tie-break: display name ascending -> Aarav, Kabir, Zoya!
        submit_prediction(user=self.fan1, match_id="demo", innings=1, over_number=2, bucket="0-5")   # +3 = 13
        submit_prediction(user=self.fan2, match_id="demo", innings=1, over_number=2, bucket="6-10")  # +10 = 13
        submit_prediction(user=self.fan3, match_id="demo", innings=1, over_number=2, bucket="11+")   # +3 = 13
        for _ in range(4):
            record_delivery(self.match.id, DeliverySpec(batter_runs=2))
        record_delivery(self.match.id, DeliverySpec(batter_runs=0))
        record_delivery(self.match.id, DeliverySpec(batter_runs=0))
        score_completed_over("demo", 1, 2)

        # Unscored prediction for over 3 must NOT affect leaderboard.
        submit_prediction(user=self.fan2, match_id="demo", innings=1, over_number=3, bucket="0-5")

        res = APIClient().get(self.leaderboard_url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        rankings = res.json()["rankings"]
        self.assertEqual([r["name"] for r in rankings], ["Aarav", "Kabir", "Zoya"])
        self.assertEqual([r["rank"] for r in rankings], [1, 2, 3])
        self.assertEqual([r["totalPoints"] for r in rankings], [13, 13, 13])
        self.assertEqual([r["correctPredictions"] for r in rankings], [1, 1, 1])
        self.assertEqual([r["totalPredictions"] for r in rankings], [2, 2, 2])

        # Verify NO private fields are leaked
        for row in rankings:
            for forbidden in ("email", "password", "passwordHash", "token", "role", "is_staff"):
                self.assertNotIn(forbidden, row)


@override_settings(CHANNEL_LAYERS=TEST_CHANNEL_LAYERS)
class PredictionWebSocketAndConcurrencyTests(TransactionTestCase):
    """Tests WS leaderboard broadcasts on over completion and Redis failure resilience."""

    def setUp(self):
        self.match = _create_match(overs_limit=2)
        self.fan = User.objects.create_user(
            email="wsfan@pred.test",
            password="StrongPassword123!",
            name="WS Fan",
        )

    def test_completed_over_broadcasts_leaderboard_ws_event(self):
        submit_prediction(user=self.fan, match_id="demo", innings=1, over_number=1, bucket="6-10")

        async def run():
            comm = WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/ws?matchId=demo&since=0")
            self.assertTrue((await comm.connect())[0])

            # Deliver 5 singles first -> locked, NOT scored, no leaderboard event yet
            for _ in range(5):
                await database_sync_to_async(record_delivery)(
                    "demo", DeliverySpec(batter_runs=1), on_persisted=publish_delivery_event
                )
            for _ in range(5):
                msg = await comm.receive_json_from()
                self.assertEqual(msg["type"], "ball")

            # Verify prediction is LOCKED (not SCORED)
            pred = await database_sync_to_async(Prediction.objects.get)(user=self.fan)
            self.assertEqual(pred.status, Prediction.Status.LOCKED)

            # 6th legal ball (4 runs) -> total=9 ("6-10") -> scores 10 pts & broadcasts leaderboard!
            await database_sync_to_async(record_delivery)(
                "demo", DeliverySpec(batter_runs=4), on_persisted=publish_delivery_event
            )
            received = [await comm.receive_json_from(), await comm.receive_json_from()]
            types = [m["type"] for m in received]
            self.assertIn("ball", types)
            self.assertIn("leaderboard", types)

            lb = next(m for m in received if m["type"] == "leaderboard")
            self.assertEqual(lb["matchId"], "demo")
            self.assertEqual(lb["over"], 1)
            self.assertEqual(lb["actualRuns"], 9)
            self.assertEqual(lb["rankings"][0]["name"], "WS Fan")
            self.assertEqual(lb["rankings"][0]["totalPoints"], 10)
            self.assertNotIn("email", lb["rankings"][0])

            await comm.disconnect()

        asyncio.run(run())

    def test_redis_failure_does_not_rollback_scoring(self):
        submit_prediction(user=self.fan, match_id="demo", innings=1, over_number=1, bucket="0-5")
        fake_layer = AsyncMock()
        fake_layer.group_send.side_effect = RuntimeError("Redis down")

        with patch("apps.matches.realtime.get_channel_layer", return_value=fake_layer):
            for _ in range(6):
                record_delivery("demo", DeliverySpec(batter_runs=0), on_persisted=publish_delivery_event)

        pred = Prediction.objects.get(user=self.fan)
        self.assertEqual(pred.status, Prediction.Status.SCORED)
        self.assertEqual(pred.points, 10)

    @skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row-level locking")
    def test_postgresql_concurrent_prediction_and_scoring(self):
        # Duplicate concurrent submissions: exactly 1 succeeds, others raise DuplicatePredictionError.
        def try_submit(_):
            try:
                submit_prediction(user=self.fan, match_id="demo", innings=1, over_number=1, bucket="0-5")
                return "ok"
            except DuplicatePredictionError:
                return "dup"

        with ThreadPoolExecutor(max_workers=6) as pool:
            outcomes = list(pool.map(try_submit, range(6)))
        self.assertEqual(outcomes.count("ok"), 1)
        self.assertEqual(outcomes.count("dup"), 5)

        for _ in range(6):
            record_delivery("demo", DeliverySpec(batter_runs=0))

        # Concurrent scoring calls: exactly 1 scores the prediction, rest return None.
        with ThreadPoolExecutor(max_workers=6) as pool:
            scored = list(pool.map(lambda _: score_completed_over("demo", 1, 1), range(6)))
        non_null = [s for s in scored if s is not None]
        self.assertEqual(len(non_null), 1)
        self.assertEqual(non_null[0]["scoredCount"], 1)
