"""Demo helpers: run mock calls end-to-end synchronously (mock provider only)."""
from __future__ import annotations

from sqlalchemy import select

from app.db.session import session_scope
from app.domain.enums import CampaignStatus
from app.models import Call, Campaign
from app.services.calls import initiate_call
from app.services.scheduler import select_calls


class DemoError(Exception):
    pass


def run_simulation(campaign_id: int, count: int, ignore_window: bool = True) -> dict:
    with session_scope() as db:
        c = db.get(Campaign, campaign_id)
        if c is None:
            raise DemoError("Campaign not found")
        if c.provider != "mock":
            raise DemoError("Simulation is only available for campaigns using the mock provider")
        if c.status != CampaignStatus.ACTIVE:
            raise DemoError("Start the campaign before simulating calls")
    created: list[int] = []
    skipped_total: dict[str, int] = {}
    while len(created) < count:
        with session_scope() as db:
            ids, skipped = select_calls(db, campaign_id=campaign_id, ignore_window=ignore_window,
                                        max_new=count - len(created))
        for k, v in skipped.items():
            skipped_total[k] = skipped_total.get(k, 0) + v
        if not ids:
            break
        for cid in ids:
            initiate_call(cid, inline=True)
            created.append(cid)
    with session_scope() as db:
        calls = db.scalars(select(Call).where(Call.id.in_(created))).unique().all() if created else []
        completed = sum(1 for c in calls if c.call_status.is_terminal)
        outcomes: dict[str, int] = {}
        for c in calls:
            outcomes[c.call_outcome.value] = outcomes.get(c.call_outcome.value, 0) + 1
    return {"initiated": len(created), "completed": completed, "outcomes": outcomes, "skipped": skipped_total}
