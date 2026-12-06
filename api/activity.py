from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class ActivityDraft(BaseModel):
    kind: Literal["workout", "recovery"]
    day: date
    activity: str = Field(default="", max_length=120)
    duration_minutes: int | None = Field(default=None, gt=0, le=1440)
    energy: int | None = Field(default=None, ge=1, le=5)
    soreness: int | None = Field(default=None, ge=1, le=5)
    sleep_hours: float | None = Field(default=None, ge=0, le=24)
    notes: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def check_details(self):
        if self.kind == "workout":
            if not self.activity.strip():
                raise ValueError("Enter the workout activity.")
            if any(value is not None for value in (self.energy, self.soreness, self.sleep_hours)):
                raise ValueError("Use a recovery check-in for sleep, energy, and soreness.")
        elif self.activity or self.duration_minutes is not None or (
            not self.notes.strip() and all(value is None for value in (self.energy, self.soreness, self.sleep_hours))
        ):
            raise ValueError("Enter sleep, energy, soreness, or a recovery note.")
        return self


class ActivityEntry(ActivityDraft):
    id: UUID
