"""Lead management: create/update, search/filter, CSV import/export, duplicate detection."""
from __future__ import annotations

import csv
import io
from typing import Any

from sqlalchemy import Select, asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.core.timeutil import utcnow
from app.domain.enums import (
    ConsentStatus,
    ConsentType,
    ContactEligibility,
    CustomerInterest,
    FollowUpStatus,
    InterestType,
    LeadCategory,
    MortgageStatus,
)
from app.models import Lead, User
from app.services.compliance import normalize_phone, record_consent, refresh_eligibility
from app.voice.mock_scenarios import MOCK_SCENARIOS

CSV_HEADERS = ["full_name", "phone_number", "language_preference", "consent_status", "consent_source",
               "mortgage_bank", "monthly_installment", "notes"]
EXPORT_HEADERS = ["id", "full_name", "phone_number", "language_preference", "contact_eligibility_status",
                  "do_not_contact", "mortgage_status", "mortgage_bank", "mortgage_duration", "remaining_tenure",
                  "monthly_installment", "outstanding_balance", "interest_rate", "interest_type", "customer_interest",
                  "lead_score", "lead_category", "follow_up_consent", "preferred_callback_time", "follow_up_status",
                  "assigned_agent", "last_call_at", "last_call_outcome", "created_at"]
SORTABLE = {"lead_score", "full_name", "created_at", "updated_at", "last_call_at", "monthly_installment",
            "mortgage_duration", "lead_category"}

EDITABLE_FIELDS = {
    "full_name", "language_preference", "mortgage_status", "mortgage_bank", "mortgage_duration", "remaining_tenure",
    "outstanding_balance", "monthly_installment", "interest_rate", "interest_type", "customer_interest",
    "follow_up_consent", "preferred_callback_time", "follow_up_status", "assigned_agent_id", "lead_score",
    "lead_category",
}
ENUM_FIELDS = {"mortgage_status": MortgageStatus, "interest_type": InterestType, "customer_interest": CustomerInterest,
               "follow_up_status": FollowUpStatus, "lead_category": LeadCategory}


class LeadError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def find_by_phone(db: Session, phone: str) -> Lead | None:
    return db.scalar(select(Lead).where(Lead.phone_number == phone))


def create_lead(db: Session, data: dict[str, Any], user: User | None, *, source: str = "manual") -> Lead:
    phone = normalize_phone(data.get("phone_number"))
    if not phone:
        raise LeadError("Invalid phone number (expected an Indonesian number, e.g. +62812xxxxxxx)", 422)
    if find_by_phone(db, phone):
        raise LeadError("A lead with this phone number already exists", 409)
    name = (data.get("full_name") or "").strip()
    if not name:
        raise LeadError("full_name is required", 422)
    lang = data.get("language_preference") or "auto"
    if lang not in ("auto", "id", "en"):
        raise LeadError("language_preference must be auto, id or en", 422)
    lead = Lead(full_name=name[:160], phone_number=phone, language_preference=lang, source=source,
                attributes={}, created_at=utcnow(), updated_at=utcnow())
    scenario = data.get("mock_scenario")
    if scenario:
        if scenario not in MOCK_SCENARIOS:
            raise LeadError(f"Unknown mock_scenario '{scenario}'", 422)
        lead.attributes = {"mock_scenario": scenario}
    for k in ("mortgage_bank", "monthly_installment", "outstanding_balance", "mortgage_duration", "remaining_tenure",
              "interest_rate"):
        if data.get(k) not in (None, ""):
            setattr(lead, k, data[k])
    db.add(lead)
    db.flush()
    consent_status = (data.get("consent_status") or "NONE").upper()
    if consent_status == "GRANTED":
        source_text = (data.get("consent_source") or "").strip()
        if not source_text:
            raise LeadError("consent_source is required when consent_status is GRANTED", 422)
        record_consent(db, lead, ConsentType.TELEMARKETING_CALL, ConsentStatus.GRANTED, source_text,
                       user_id=user.id if user else None)
    else:
        refresh_eligibility(db, lead)
    return lead


def update_lead(db: Session, lead: Lead, patch: dict[str, Any]) -> Lead:
    for k, v in patch.items():
        if k not in EDITABLE_FIELDS:
            continue
        if k in ENUM_FIELDS and v is not None:
            v = ENUM_FIELDS[k](v)
        if k == "full_name" and not (v or "").strip():
            raise LeadError("full_name cannot be empty", 422)
        if k == "assigned_agent_id" and v is not None and db.get(User, v) is None:
            raise LeadError("assigned agent not found", 422)
        setattr(lead, k, v)
    if "assigned_agent_id" in patch and patch["assigned_agent_id"] and lead.follow_up_status == FollowUpStatus.NEW:
        lead.follow_up_status = FollowUpStatus.ASSIGNED
    lead.updated_at = utcnow()
    db.flush()
    return lead


