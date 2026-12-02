from pydantic import BaseModel, computed_field


class FitnessProfile(BaseModel, frozen=True):
    height_cm: int = 180
    weight_kg: int = 98
    daily_calorie_goal: int = 2600
    dietary_preferences: str = "Indian cuisine, vegetarian and non-vegetarian"
    health_conditions: str = "None"
    medical_dietary_concerns: str = "None"

    @computed_field
    @property
    def bmi(self) -> float:
        return round(self.weight_kg / (self.height_cm / 100) ** 2, 1)


# The app supports one configured account. Its starter profile is read-only.
ACCOUNT_PROFILE = FitnessProfile()
