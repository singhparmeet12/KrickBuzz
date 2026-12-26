import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.matches.models import Match


class Prediction(models.Model):
    """
    User prediction for total runs scored in an upcoming cricket over.

    Database constraints guarantee:
    - One prediction per user per match, innings, and over number.
    - Bucket is strictly one of '0-5', '6-10', '11+'.
    - Points, once scored, are strictly 0, 3, or 10.
    """

    class Bucket(models.TextChoices):
        LOW = "0-5", "0-5 runs"
        MEDIUM = "6-10", "6-10 runs"
        HIGH = "11+", "11+ runs"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        LOCKED = "LOCKED", "Locked"
        SCORED = "SCORED", "Scored"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="predictions",
    )
    match = models.ForeignKey(
        Match,
        on_delete=models.CASCADE,
        related_name="predictions",
    )
    innings = models.PositiveSmallIntegerField()
    over_number = models.PositiveSmallIntegerField()
    bucket = models.CharField(max_length=8, choices=Bucket.choices)
    points = models.PositiveSmallIntegerField(null=True, blank=True)
    actual_runs = models.PositiveSmallIntegerField(null=True, blank=True)
    actual_bucket = models.CharField(
        max_length=8,
        choices=Bucket.choices,
        null=True,
        blank=True,
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    scored_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "predictions"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "match", "innings", "over_number"],
                name="uniq_prediction_user_match_innings_over",
            ),
            models.CheckConstraint(
                condition=Q(bucket__in=["0-5", "6-10", "11+"]),
                name="chk_prediction_bucket_valid",
            ),
            models.CheckConstraint(
                condition=Q(innings__in=[1, 2]),
                name="chk_prediction_innings_valid",
            ),
            models.CheckConstraint(
                condition=Q(over_number__gte=1),
                name="chk_prediction_over_positive",
            ),
            models.CheckConstraint(
                condition=Q(points__isnull=True) | Q(points__in=[0, 3, 10]),
                name="chk_prediction_points_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["match", "innings", "over_number", "status"],
                name="idx_pred_match_inn_over_st",
            ),
            models.Index(fields=["match", "user"], name="idx_pred_match_user"),
        ]

    def __str__(self) -> str:
        return f"{self.user_id} {self.match_id} {self.innings}i ov{self.over_number} [{self.bucket}] ({self.status})"
