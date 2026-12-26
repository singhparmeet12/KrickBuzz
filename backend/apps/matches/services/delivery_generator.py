"""
Pure cricket delivery outcome generator.

Kept strictly separate from scoring rules and persistence so both probability
tuning and rules verification can be tested independently.
"""

from dataclasses import dataclass
import random

from apps.matches.models import Ball


@dataclass(frozen=True)
class DeliverySpec:
    """Raw outcome of a single ball before rules validation and state transitions."""

    batter_runs: int = 0
    extra_runs: int = 0
    extra_type: str | None = None
    is_wicket: bool = False
    dismissal_type: str | None = None


# Weighted T20-style outcome table summing to 100.0
_OUTCOME_WEIGHTS: list[tuple[str, float]] = [
    ("DOT", 30.0),
    ("SINGLE", 27.0),
    ("DOUBLE", 10.0),
    ("TRIPLE", 1.0),
    ("FOUR", 12.0),
    ("SIX", 6.0),
    ("WICKET", 5.0),
    ("WIDE", 4.0),
    ("NO_BALL", 2.0),
    ("BYE", 1.5),
    ("LEG_BYE", 1.5),
]

_DISMISSAL_TYPES = [
    (Ball.DismissalType.CAUGHT, 45.0),
    (Ball.DismissalType.BOWLED, 22.0),
    (Ball.DismissalType.LBW, 15.0),
    (Ball.DismissalType.RUN_OUT, 11.0),
    (Ball.DismissalType.STUMPED, 7.0),
]


def _weighted_choice(options: list[tuple[str, float]], rng: random.Random) -> str:
    labels = [label for label, _ in options]
    weights = [weight for _, weight in options]
    return rng.choices(labels, weights=weights, k=1)[0]


def generate_delivery_spec(rng: random.Random | None = None) -> DeliverySpec:
    """Generate a realistic T20 cricket delivery outcome."""
    generator = rng or random.Random()
    outcome = _weighted_choice(_OUTCOME_WEIGHTS, generator)

    if outcome == "DOT":
        return DeliverySpec(batter_runs=0)
    if outcome == "SINGLE":
        return DeliverySpec(batter_runs=1)
    if outcome == "DOUBLE":
        return DeliverySpec(batter_runs=2)
    if outcome == "TRIPLE":
        return DeliverySpec(batter_runs=3)
    if outcome == "FOUR":
        return DeliverySpec(batter_runs=4)
    if outcome == "SIX":
        return DeliverySpec(batter_runs=6)
    if outcome == "WICKET":
        dismissal = _weighted_choice(_DISMISSAL_TYPES, generator)
        return DeliverySpec(
            batter_runs=0,
            is_wicket=True,
            dismissal_type=dismissal,
        )
    if outcome == "WIDE":
        # Usually 1 wide penalty; occasionally an extra run off a misfield.
        extra = generator.choices([1, 2], weights=[85.0, 15.0], k=1)[0]
        return DeliverySpec(
            batter_runs=0,
            extra_runs=extra,
            extra_type=Ball.ExtraType.WIDE,
        )
    if outcome == "NO_BALL":
        batter_runs = generator.choices([0, 1, 2, 4], weights=[40.0, 25.0, 15.0, 20.0], k=1)[0]
        return DeliverySpec(
            batter_runs=batter_runs,
            extra_runs=1,
            extra_type=Ball.ExtraType.NO_BALL,
        )
    if outcome == "BYE":
        extra = generator.choices([1, 2], weights=[75.0, 25.0], k=1)[0]
        return DeliverySpec(
            batter_runs=0,
            extra_runs=extra,
            extra_type=Ball.ExtraType.BYE,
        )
    # LEG_BYE
    extra = generator.choices([1, 2], weights=[80.0, 20.0], k=1)[0]
    return DeliverySpec(
        batter_runs=0,
        extra_runs=extra,
        extra_type=Ball.ExtraType.LEG_BYE,
    )
