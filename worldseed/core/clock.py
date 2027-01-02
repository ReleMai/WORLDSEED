from __future__ import annotations
from dataclasses import dataclass

MINUTES_PER_DAY = 1440
DAYS_PER_SEASON = 30
DAYS_PER_YEAR = DAYS_PER_SEASON * 4
SEASONS = ("spring", "summer", "autumn", "winter")

@dataclass(slots=True)
class GameClock:
    minute: int = 8 * 60

    @property
    def day_index(self) -> int:
        return self.minute // MINUTES_PER_DAY

    @property
    def year(self) -> int:
        return self.day_index // DAYS_PER_YEAR + 1

    @property
    def day_of_year(self) -> int:
        return self.day_index % DAYS_PER_YEAR

    @property
    def season(self) -> str:
        return SEASONS[(self.day_of_year // DAYS_PER_SEASON) % 4]

    @property
    def day_of_season(self) -> int:
        return self.day_of_year % DAYS_PER_SEASON + 1

    @property
    def hour(self) -> int:
        return (self.minute % MINUTES_PER_DAY) // 60

    @property
    def minute_of_hour(self) -> int:
        return self.minute % 60

    def advance(self, minutes: int) -> tuple[int, int]:
        old = self.minute
        self.minute += max(0, int(minutes))
        return old, self.minute

    def label(self) -> str:
        return f"Y{self.year} {self.season.title()} {self.day_of_season}, {civil_time(self.minute)}"


def civil_time(minute: int) -> str:
    hour = minute // 60 % 24
    return f"{hour % 12 or 12}:{minute%60:02d} {'PM' if hour >= 12 else 'AM'}"
