from dataclasses import dataclass
from datetime import date

class PortalError(Exception):
    def __init__(self, message, retry_after=0):
        super().__init__(message)
        self.retry_after = retry_after
class SessionExpired(PortalError): pass
class TemporaryError(PortalError): pass
class UncertainWrite(PortalError): pass
class StopJob(PortalError): pass
class AccountChoice(PortalError):
    def __init__(self, labels):
        super().__init__('Select a dining account.'); self.labels = labels

@dataclass(frozen=True)
class MealKey:
    plan: str
    day: date
    meal: str
    distribution: str
    food: str
    restaurant: str

@dataclass(frozen=True)
class Meal:
    key: MealKey
    server_id: str
    name: str
    price: int | None
    reserved: bool
    count: int
    enabled: bool
    supported: bool

@dataclass
class Menu:
    meals: dict[MealKey, Meal]
    balance: int
    week: str
    message: str = ''
    outcome: str = ''

@dataclass(frozen=True)
class Job:
    group: str
    restaurant: str
    key: MealKey
    name: str
    price_cap: int
    wallet: str

@dataclass(frozen=True)
class WeeklyJob:
    group: str
    wallet: str
    restaurants: tuple[tuple[str, str], ...]
    dates: tuple[date, ...]
    timeout: int = 80
    retry_delay: int = 5
    attempts: int = 7