def lead_query(params: dict[str, Any]) -> Select:
    q = select(Lead)
    text = (params.get("q") or "").strip()
    if text:
        like = f"%{text.lower()}%"
        digits = "".join(ch for ch in text if ch.isdigit())
        conds = [func.lower(Lead.full_name).like(like), func.lower(func.coalesce(Lead.mortgage_bank, "")).like(like)]
        if len(digits) >= 4:
            conds.append(Lead.phone_number.like(f"%{digits[-9:]}%"))
        q = q.where(or_(*conds))
    for f in ("lead_category", "customer_interest", "mortgage_status", "contact_eligibility_status", "follow_up_status"):
        v = params.get(f)
        if v:
            values = [x.strip() for x in str(v).split(",") if x.strip()]
            q = q.where(getattr(Lead, f).in_(values))
    if params.get("assigned_agent_id"):
        q = q.where(Lead.assigned_agent_id == int(params["assigned_agent_id"]))
    if params.get("do_not_contact") is not None:
        q = q.where(Lead.do_not_contact.is_(bool(params["do_not_contact"])))
    sort = params.get("sort") or "-lead_score"
    field = sort.lstrip("-")
    if field not in SORTABLE:
        field = "lead_score"
    col = getattr(Lead, field)
    q = q.order_by(desc(col).nulls_last() if sort.startswith("-") else asc(col).nulls_last(), Lead.id.desc())
    return q


def paginate(db: Session, q: Select, page: int, page_size: int) -> tuple[list[Any], int]:
    total = db.scalar(select(func.count()).select_from(q.order_by(None).subquery())) or 0
    items = db.scalars(q.offset((page - 1) * page_size).limit(page_size)).unique().all()
    return list(items), total


def _int_or_none(v: str | None) -> int | None:
    if v in (None, ""):
        return None
    digits = "".join(ch for ch in str(v) if ch.isdigit())
    return int(digits) if digits else None


def import_csv(db: Session, content: bytes, user: User | None) -> dict[str, Any]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    if "full_name" not in headers or "phone_number" not in headers:
        raise LeadError("CSV must include full_name and phone_number columns", 422)
    created = duplicates = invalid = 0
    errors: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, raw in enumerate(reader, start=2):  # header is row 1
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        phone = normalize_phone(row.get("phone_number"))
        if not row.get("full_name") or not phone:
            invalid += 1
            errors.append({"row": i, "error": "missing name or invalid phone number"})
            continue
        if phone in seen or find_by_phone(db, phone):
            duplicates += 1
            errors.append({"row": i, "error": "duplicate phone number"})
            continue
        seen.add(phone)
        consent = (row.get("consent_status") or "NONE").upper()
        if consent == "GRANTED" and not row.get("consent_source"):
            invalid += 1
            errors.append({"row": i, "error": "consent_source required when consent_status=GRANTED"})
            continue
        try:
            with db.begin_nested():
                create_lead(db, {
                    "full_name": row["full_name"], "phone_number": phone,
                    "language_preference": row.get("language_preference") or "auto",
                    "consent_status": consent, "consent_source": row.get("consent_source"),
                    "mortgage_bank": row.get("mortgage_bank") or None,
                    "monthly_installment": _int_or_none(row.get("monthly_installment")),
                }, user, source="csv_import")
            created += 1
        except LeadError as exc:
            invalid += 1
            errors.append({"row": i, "error": str(exc)})
    db.flush()
    return {"created": created, "duplicates": duplicates, "invalid": invalid, "errors": errors[:200]}


def export_csv(leads: list[Lead], *, include_phone: bool) -> str:
    from app.core.logging import mask_phone

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(EXPORT_HEADERS)
    for ld in leads:
        w.writerow([
            ld.id, ld.full_name, ld.phone_number if include_phone else mask_phone(ld.phone_number),
            ld.language_preference, ld.contact_eligibility_status.value, ld.do_not_contact, ld.mortgage_status.value,
            ld.mortgage_bank or "", ld.mortgage_duration or "", ld.remaining_tenure or "", ld.monthly_installment or "",
            ld.outstanding_balance or "", ld.interest_rate or "", ld.interest_type.value, ld.customer_interest.value,
            ld.lead_score if ld.lead_score is not None else "", ld.lead_category.value,
            "" if ld.follow_up_consent is None else ld.follow_up_consent,
            ld.preferred_callback_time.isoformat() if ld.preferred_callback_time else "", ld.follow_up_status.value,
            ld.assigned_agent.name if ld.assigned_agent else "",
            ld.last_call_at.isoformat() if ld.last_call_at else "",
            ld.last_call_outcome.value if ld.last_call_outcome else "", ld.created_at.isoformat(),
        ])
    return buf.getvalue()


def import_template() -> str:
    return ",".join(CSV_HEADERS) + "\n" + \
        "Budi Santoso,081234567890,id,GRANTED,Website form 2026-11-20 (checkbox: telemarketing),BCA,4500000,\n" + \
        "Sarah Tan,+6281298765432,en,NONE,,,,Consent pending\n"


def eligible_count(db: Session) -> int:
    return db.scalar(select(func.count(Lead.id)).where(
        Lead.contact_eligibility_status == ContactEligibility.ELIGIBLE.value)) or 0
