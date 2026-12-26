"""
Idempotent command to initialize the featured 'demo' match in PostgreSQL.

Uses get_or_create so re-running never overwrites live scores or sequence state.
"""

from django.core.management.base import BaseCommand

from apps.matches.models import Match

DEMO_MATCH_DEFAULTS = {
    "name": "India vs Australia — Live Demo",
    "status": Match.Status.LIVE,
    "team_a": "India",
    "team_b": "Australia",
    "batting_team": "India",
    "bowling_team": "Australia",
    "current_innings": 1,
    "overs_limit": 20,
    "first_innings_runs": None,
    "target_runs": None,
    "total_runs": 0,
    "total_wickets": 0,
    "legal_balls": 0,
    "extras_total": 0,
    "last_seq": 0,
    "current_striker": "Rohit Sharma",
    "current_non_striker": "Virat Kohli",
    "current_bowler": "Mitchell Starc",
}


class Command(BaseCommand):
    help = "Idempotently seed the featured 'demo' match if it does not already exist."

    def handle(self, *args, **options):
        match, created = Match.objects.get_or_create(
            id="demo",
            defaults=DEMO_MATCH_DEFAULTS,
        )
        if created:
            self.stdout.write(
                self.style.SUCCESS(f"Created demo match: {match.id} ({match.name})")
            )
        else:
            self.stdout.write(
                f"Demo match already exists: {match.id} "
                f"({match.total_runs}/{match.total_wickets}, {match.overs_display} ov, seq={match.last_seq})"
            )
