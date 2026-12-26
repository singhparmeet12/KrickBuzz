import asyncio
import os
from unittest import skipUnless
from unittest.mock import AsyncMock, patch

from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase, override_settings

from . import consumers
from .models import Ball, Match
from .realtime import match_group_name, publish_delivery_event
from .routing import websocket_urlpatterns
from .services import DeliverySpec, build_ball_ws_message, record_delivery, serialize_ball_record

TEST_CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    }
}


def _create_match(match_id="demo", overs_limit=20) -> Match:
    return Match.objects.create(
        id=match_id,
        name="India vs Australia — WS Test",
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


@override_settings(CHANNEL_LAYERS=TEST_CHANNEL_LAYERS)
class WebSocketMatchFeedTests(TransactionTestCase):
    """
    Tests native Django Channels WebSocket endpoint /ws?matchId=<id>&since=<seq>.

    NOTE: Uses InMemoryChannelLayer for isolated unit testing. Live Redis
    verification is gated separately in RedisIntegrationWebSocketTests.
    """

    def setUp(self):
        self.application = URLRouter(websocket_urlpatterns)
        self.match = _create_match("demo")

    def _record_sync(self, runs: int, *, publish: bool = False):
        cb = publish_delivery_event if publish else None
        return record_delivery(self.match.id, DeliverySpec(batter_runs=runs), on_persisted=cb)

    def test_connect_success_and_read_only_safety(self):
        async def run():
            comm = WebsocketCommunicator(self.application, "/ws?matchId=demo&since=0")
            connected, _ = await comm.connect()
            self.assertTrue(connected)

            # Unsupported JSON message must not alter score or crash socket.
            await comm.send_json_to({"type": "score", "totalRuns": 999})
            err = await comm.receive_json_from()
            self.assertEqual(err["type"], "error")

            # Malformed non-JSON text must be handled cleanly.
            await comm.send_to(text_data="{invalid json")
            err2 = await comm.receive_json_from()
            self.assertEqual(err2["type"], "error")

            await comm.disconnect()

        asyncio.run(run())
        self.match.refresh_from_db()
        self.assertEqual(self.match.total_runs, 0)
        self.assertEqual(self.match.last_seq, 0)

    def test_unknown_match_and_invalid_params_rejected(self):
        async def run():
            # Unknown match -> 4404
            c1 = WebsocketCommunicator(self.application, "/ws?matchId=does-not-exist&since=0")
            connected, code = await c1.connect()
            self.assertFalse(connected)
            self.assertEqual(code, 4404)

            # Invalid since (non-integer) -> 4400
            c2 = WebsocketCommunicator(self.application, "/ws?matchId=demo&since=abc")
            connected, code = await c2.connect()
            self.assertFalse(connected)
            self.assertEqual(code, 4400)

            # Negative since -> 4400
            c3 = WebsocketCommunicator(self.application, "/ws?matchId=demo&since=-5")
            connected, code = await c3.connect()
            self.assertFalse(connected)
            self.assertEqual(code, 4400)

            # Missing/invalid matchId -> 4400
            c4 = WebsocketCommunicator(self.application, "/ws?since=0")
            connected, code = await c4.connect()
            self.assertFalse(connected)
            self.assertEqual(code, 4400)

        asyncio.run(run())

    def test_initial_replay_ordering_and_contract_fields(self):
        for runs in (0, 1, 2, 4, 6):
            self._record_sync(runs, publish=False)

        async def run():
            comm = WebsocketCommunicator(self.application, "/ws?matchId=demo&since=2")
            connected, _ = await comm.connect()
            self.assertTrue(connected)

            received = [await comm.receive_json_from() for _ in range(3)]
            self.assertEqual([m["seq"] for m in received], [3, 4, 5])
            self.assertEqual([m["batterRuns"] for m in received], [2, 4, 6])

            # Verify full contract schema
            msg = received[0]
            for key in (
                "type",
                "seq",
                "matchId",
                "innings",
                "over",
                "ballNumber",
                "batterRuns",
                "extraRuns",
                "totalRuns",
                "extraType",
                "isLegal",
                "isWicket",
                "dismissalType",
                "match",
            ):
                self.assertIn(key, msg)
            self.assertEqual(msg["type"], "ball")
            self.assertEqual(msg["matchId"], "demo")

            await comm.disconnect()

        asyncio.run(run())

    def test_bounded_batch_replay_never_skips_events(self):
        for _ in range(7):
            self._record_sync(1, publish=False)

        async def run():
            with patch.object(consumers, "REPLAY_BATCH_SIZE", 2):
                comm = WebsocketCommunicator(self.application, "/ws?matchId=demo&since=0")
                connected, _ = await comm.connect()
                self.assertTrue(connected)

                seqs = [(await comm.receive_json_from())["seq"] for _ in range(7)]
                self.assertEqual(seqs, [1, 2, 3, 4, 5, 6, 7])
                await comm.disconnect()

        asyncio.run(run())

    def test_multiple_clients_receive_live_delivery_and_reconnect_replay(self):
        async def run():
            c1 = WebsocketCommunicator(self.application, "/ws?matchId=demo&since=0")
            c2 = WebsocketCommunicator(self.application, "/ws?matchId=demo&since=0")
            self.assertTrue((await c1.connect())[0])
            self.assertTrue((await c2.connect())[0])

            # Publish ball 1 live to both connected clients
            await database_sync_to_async(self._record_sync)(4, publish=True)
            m1 = await c1.receive_json_from()
            m2 = await c2.receive_json_from()
            self.assertEqual(m1["seq"], 1)
            self.assertEqual(m2["seq"], 1)
            self.assertEqual(m1["totalRuns"], 4)

            # c2 disconnects while balls 2 and 3 commit
            await c2.disconnect()
            await database_sync_to_async(self._record_sync)(1, publish=True)
            await database_sync_to_async(self._record_sync)(6, publish=True)

            # c1 receives 2 and 3 live
            self.assertEqual((await c1.receive_json_from())["seq"], 2)
            self.assertEqual((await c1.receive_json_from())["seq"], 3)

            # c2 reconnects with since=1 and receives missed balls 2 and 3
            c2_re = WebsocketCommunicator(self.application, "/ws?matchId=demo&since=1")
            self.assertTrue((await c2_re.connect())[0])
            self.assertEqual((await c2_re.receive_json_from())["seq"], 2)
            self.assertEqual((await c2_re.receive_json_from())["seq"], 3)

            await c1.disconnect()
            await c2_re.disconnect()

        asyncio.run(run())

    def test_replay_live_race_deduplicates_and_misses_nothing(self):
        """
        Simulates deliveries committing WHILE DB replay is executing:
        - seq 1, 2 are already persisted.
        - During replay fetch, live events seq 2 (duplicate), seq 4 (ahead),
          and seq 3 (in-order) are published to the group buffer.
        Consumer must emit EXACTLY [1, 2, 3, 4] with zero duplicates/gaps.
        """
        self._record_sync(1, publish=False)
        self._record_sync(2, publish=False)

        async def run():
            channel_layer = get_channel_layer()
            group = match_group_name("demo")
            injected = False

            def fetch_sync(match_id, since, limit):
                rows = (
                    Ball.objects.filter(match_id=match_id, seq__gt=since)
                    .order_by("seq")[:limit]
                )
                return [serialize_ball_record(b) for b in rows]

            async def racing_fetch(self_consumer, match_id, since, limit):
                nonlocal injected
                rows = await database_sync_to_async(fetch_sync)(match_id, since, limit)
                if not injected:
                    injected = True
                    # Commit seq 3 and seq 4, then push duplicate seq 2 + out-of-order 4, 3
                    e3 = await database_sync_to_async(self._record_sync)(4, publish=False)
                    e4 = await database_sync_to_async(self._record_sync)(6, publish=False)
                    ball2 = await database_sync_to_async(Ball.objects.get)(match_id="demo", seq=2)
                    dup2 = build_ball_ws_message("demo", serialize_ball_record(ball2))

                    for msg in (dup2, e4.to_ws_message(), e3.to_ws_message()):
                        await channel_layer.group_send(
                            group,
                            {"type": "ball.event", "payload": msg},
                        )
                    # Yield so channel layer delivers buffered events before replay ends
                    await asyncio.sleep(0.01)
                return rows

            with patch.object(consumers.MatchConsumer, "_fetch_ball_batch", racing_fetch):
                comm = WebsocketCommunicator(self.application, "/ws?matchId=demo&since=0")
                connected, _ = await comm.connect()
                self.assertTrue(connected)

                seqs = [(await comm.receive_json_from())["seq"] for _ in range(4)]
                self.assertEqual(seqs, [1, 2, 3, 4])

                # Confirm no duplicate lingering frame
                self.assertTrue(await comm.receive_nothing(timeout=0.1))
                await comm.disconnect()

        asyncio.run(run())

    def test_broadcast_failure_does_not_abort_persistence(self):
        fake_layer = AsyncMock()
        fake_layer.group_send.side_effect = RuntimeError("Redis unavailable")

        with patch("apps.matches.realtime.get_channel_layer", return_value=fake_layer):
            event = record_delivery(
                self.match.id,
                DeliverySpec(batter_runs=4),
                on_persisted=publish_delivery_event,
            )

        self.assertEqual(event.seq, 1)
        self.assertEqual(Ball.objects.filter(match=self.match, seq=1).count(), 1)

    def test_rollback_never_publishes_event(self):
        with patch("apps.matches.realtime.publish_delivery_event") as mock_pub:
            with patch.object(Match, "save", side_effect=RuntimeError("DB fail")):
                with self.assertRaises(RuntimeError):
                    record_delivery(
                        self.match.id,
                        DeliverySpec(batter_runs=6),
                        on_persisted=mock_pub,
                    )
            mock_pub.assert_not_called()

    def test_disconnect_calls_group_discard(self):
        async def run():
            comm = WebsocketCommunicator(self.application, "/ws?matchId=demo&since=0")
            connected, _ = await comm.connect()
            self.assertTrue(connected)

            channel_layer = get_channel_layer()
            group = match_group_name("demo")
            self.assertIn(group, channel_layer.groups)

            await comm.disconnect()
            await asyncio.sleep(0.02)
            # After disconnect, group should no longer retain the consumer channel.
            self.assertEqual(len(channel_layer.groups.get(group, {})), 0)

        asyncio.run(run())


@skipUnless(os.getenv("TEST_REDIS_URL"), "Set TEST_REDIS_URL to run live Redis integration test")
class RedisIntegrationWebSocketTests(TransactionTestCase):
    """Live Redis channel layer integration test (skipped when TEST_REDIS_URL is unset)."""

    def test_live_redis_group_broadcast(self):
        redis_layers = {
            "default": {
                "BACKEND": "channels_redis.core.RedisChannelLayer",
                "CONFIG": {"hosts": [os.environ["TEST_REDIS_URL"]]},
            }
        }
        match = _create_match("demo")
        with override_settings(CHANNEL_LAYERS=redis_layers):
            async def run():
                comm = WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/ws?matchId=demo&since=0")
                self.assertTrue((await comm.connect())[0])
                await database_sync_to_async(record_delivery)(
                    match.id,
                    DeliverySpec(batter_runs=4),
                    on_persisted=publish_delivery_event,
                )
                msg = await comm.receive_json_from(timeout=3)
                self.assertEqual(msg["seq"], 1)
                self.assertEqual(msg["totalRuns"], 4)
                await comm.disconnect()

            asyncio.run(run())
