from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from .models import Match


class MatchesAPITests(TestCase):
    """Tests GET /api/matches and idempotent seed_demo_match command."""

    def setUp(self):
        self.client = APIClient()
        self.url = "/api/matches"

    def test_empty_database_returns_empty_list(self):
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.json(), [])

    def test_seed_demo_match_creates_demo_and_is_idempotent(self):
        call_command("seed_demo_match", stdout=StringIO())
        demo = Match.objects.get(id="demo")
        self.assertEqual(demo.batting_team, "India")
        self.assertEqual(demo.bowling_team, "Australia")

        # Simulate live progress and re-run seeder; progress must be preserved.
        demo.total_runs = 45
        demo.total_wickets = 1
        demo.legal_balls = 30
        demo.last_seq = 31
        demo.save()

        call_command("seed_demo_match", stdout=StringIO())
        demo.refresh_from_db()
        self.assertEqual(demo.total_runs, 45)
        self.assertEqual(demo.total_wickets, 1)
        self.assertEqual(demo.legal_balls, 30)
        self.assertEqual(demo.last_seq, 31)

    def test_matches_api_returns_real_database_values_with_demo_first(self):
        Match.objects.create(
            id="other-match",
            name="England vs South Africa",
            status=Match.Status.UPCOMING,
            team_a="England",
            team_b="South Africa",
            batting_team="England",
            bowling_team="South Africa",
            current_innings=1,
            overs_limit=20,
            total_runs=0,
            total_wickets=0,
            legal_balls=0,
        )
        call_command("seed_demo_match", stdout=StringIO())
        demo = Match.objects.get(id="demo")
        demo.total_runs = 64
        demo.total_wickets = 2
        demo.legal_balls = 45  # 7.3 overs -> run rate = 64 * 6 / 45 = 8.53
        demo.save()

        res = self.client.get(self.url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertEqual(len(data), 2)

        first = data[0]
        self.assertEqual(first["id"], "demo")
        self.assertEqual(first["name"], "India vs Australia — Live Demo")
        self.assertEqual(first["status"], "LIVE")
        self.assertEqual(first["battingTeam"], "India")
        self.assertEqual(first["bowlingTeam"], "Australia")
        self.assertEqual(first["currentInnings"], 1)
        self.assertEqual(first["totalRuns"], 64)
        self.assertEqual(first["totalWickets"], 2)
        self.assertEqual(first["oversDisplay"], "7.3")
        self.assertEqual(first["runRate"], 8.53)
        self.assertEqual(data[1]["id"], "other-match")
