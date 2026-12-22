from pathlib import Path

from utils.path_tool import get_abs_path


def load_gp_booking_followup() -> str:
    """Load instructions for following up on a full slot or replacing a previously suggested GP."""
    path = Path(get_abs_path(".agents/skills/gp-booking-followup/SKILL.md"))
    _, _, body = path.read_text(encoding="utf-8").split("---", 2)
    return body.strip()
