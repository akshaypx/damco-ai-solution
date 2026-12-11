import re
from datetime import date, timedelta

from pydantic import BaseModel

CARDIO_ACTIVITY = re.compile(
    r"\b(?:cardio|run(?:s|ning)?|jog(?:ging)?|walk(?:ing)?|hike|hiking|treadmill|"
    r"cycl(?:e|ing)|bik(?:e|ing)|swim(?:ming)?|rowing|elliptical|stairmaster|"
    r"jump rope|skipping rope|aerobics|zumba)\b",
    re.IGNORECASE,
)
STRENGTH_ACTIVITY = re.compile(
    r"\b(?:strength|weights?|lifting|squats?|deadlifts?|press(?:es)?|push[ -]?ups?|pull[ -]?ups?)\b",
    re.IGNORECASE,
)


class FitnessDay(BaseModel):
    day: date
    workouts: int = 0
    cardio_sessions: int = 0
    cardio_minutes: int | None = None
    cardio_without_duration: int = 0
    protein_g: float | None = None


def summarize_week(start: date, workouts: list[dict], meals: list[dict]) -> list[FitnessDay]:
    week = [start + timedelta(days=offset) for offset in range(7)]
    days = {day: FitnessDay(day=day) for day in week}
    for row in workouts:
        day = days[row["day"]]
        day.workouts += 1
        details = row["details"]
        name = details["activity"]
        if CARDIO_ACTIVITY.search(name) and not STRENGTH_ACTIVITY.search(name):
            day.cardio_sessions += 1
            duration = details.get("duration_minutes")
            if duration is None:
                day.cardio_without_duration += 1
            else:
                day.cardio_minutes = (day.cardio_minutes or 0) + duration

    for row in meals:
        days[row["day"]].protein_g = round(row["protein_g"], 1)

    return list(days.values())
