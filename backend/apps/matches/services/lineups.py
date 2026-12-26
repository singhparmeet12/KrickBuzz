"""Team rosters and deterministic batter/bowler rotation helpers."""

TEAM_BATTERS: dict[str, list[str]] = {
    "India": [
        "Rohit Sharma",
        "Virat Kohli",
        "Suryakumar Yadav",
        "Rishabh Pant",
        "Hardik Pandya",
        "Shivam Dube",
        "Ravindra Jadeja",
        "Axar Patel",
        "Kuldeep Yadav",
        "Jasprit Bumrah",
        "Arshdeep Singh",
    ],
    "Australia": [
        "David Warner",
        "Travis Head",
        "Mitchell Marsh",
        "Glenn Maxwell",
        "Marcus Stoinis",
        "Tim David",
        "Matthew Wade",
        "Pat Cummins",
        "Mitchell Starc",
        "Adam Zampa",
        "Josh Hazlewood",
    ],
}

TEAM_BOWLERS: dict[str, list[str]] = {
    "India": [
        "Jasprit Bumrah",
        "Arshdeep Singh",
        "Hardik Pandya",
        "Kuldeep Yadav",
        "Ravindra Jadeja",
    ],
    "Australia": [
        "Mitchell Starc",
        "Josh Hazlewood",
        "Pat Cummins",
        "Adam Zampa",
        "Glenn Maxwell",
    ],
}


def get_batting_order(team_name: str) -> list[str]:
    """Return an 11-player batting order for a team (generic fallback if unknown)."""
    if team_name in TEAM_BATTERS:
        return TEAM_BATTERS[team_name]
    return [f"{team_name} Batter {i}" for i in range(1, 12)]


def get_bowling_attack(team_name: str) -> list[str]:
    """Return a 5-bowler rotation for a team (generic fallback if unknown)."""
    if team_name in TEAM_BOWLERS:
        return TEAM_BOWLERS[team_name]
    return [f"{team_name} Bowler {i}" for i in range(1, 6)]


def opening_batters(team_name: str) -> tuple[str, str]:
    order = get_batting_order(team_name)
    return order[0], order[1]


def next_batter_for(team_name: str, wickets_fallen: int) -> str:
    """
    Return the incoming batter after `wickets_fallen` wickets (1..9).
    Falls back to the final player if called at 10 wickets.
    """
    order = get_batting_order(team_name)
    next_index = min(wickets_fallen + 1, len(order) - 1)
    return order[next_index]


def bowler_for_over(team_name: str, over_number: int) -> str:
    """Return the bowler assigned to a 1-indexed over (never repeats consecutive overs)."""
    attack = get_bowling_attack(team_name)
    index = max(over_number - 1, 0) % len(attack)
    return attack[index]
