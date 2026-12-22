"""Per-login booking facts, independent of model-written conversation summaries."""
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


def sydney_day(value):
    if isinstance(value, date):
        return value.isoformat()
    today = datetime.now(ZoneInfo("Australia/Sydney")).date()
    return (today + timedelta(days=int(value in ("tomorrow", "明天")))).isoformat()


@dataclass
class BookingContext:
    user_identity: int | None = None
    user_location: tuple | None = None
    insurance_plan: str | None = None
    doctor_specialization: str | None = None
    preferred_date: str | None = None
    preferred_time_range: str | None = None
    selected_clinic: int | None = None
    selected_doctor: int | None = None
    selected_schedule: int | None = None
    confirmation_state: str = "idle"
    candidates: list = field(default_factory=list)
    refresh_required: bool = False
    excluded_doctor: int | None = None
    language: str | None = None
    radius_km: float = 10

    def snapshot(self):
        facts = asdict(self)
        facts["user_location"] = self.user_location is not None
        facts["candidates"] = [s["id"] for s in self.candidates]
        return facts

    def invalidate(self):
        self.candidates.clear()
        self.selected_schedule = None
        self.confirmation_state = "idle"
        self.refresh_required = True

    def update(self, **values):
        if any(getattr(self, k) != v for k, v in values.items()):
            self.invalidate()
            for key, value in values.items():
                setattr(self, key, value)

    def remember(self, rows):
        self.candidates = list(rows)
        self.refresh_required = False

    def revise(self, text):
        """Recognize corrections even if the model tries to reuse an obsolete ID."""
        changes = {}
        day = re.search(r"今天|明天|后天|\btoday\b|\btomorrow\b|\d{4}-\d{2}-\d{2}", text, re.I)
        if day:
            value = day[0].lower()
            if value == "后天":
                value = (date.fromisoformat(sydney_day("明天")) + timedelta(days=1)).isoformat()
            changes["preferred_date"] = value if "-" in value else sydney_day(value)
        period = re.search(r"上午|早上|下午|全天|morning|afternoon|any time", text, re.I)
        if period:
            term = period[0].lower()
            changes["preferred_time_range"] = {
                "上午": "morning", "早上": "morning", "下午": "afternoon",
                "全天": "all", "any time": "all",
            }.get(term, term)
        exact = re.search(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)", text)
        chinese_hour = re.search(r"(?<!\d)([01]?\d|2[0-3])点(半)?", text)
        if exact or chinese_hour:
            if exact:
                hour, minute = int(exact[1]), int(exact[2])
            else:
                hour, minute = int(chinese_hour[1]), 30 if chinese_hour[2] else 0
            if changes.get("preferred_time_range", self.preferred_time_range) == "afternoon" and hour < 12:
                hour += 12
            start = hour * 60 + minute
            end = min(start + 30, 1439)
            changes["preferred_time_range"] = f"{hour:02}:{minute:02}/{end//60:02}:{end%60:02}"
        doctor = re.search(r"(?:医生|doctor|dr)[ #号.]*([0-9]+)", text, re.I)
        if doctor:
            changes.update(selected_doctor=int(doctor[1]), selected_clinic=None, excluded_doctor=None)
        elif re.search(r"换.{0,3}(?:医生|GP)|another (?:doctor|gp)|different doctor", text, re.I):
            self.excluded_doctor = self.selected_doctor or next(
                (s["doctor"] for s in self.candidates), None)
            changes.update(selected_doctor=None, selected_clinic=None)
            self.invalidate()
        if changes:
            self.update(**changes)
