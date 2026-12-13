import datetime as dt
from collections import defaultdict
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.config import settings
from app.core.exceptions import BusinessRuleError, NotFoundError
from app.modules.avito.models import AvitoProfile
from app.modules.call_center.models import Call
from app.modules.dashboard.schemas import DashboardFilters
from app.modules.orders.models import Order

MAIN_BRANCH = "Основной филиал"
UNASSIGNED = "Без филиала"


def utc(value: dt.datetime) -> dt.datetime:
    return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)


@dataclass(frozen=True)
class Period:
    today: dt.date
    first: dt.date
    last: dt.date
    start: dt.datetime
    end: dt.datetime
    timezone: ZoneInfo

    @classmethod
    def from_filters(cls, filters: DashboardFilters, now: dt.datetime):
        tz = ZoneInfo(settings.SCHEDULE_TIMEZONE)
        today = now.astimezone(tz).date()
        start = filters.start or today
        end = filters.end or start
        if not dt.date(2000, 1, 1) <= start <= end <= dt.date(2100, 12, 31):
            raise BusinessRuleError("Проверьте даты периода")
        if (end - start).days > 30:
            raise BusinessRuleError("Выберите период не длиннее 31 дня")
        return cls(
            today,
            start,
            end,
            dt.datetime.combine(start, dt.time.min, tz).astimezone(dt.UTC),
            dt.datetime.combine(end + dt.timedelta(days=1), dt.time.min, tz).astimezone(dt.UTC),
            tz,
        )

    def includes(self, value: dt.datetime | None) -> bool:
        return value is not None and self.start <= utc(value) < self.end


class Scope:
    def __init__(self, user, profiles, call_branches):
        self.user = user
        self.profiles = {profile.id: profile for profile in profiles}
        branches = set(call_branches)
        grants = set()
        self.mechanic_branches: dict[int, set[str]] = defaultdict(set)
        for profile in profiles:
            branches.update(profile.branches)
            grants.update(profile.grants.get(str(user.id), []))
            for branch, values in profile.branch_mechanics.items():
                for mechanic in values:
                    self.mechanic_branches[mechanic].add(branch)
        self.named_branches = branches
        self.default_branch = (
            next(iter(branches)) if len(branches) == 1 else UNASSIGNED if branches else MAIN_BRANCH
        )
        self.branches = branches | {self.default_branch} if user.is_owner else grants
        if not user.is_owner and not branches:
            self.branches = {MAIN_BRANCH}

    @classmethod
    async def load(cls, session, user):
        profiles = (
            await session.scalars(
                select(AvitoProfile).where(AvitoProfile.organization_id == user.organization_id)
            )
        ).all()
        branches = (
            await session.scalars(
                select(Call.branch)
                .distinct()
                .where(Call.organization_id == user.organization_id, Call.branch != "")
            )
        ).all()
        locations = (
            await session.scalars(
                select(Order.branch)
                .distinct()
                .where(Order.organization_id == user.organization_id, Order.branch.is_not(None))
            )
        ).all()
        from app.modules.network.models import Workshop

        points = (
            await session.scalars(
                select(Workshop).where(Workshop.organization_id == user.organization_id)
            )
        ).all()
        scope = cls(user, profiles, [*branches, *locations, *(w.name for w in points)])
        scope.has_directory = bool(points)
        if points:
            if not user.is_owner:
                scope.branches = {
                    w.name for w in points if w.config["active"] and user.id in w.config["staff"]
                }
            scope.mechanic_branches.clear()
            for w in points:
                if w.config["active"]:
                    for mid in w.config["mechanics"]:
                        scope.mechanic_branches[mid].add(w.name)
        return scope

    def has(self, permission: str) -> bool:
        return self.user.is_owner or bool((self.user.ui_permissions or {}).get(permission))

    def allow_branch(self, branch: str):
        if branch and branch not in self.branches:
            raise NotFoundError("Филиал не найден")

    def include(self, branch: str, selected: str = "") -> bool:
        return branch in self.branches and (not selected or branch == selected)

    def mechanic_branch(self, id: int | None) -> str:
        matches = self.mechanic_branches.get(id, set())
        if len(matches) == 1:
            return next(iter(matches))
        return self.default_branch

    def avito_visible(self, profile, branch: str) -> bool:
        if self.user.is_owner:
            return True
        grants = set(profile.grants.get(str(self.user.id), []))
        if getattr(self, "has_directory", False):
            grants &= self.branches
        if branch:
            return branch in grants
        return bool(grants) and grants == set(profile.branches)
