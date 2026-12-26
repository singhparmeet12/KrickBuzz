"""Domain service layer for cricket rules, scoreboard, simulator, and locking."""

from .cricket_rules import DeliveryOutcome, MatchRuleError, apply_delivery_rules
from .delivery_generator import DeliverySpec, generate_delivery_spec
from .leader_lock import LocalDevNoOpLock, RedisLeaderLock
from .match_service import (
    DeliveryEvent,
    MatchNotFoundError,
    MatchStateError,
    build_ball_ws_message,
    compute_match_result,
    record_delivery,
    reset_demo_match_for_new_loop,
    serialize_ball_record,
    transition_to_second_innings,
)
from .scoreboard import (
    build_scoreboard_payload,
    calculate_required_run_rate,
    calculate_run_rate,
    format_overs,
    recompute_innings_totals,
)

__all__ = [
    "DeliveryEvent",
    "DeliveryOutcome",
    "DeliverySpec",
    "LocalDevNoOpLock",
    "MatchNotFoundError",
    "MatchRuleError",
    "MatchStateError",
    "RedisLeaderLock",
    "apply_delivery_rules",
    "build_ball_ws_message",
    "build_scoreboard_payload",
    "calculate_required_run_rate",
    "calculate_run_rate",
    "compute_match_result",
    "format_overs",
    "generate_delivery_spec",
    "recompute_innings_totals",
    "record_delivery",
    "reset_demo_match_for_new_loop",
    "serialize_ball_record",
    "transition_to_second_innings",
]
