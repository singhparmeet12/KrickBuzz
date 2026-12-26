from decimal import Decimal, ROUND_HALF_UP
import uuid

from django.db import models
from django.db.models import F, Q


class Match(models.Model):
    """
    Represents a cricket match (including the continuous 'demo' match).

    String primary keys allow clean contractual IDs such as id='demo'.
    `last_seq` is incremented atomically under select_for_update() when
    persisting each Ball so sequence numbers are strictly increasing.
    """

    class Status(models.TextChoices):
        UPCOMING = "UPCOMING", "Upcoming"
        LIVE = "LIVE", "Live"
        INNINGS_BREAK = "INNINGS_BREAK", "Innings Break"
        COMPLETED = "COMPLETED", "Completed"

    id = models.CharField(primary_key=True, max_length=64)
    name = models.CharField(max_length=160)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.LIVE,
        db_index=True,
    )
    team_a = models.CharField(max_length=80)
    team_b = models.CharField(max_length=80)
    batting_team = models.CharField(max_length=80)
    bowling_team = models.CharField(max_length=80)
    current_innings = models.PositiveSmallIntegerField(default=1)
    overs_limit = models.PositiveSmallIntegerField(default=20)
    first_innings_runs = models.PositiveIntegerField(null=True, blank=True)
    target_runs = models.PositiveIntegerField(null=True, blank=True)
    total_runs = models.PositiveIntegerField(default=0)
    total_wickets = models.PositiveSmallIntegerField(default=0)
    legal_balls = models.PositiveIntegerField(default=0)
    extras_total = models.PositiveIntegerField(default=0)
    last_seq = models.PositiveIntegerField(default=0)
    current_striker = models.CharField(max_length=80, blank=True, default="")
    current_non_striker = models.CharField(max_length=80, blank=True, default="")
    current_bowler = models.CharField(max_length=80, blank=True, default="")
    result_summary = models.CharField(max_length=160, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "matches"
        ordering = ["-updated_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(current_innings__in=[1, 2]),
                name="chk_match_innings_valid",
            ),
            models.CheckConstraint(
                condition=Q(total_wickets__lte=10),
                name="chk_match_wickets_lte_10",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.id}: {self.name} ({self.total_runs}/{self.total_wickets}, {self.overs_display} ov)"

    @property
    def overs_display(self) -> str:
        """Cricket overs notation counting legal deliveries only (e.g. 4.3)."""
        completed_overs, balls_in_over = divmod(self.legal_balls, 6)
        return f"{completed_overs}.{balls_in_over}"

    @property
    def current_over_number(self) -> int:
        """1-indexed over number currently in progress (or next over when at exact break)."""
        return (self.legal_balls // 6) + 1

    @property
    def run_rate(self) -> float:
        """Runs scored per legal over using Decimal precision."""
        if self.legal_balls == 0:
            return 0.0
        rate = (Decimal(self.total_runs) * Decimal(6)) / Decimal(self.legal_balls)
        return float(rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    @property
    def remaining_balls(self) -> int:
        """Legal deliveries remaining in the current innings."""
        return max((self.overs_limit * 6) - self.legal_balls, 0)

    @property
    def runs_remaining(self) -> int | None:
        """Runs required to win during a 2nd-innings chase, or None otherwise."""
        if self.current_innings != 2 or self.target_runs is None:
            return None
        return max(self.target_runs - self.total_runs, 0)

    @property
    def required_run_rate(self) -> float | None:
        """Required run rate during a 2nd-innings chase using Decimal precision."""
        if self.current_innings != 2 or self.target_runs is None:
            return None
        rem_runs = self.runs_remaining
        rem_balls = self.remaining_balls
        if rem_runs == 0:
            return 0.0
        if rem_balls <= 0:
            return None
        rate = (Decimal(rem_runs) * Decimal(6)) / Decimal(rem_balls)
        return float(rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class Ball(models.Model):
    """
    Immutable persisted record of a single cricket delivery.

    `seq` is strictly increasing and unique within a match. WebSocket replay
    and REST catch-up rely exclusively on `seq` (never on timestamps).
    """

    class ExtraType(models.TextChoices):
        WIDE = "WIDE", "Wide"
        NO_BALL = "NO_BALL", "No Ball"
        BYE = "BYE", "Bye"
        LEG_BYE = "LEG_BYE", "Leg Bye"

    class DismissalType(models.TextChoices):
        BOWLED = "BOWLED", "Bowled"
        CAUGHT = "CAUGHT", "Caught"
        LBW = "LBW", "LBW"
        RUN_OUT = "RUN_OUT", "Run Out"
        STUMPED = "STUMPED", "Stumped"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    match = models.ForeignKey(Match, on_delete=models.CASCADE, related_name="balls")
    innings = models.PositiveSmallIntegerField()
    seq = models.PositiveIntegerField()
    over_number = models.PositiveSmallIntegerField()
    ball_number = models.PositiveSmallIntegerField()
    batter_runs = models.PositiveSmallIntegerField(default=0)
    extra_runs = models.PositiveSmallIntegerField(default=0)
    total_runs = models.PositiveSmallIntegerField(default=0)
    extra_type = models.CharField(
        max_length=16,
        choices=ExtraType.choices,
        null=True,
        blank=True,
    )
    is_legal = models.BooleanField(default=True)
    is_wicket = models.BooleanField(default=False)
    dismissal_type = models.CharField(
        max_length=32,
        choices=DismissalType.choices,
        null=True,
        blank=True,
    )
    striker = models.CharField(max_length=80)
    non_striker = models.CharField(max_length=80)
    bowler = models.CharField(max_length=80)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "balls"
        ordering = ["seq"]
        constraints = [
            models.UniqueConstraint(
                fields=["match", "seq"],
                name="uniq_ball_match_seq",
            ),
            models.CheckConstraint(
                condition=Q(innings__in=[1, 2]),
                name="chk_ball_innings_valid",
            ),
            models.CheckConstraint(
                condition=Q(seq__gte=1),
                name="chk_ball_seq_positive",
            ),
            models.CheckConstraint(
                condition=Q(total_runs=F("batter_runs") + F("extra_runs")),
                name="chk_ball_runs_sum",
            ),
        ]
        indexes = [
            models.Index(fields=["match", "seq"], name="idx_ball_match_seq"),
            models.Index(
                fields=["match", "innings", "over_number"],
                name="idx_ball_match_inn_over",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.match_id} seq={self.seq} ({self.innings}i {self.over_number}.{self.ball_number}: {self.total_runs})"


class AICommentary(models.Model):
    """
    Stores exactly one commentary record per persisted Ball.

    `status` and `model_name` explicitly distinguish live Gemini-generated text
    from deterministic fallback text so fallback output is never misrepresented.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        GENERATED = "GENERATED", "Generated (AI)"
        FALLBACK = "FALLBACK", "Fallback (Deterministic)"
        FAILED = "FAILED", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ball = models.OneToOneField(
        Ball,
        on_delete=models.CASCADE,
        related_name="commentary",
    )
    text = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    model_name = models.CharField(max_length=64, blank=True, default="")
    error_message = models.CharField(max_length=255, blank=True, default="")
    retry_count = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ai_commentary"
        verbose_name_plural = "AI commentary"
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["PENDING", "GENERATED", "FALLBACK", "FAILED"]),
                name="chk_commentary_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"Commentary ball seq={self.ball.seq} [{self.status}]"
