from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.accounts.models import User
from apps.chat.models import ChatMessage
from apps.matches.models import AICommentary, Ball, Match
from apps.predictions.models import Prediction


class Phase1FoundationTests(TestCase):
    """Verifies Phase 1 schema, database constraints, password hashing, and health route."""

    def setUp(self):
        self.user = User.objects.create_user(
            email="Fan@Example.com",
            password="strongpassword123",
            name="Virat Fan",
        )
        self.match = Match.objects.create(
            id="demo",
            name="India vs Australia — Live Demo",
            status=Match.Status.LIVE,
            team_a="India",
            team_b="Australia",
            batting_team="India",
            bowling_team="Australia",
            current_innings=1,
            overs_limit=20,
        )

    def test_health_endpoint(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_user_defaults_to_fan_and_uses_bcrypt(self):
        self.assertEqual(self.user.email, "fan@example.com")
        self.assertEqual(self.user.role, User.Role.FAN)
        self.assertFalse(self.user.is_staff)
        self.assertTrue(self.user.password.startswith("bcrypt_sha256$"))
        self.assertTrue(self.user.check_password("strongpassword123"))

    def test_duplicate_user_email_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    email="fan@example.com",
                    password="anotherpassword",
                    name="Duplicate",
                )

    def test_ball_seq_unique_per_match(self):
        Ball.objects.create(
            match=self.match,
            innings=1,
            seq=1,
            over_number=1,
            ball_number=1,
            batter_runs=4,
            extra_runs=0,
            total_runs=4,
            is_legal=True,
            striker="Batter A",
            non_striker="Batter B",
            bowler="Bowler X",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Ball.objects.create(
                    match=self.match,
                    innings=1,
                    seq=1,
                    over_number=1,
                    ball_number=2,
                    batter_runs=0,
                    extra_runs=0,
                    total_runs=0,
                    is_legal=True,
                    striker="Batter A",
                    non_striker="Batter B",
                    bowler="Bowler X",
                )

    def test_ball_runs_sum_check_constraint(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Ball.objects.create(
                    match=self.match,
                    innings=1,
                    seq=2,
                    over_number=1,
                    ball_number=2,
                    batter_runs=4,
                    extra_runs=1,
                    total_runs=4,  # Invalid: 4 != 4 + 1
                    is_legal=False,
                    extra_type=Ball.ExtraType.NO_BALL,
                    striker="Batter A",
                    non_striker="Batter B",
                    bowler="Bowler X",
                )

    def test_one_commentary_per_ball(self):
        ball = Ball.objects.create(
            match=self.match,
            innings=1,
            seq=1,
            over_number=1,
            ball_number=1,
            batter_runs=1,
            extra_runs=0,
            total_runs=1,
            striker="Batter A",
            non_striker="Batter B",
            bowler="Bowler X",
        )
        AICommentary.objects.create(
            ball=ball,
            text="Pushed into the gap for a single.",
            status=AICommentary.Status.FALLBACK,
            model_name="deterministic-fallback",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AICommentary.objects.create(
                    ball=ball,
                    text="Duplicate commentary.",
                    status=AICommentary.Status.FALLBACK,
                )

    def test_one_prediction_per_user_match_innings_over(self):
        Prediction.objects.create(
            user=self.user,
            match=self.match,
            innings=1,
            over_number=4,
            bucket=Prediction.Bucket.MEDIUM,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Prediction.objects.create(
                    user=self.user,
                    match=self.match,
                    innings=1,
                    over_number=4,
                    bucket=Prediction.Bucket.HIGH,
                )

    def test_invalid_prediction_bucket_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Prediction.objects.create(
                    user=self.user,
                    match=self.match,
                    innings=1,
                    over_number=5,
                    bucket="20+",
                )

    def test_chat_message_links_to_user_and_match(self):
        msg = ChatMessage.objects.create(
            user=self.user,
            match=self.match,
            text="What a cover drive!",
            moderation_status=ChatMessage.ModerationStatus.APPROVED,
        )
        self.assertEqual(msg.user, self.user)
        self.assertEqual(msg.match, self.match)
