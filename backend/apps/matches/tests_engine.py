from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import StringIO
import random
from unittest import skipUnless
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User

from .models import Ball, Match
from .services import (
    DeliverySpec,
    MatchRuleError,
    RedisLeaderLock,
    apply_delivery_rules,
    calculate_required_run_rate,
    calculate_run_rate,
    format_overs,
    generate_delivery_spec,
    recompute_innings_totals,
    record_delivery,
    transition_to_second_innings,
)


def _create_match(match_id="demo", overs_limit=2, **overrides) -> Match:
    defaults = {
        "id": match_id,
        "name": "India vs Australia — Test",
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


class CricketRulesAndScoreboardTests(TestCase):
    """Tests pure cricket rules, extras, dismissals, rotation, and Decimal scoreboard math."""

    def setUp(self):
        self.match = _create_match(overs_limit=2)

    def test_legal_scoring_outcomes_and_strike_rotation(self):
        # Dot ball: striker stays, legal balls = 1
        dot = apply_delivery_rules(self.match, DeliverySpec(batter_runs=0))
        self.assertTrue(dot.is_legal)
        self.assertEqual(dot.total_runs, 0)
        self.assertEqual((dot.over_number, dot.ball_number), (1, 1))
        self.assertEqual(dot.next_striker, "Rohit Sharma")

        # Single: strike rotates
        single = apply_delivery_rules(self.match, DeliverySpec(batter_runs=1))
        self.assertEqual(single.next_striker, "Virat Kohli")
        self.assertEqual(single.next_non_striker, "Rohit Sharma")

        # Double: strike stays
        double = apply_delivery_rules(self.match, DeliverySpec(batter_runs=2))
        self.assertEqual(double.total_runs, 2)
        self.assertEqual(double.next_striker, "Rohit Sharma")

        # Four and Six: strike stays
        four = apply_delivery_rules(self.match, DeliverySpec(batter_runs=4))
        six = apply_delivery_rules(self.match, DeliverySpec(batter_runs=6))
        self.assertEqual((four.total_runs, four.next_striker), (4, "Rohit Sharma"))
        self.assertEqual((six.total_runs, six.next_striker), (6, "Rohit Sharma"))

    def test_extras_wide_noball_bye_legbye(self):
        # Wide: illegal, penalty run tracked as extra_runs, legal_balls unchanged
        wide = apply_delivery_rules(
            self.match,
            DeliverySpec(extra_runs=1, extra_type=Ball.ExtraType.WIDE),
        )
        self.assertFalse(wide.is_legal)
        self.assertEqual((wide.batter_runs, wide.extra_runs, wide.total_runs), (0, 1, 1))
        self.assertEqual(wide.new_legal_balls, 0)
        self.assertEqual(wide.next_striker, "Rohit Sharma")

        # Wide + 1 completed run -> strike rotates
        wide_two = apply_delivery_rules(
            self.match,
            DeliverySpec(extra_runs=2, extra_type=Ball.ExtraType.WIDE),
        )
        self.assertEqual(wide_two.total_runs, 2)
        self.assertEqual(wide_two.next_striker, "Virat Kohli")

        # No-ball with batter hitting 4: illegal, total=5 (4 batter + 1 extra)
        nb = apply_delivery_rules(
            self.match,
            DeliverySpec(batter_runs=4, extra_runs=1, extra_type=Ball.ExtraType.NO_BALL),
        )
        self.assertFalse(nb.is_legal)
        self.assertEqual((nb.batter_runs, nb.extra_runs, nb.total_runs), (4, 1, 5))
        self.assertEqual(nb.new_legal_balls, 0)

        # Bye (1 run): legal, batter_runs=0, strike rotates
        bye = apply_delivery_rules(
            self.match,
            DeliverySpec(extra_runs=1, extra_type=Ball.ExtraType.BYE),
        )
        self.assertTrue(bye.is_legal)
        self.assertEqual((bye.batter_runs, bye.extra_runs, bye.new_legal_balls), (0, 1, 1))
        self.assertEqual(bye.next_striker, "Virat Kohli")

        # Leg bye (2 runs): legal, strike stays
        lb = apply_delivery_rules(
            self.match,
            DeliverySpec(extra_runs=2, extra_type=Ball.ExtraType.LEG_BYE),
        )
        self.assertTrue(lb.is_legal)
        self.assertEqual((lb.batter_runs, lb.extra_runs, lb.new_legal_balls), (0, 2, 1))
        self.assertEqual(lb.next_striker, "Rohit Sharma")

    def test_wickets_and_illegal_delivery_dismissals(self):
        for dismissal in (
            Ball.DismissalType.BOWLED,
            Ball.DismissalType.CAUGHT,
            Ball.DismissalType.LBW,
            Ball.DismissalType.RUN_OUT,
            Ball.DismissalType.STUMPED,
        ):
            outcome = apply_delivery_rules(
                self.match,
                DeliverySpec(is_wicket=True, dismissal_type=dismissal),
            )
            self.assertTrue(outcome.is_wicket)
            self.assertEqual(outcome.dismissal_type, dismissal)
            self.assertEqual(outcome.new_total_wickets, 1)
            self.assertEqual(outcome.next_striker, "Suryakumar Yadav")

        # Run-out on NO_BALL is allowed; BOWLED on NO_BALL is rejected.
        nb_runout = apply_delivery_rules(
            self.match,
            DeliverySpec(
                extra_runs=1,
                extra_type=Ball.ExtraType.NO_BALL,
                is_wicket=True,
                dismissal_type=Ball.DismissalType.RUN_OUT,
            ),
        )
        self.assertFalse(nb_runout.is_legal)
        self.assertTrue(nb_runout.is_wicket)

        with self.assertRaises(MatchRuleError):
            apply_delivery_rules(
                self.match,
                DeliverySpec(
                    extra_runs=1,
                    extra_type=Ball.ExtraType.NO_BALL,
                    is_wicket=True,
                    dismissal_type=Ball.DismissalType.BOWLED,
                ),
            )

    def test_over_completion_strike_swap_and_bowler_change(self):
        # Play 5 dot balls, then a 1-run last ball: odd run swap + end-of-over swap = striker keeps strike!
        for _ in range(5):
            record_delivery(self.match.id, DeliverySpec(batter_runs=0))
        record_delivery(self.match.id, DeliverySpec(batter_runs=1))

        self.match.refresh_from_db()
        self.assertEqual(self.match.legal_balls, 6)
        self.assertEqual(self.match.overs_display, "1.0")
        self.assertEqual(self.match.current_striker, "Rohit Sharma")
        self.assertEqual(self.match.current_bowler, "Josh Hazlewood")

    def test_format_overs_and_decimal_rates(self):
        self.assertEqual(format_overs(0), "0.0")
        self.assertEqual(format_overs(6), "1.0")
        self.assertEqual(format_overs(7), "1.1")
        self.assertEqual(format_overs(45), "7.3")
        self.assertEqual(calculate_run_rate(64, 45), Decimal("8.53"))
        self.assertEqual(calculate_run_rate(10, 0), Decimal("0.00"))
        self.assertEqual(calculate_required_run_rate(36, 24), Decimal("9.00"))
        self.assertIsNone(calculate_required_run_rate(10, 0))

    def test_generator_is_seeded_and_produces_varied_outcomes(self):
        rng = random.Random(42)
        specs = [generate_delivery_spec(rng=rng) for _ in range(500)]
        self.assertTrue(any(s.batter_runs == 4 for s in specs))
        self.assertTrue(any(s.batter_runs == 6 for s in specs))
        self.assertTrue(any(s.extra_type == Ball.ExtraType.WIDE for s in specs))
        self.assertTrue(any(s.extra_type == Ball.ExtraType.NO_BALL for s in specs))
        self.assertTrue(any(s.extra_type == Ball.ExtraType.BYE for s in specs))
        self.assertTrue(any(s.extra_type == Ball.ExtraType.LEG_BYE for s in specs))
        self.assertTrue(any(s.is_wicket for s in specs))


class MatchStateAndAtomicSequenceTests(TransactionTestCase):
    """Tests atomic seq allocation, rollback safety, innings transitions, and totals audit."""

    def test_sequence_starts_at_one_and_totals_match_ball_history(self):
        match = _create_match(overs_limit=2)
        specs = [
            DeliverySpec(batter_runs=4),
            DeliverySpec(extra_runs=1, extra_type=Ball.ExtraType.WIDE),
            DeliverySpec(batter_runs=1),
            DeliverySpec(is_wicket=True, dismissal_type=Ball.DismissalType.CAUGHT),
            DeliverySpec(extra_runs=2, extra_type=Ball.ExtraType.LEG_BYE),
            DeliverySpec(batter_runs=6),
        ]
        events = [record_delivery(match.id, spec) for spec in specs]
        self.assertEqual([e.seq for e in events], [1, 2, 3, 4, 5, 6])

        match.refresh_from_db()
        audit = recompute_innings_totals(match, innings=1)
        self.assertEqual(match.total_runs, audit["totalRuns"])
        self.assertEqual(match.extras_total, audit["extrasTotal"])
        self.assertEqual(match.total_wickets, audit["totalWickets"])
        self.assertEqual(match.legal_balls, audit["legalBalls"])
        self.assertEqual(match.total_runs, 14)
        self.assertEqual(match.legal_balls, 5)  # Wide didn't count
        self.assertEqual(match.overs_display, "0.5")

    def test_failed_transaction_rolls_back_ball_and_skips_callback(self):
        match = _create_match(overs_limit=2)
        emitted = []

        with patch.object(Match, "save", side_effect=RuntimeError("simulated DB failure")):
            with self.assertRaises(RuntimeError):
                record_delivery(match.id, DeliverySpec(batter_runs=4), on_persisted=emitted.append)

        self.assertEqual(Ball.objects.filter(match=match).count(), 0)
        self.assertEqual(emitted, [])
        match.refresh_from_db()
        self.assertEqual(match.last_seq, 0)
        self.assertEqual(match.total_runs, 0)

    def test_full_innings_transition_and_target_chase_completion(self):
        match = _create_match(overs_limit=1)  # 6 legal balls per innings
        for _ in range(6):
            record_delivery(match.id, DeliverySpec(batter_runs=2))

        match.refresh_from_db()
        self.assertEqual(match.status, Match.Status.INNINGS_BREAK)
        self.assertEqual(match.first_innings_runs, 12)
        self.assertEqual(match.target_runs, 13)

        # Deliveries forbidden during INNINGS_BREAK
        with self.assertRaises(MatchRuleError):
            record_delivery(match.id, DeliverySpec(batter_runs=1))

        # Start 2nd innings -> Australia chasing 13
        transition_to_second_innings(match.id)
        match.refresh_from_db()
        self.assertEqual(match.status, Match.Status.LIVE)
        self.assertEqual(match.current_innings, 2)
        self.assertEqual(match.batting_team, "Australia")
        self.assertEqual(match.bowling_team, "India")
        self.assertEqual(match.total_runs, 0)
        self.assertEqual(match.last_seq, 6)  # Sequence stays monotonic across innings

        # Two sixes + 1 single = 13 -> target reached, match completed
        record_delivery(match.id, DeliverySpec(batter_runs=6))
        record_delivery(match.id, DeliverySpec(batter_runs=6))
        final_event = record_delivery(match.id, DeliverySpec(batter_runs=1))

        self.assertEqual(final_event.match_status, Match.Status.COMPLETED)
        match.refresh_from_db()
        self.assertEqual(match.status, Match.Status.COMPLETED)
        self.assertEqual(match.result_summary, "Australia won by 10 wickets")

        # Deliveries strictly forbidden after completion
        with self.assertRaises(MatchRuleError):
            record_delivery(match.id, DeliverySpec(batter_runs=1))

    @skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row-level locking")
    def test_postgresql_concurrent_sequence_allocation_has_no_collisions(self):
        match = _create_match(overs_limit=20)

        def worker(_):
            return record_delivery(match.id, DeliverySpec(batter_runs=1)).seq

        with ThreadPoolExecutor(max_workers=8) as pool:
            seqs = list(pool.map(worker, range(24)))

        self.assertEqual(sorted(seqs), list(range(1, 25)))


class SimulatorAndLeaderLockTests(TestCase):
    """Tests run_demo_simulator worker behavior and Redis leader lock safety."""

    @override_settings(DEBUG=True, REDIS_URL="")
    def test_simulator_generates_resumes_and_stops_on_completion(self):
        _create_match(match_id="demo", overs_limit=1)

        # First run: generate 3 deliveries
        call_command("run_demo_simulator", "--match-id", "demo", "--interval", "0", "--max-balls", "3")
        demo = Match.objects.get(pk="demo")
        self.assertEqual(demo.last_seq, 3)

        # Second run (simulating worker restart): resumes from seq=3 without resetting!
        call_command("run_demo_simulator", "--match-id", "demo", "--interval", "0", "--max-balls", "2")
        demo.refresh_from_db()
        self.assertEqual(demo.last_seq, 5)

        # Completed match stops simulator immediately without generating deliveries
        demo.status = Match.Status.COMPLETED
        demo.result_summary = "India won by 10 runs"
        demo.save()
        call_command("run_demo_simulator", "--match-id", "demo", "--interval", "0", "--max-balls", "3")
        demo.refresh_from_db()
        self.assertEqual(demo.last_seq, 5)

    def test_redis_leader_lock_prevents_duplicate_leadership(self):
        fake_redis = MagicMock()
        fake_redis.set.side_effect = [True, False]
        fake_redis.eval.return_value = 1

        lock1 = RedisLeaderLock(fake_redis, "krikbuzz:simulator:leader:demo", ttl_seconds=15)
        lock2 = RedisLeaderLock(fake_redis, "krikbuzz:simulator:leader:demo", ttl_seconds=15)

        self.assertTrue(lock1.acquire())
        self.assertFalse(lock2.acquire())
        self.assertTrue(lock1.renew())
        self.assertTrue(lock1.release())
        self.assertFalse(lock1.renew())

    @override_settings(DEBUG=False, REDIS_URL="")
    def test_simulator_refuses_to_run_without_redis_in_production(self):
        _create_match(match_id="demo", overs_limit=1)
        with self.assertRaises(CommandError):
            call_command("run_demo_simulator", "--match-id", "demo", "--interval", "0", "--max-balls", "1")


class BallsAndAdminSimulateAPITests(TestCase):
    """Tests GET /api/matches/:id/balls and admin-only POST /api/matches/:id/simulate."""

    def setUp(self):
        self.client = APIClient()
        self.match = _create_match(match_id="demo", overs_limit=2)
        self.fan = User.objects.create_user(
            email="fan@sim.test",
            password="StrongPassword123!",
            name="Fan User",
        )
        self.admin = User.objects.create_superuser(
            email="admin@sim.test",
            password="StrongAdminPassword123!",
            name="Admin User",
        )

    def test_balls_api_filters_by_since_and_orders_ascending(self):
        for runs in (1, 4, 0, 6):
            record_delivery(self.match.id, DeliverySpec(batter_runs=runs))

        res = self.client.get("/api/matches/demo/balls?since=2")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        balls = res.json()["balls"]
        self.assertEqual([b["seq"] for b in balls], [3, 4])
        self.assertEqual([b["batterRuns"] for b in balls], [0, 6])

        empty = self.client.get("/api/matches/demo/balls?since=4")
        self.assertEqual(empty.status_code, status.HTTP_200_OK)
        self.assertEqual(empty.json(), {"balls": []})

    def test_balls_api_validation_and_404(self):
        self.assertEqual(
            self.client.get("/api/matches/unknown-id/balls").status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.get("/api/matches/demo/balls?since=abc").status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.get("/api/matches/demo/balls?since=-1").status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_admin_simulate_rbac_and_ignores_client_scoring_fields(self):
        url = "/api/matches/demo/simulate"

        # Anonymous -> 401
        self.assertEqual(self.client.post(url).status_code, status.HTTP_401_UNAUTHORIZED)

        # FAN (even with forged role claim & body) -> 403
        fan_token = AccessToken.for_user(self.fan)
        fan_token["role"] = "ADMIN"
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {str(fan_token)}")
        self.assertEqual(
            self.client.post(url, {"role": "ADMIN"}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # ADMIN -> 201 and ignores injected seq/totalRuns
        admin_token = str(AccessToken.for_user(self.admin))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_token}")
        res = self.client.post(
            url,
            {"seq": 999, "batterRuns": 99, "totalRuns": 500},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.json()
        self.assertEqual(data["ball"]["seq"], 1)
        self.assertLessEqual(data["ball"]["batterRuns"], 6)
        self.assertEqual(data["match"]["lastSeq"], 1)

        # Completed match -> 409 Conflict
        self.match.status = Match.Status.COMPLETED
        self.match.save()
        self.assertEqual(self.client.post(url).status_code, status.HTTP_409_CONFLICT)
