"""Auth, RBAC, lead CRUD, eligibility, CSV import/export, DNC via API."""
from __future__ import annotations

from app.domain.enums import ContactEligibility, UserRole
from app.models import ConsentRecord, DoNotContact, Lead


# ----------------------------------------------------------------------------- auth / RBAC
def test_login_and_me(client, users):
    r = client.post("/api/v1/auth/login", json={"email": "ADMIN@test.local", "password": "admin-pass-123"})
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["role"] == "admin" and "password_hash" not in body["user"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json()["email"] == "admin@test.local"


def test_login_rejects_bad_password_and_inactive_user(client, users, db):
    assert client.post("/api/v1/auth/login", json={"email": "admin@test.local", "password": "nope"}).status_code == 401
    u = users[UserRole.VIEWER]
    u.is_active = False
    db.commit()
    assert client.post("/api/v1/auth/login", json={"email": "viewer@test.local",
                                                   "password": "viewer-pass-123"}).status_code == 401


def test_protected_endpoints_require_valid_token(client, users):
    assert client.get("/api/v1/leads").status_code in (401, 403)
    assert client.get("/api/v1/leads", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_rbac_matrix(client, auth):
    lead = {"full_name": "A", "phone_number": "081234500001"}
    assert client.post("/api/v1/leads", json=lead, headers=auth(UserRole.VIEWER)).status_code == 403
    assert client.post("/api/v1/leads", json=lead, headers=auth(UserRole.SALES_AGENT)).status_code == 403
    assert client.post("/api/v1/leads", json=lead, headers=auth(UserRole.SUPERVISOR)).status_code == 201
    assert client.post("/api/v1/campaigns", json={"campaign_name": "x"}, headers=auth(UserRole.SALES_AGENT)).status_code == 403
    new_user = {"name": "N", "email": "new.user@example.com", "password": "longpassword", "role": "viewer"}
    assert client.post("/api/v1/users", json=new_user, headers=auth(UserRole.SUPERVISOR)).status_code == 403
    assert client.post("/api/v1/users", json=new_user, headers=auth(UserRole.ADMIN)).status_code == 201
    assert client.put("/api/v1/settings/scoring", json={"active_mortgage": 25},
                      headers=auth(UserRole.SUPERVISOR)).status_code == 403
    assert client.get("/api/v1/leads/export", headers=auth(UserRole.VIEWER)).status_code == 403


def test_viewer_never_sees_full_phone_numbers(client, auth, lead_factory):
    lead_factory(phone="+6281234567890")
    items = client.get("/api/v1/leads", headers=auth(UserRole.VIEWER)).json()["items"]
    assert items[0]["phone_number"] is None and items[0]["phone_masked"].startswith("+62812")
    assert "****" in items[0]["phone_masked"]
    admin_items = client.get("/api/v1/leads", headers=auth(UserRole.ADMIN)).json()["items"]
    assert admin_items[0]["phone_number"] == "+6281234567890"


# ----------------------------------------------------------------------------- leads
def test_create_lead_normalizes_phone_and_requires_consent_for_eligibility(client, auth):
    h = auth()
    r = client.post("/api/v1/leads", json={"full_name": "Budi", "phone_number": "0812-3456-7801"}, headers=h)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["phone_number"] == "+6281234567801"
    assert body["contact_eligibility_status"] == ContactEligibility.PENDING_CONSENT.value  # upload != consent

    dup = client.post("/api/v1/leads", json={"full_name": "Budi 2", "phone_number": "+62 812 3456 7801"}, headers=h)
    assert dup.status_code == 409

    bad = client.post("/api/v1/leads", json={"full_name": "X", "phone_number": "12345abc"}, headers=h)
    assert bad.status_code == 422

    no_source = client.post("/api/v1/leads", json={"full_name": "C", "phone_number": "081234567802",
                                                   "consent_status": "GRANTED"}, headers=h)
    assert no_source.status_code == 422

    ok = client.post("/api/v1/leads", json={"full_name": "C", "phone_number": "081234567802", "consent_status": "GRANTED",
                                           "consent_source": "Web form 2026-11-20"}, headers=h)
    assert ok.json()["contact_eligibility_status"] == ContactEligibility.ELIGIBLE.value


def test_consent_grant_and_revoke_changes_eligibility(client, auth, lead_factory):
    lead = lead_factory(consent=False)
    h = auth()
    r = client.post(f"/api/v1/leads/{lead.id}/consent", headers=h,
                    json={"consent_status": "GRANTED", "consent_source": "Signed branch form #123"})
    assert r.status_code == 201
    assert client.get(f"/api/v1/leads/{lead.id}", headers=h).json()["contact_eligibility_status"] == "ELIGIBLE"
    client.post(f"/api/v1/leads/{lead.id}/consent", headers=h,
                json={"consent_status": "REVOKED", "consent_source": "Customer email"})
    assert client.get(f"/api/v1/leads/{lead.id}", headers=h).json()["contact_eligibility_status"] == "PENDING_CONSENT"


def test_manual_dnc_suppresses_and_blocks_consent_regrant(client, auth, lead_factory, db):
    lead = lead_factory()
    h = auth(UserRole.SALES_AGENT)
    r = client.post(f"/api/v1/leads/{lead.id}/do-not-contact", json={"reason": "asked by phone"}, headers=h)
    assert r.status_code == 200 and r.json()["do_not_contact"] is True
    assert db.query(DoNotContact).filter_by(phone_number=lead.phone_number).count() == 1
    regrant = client.post(f"/api/v1/leads/{lead.id}/consent", headers=auth(),
                          json={"consent_status": "GRANTED", "consent_source": "new form"})
    assert regrant.status_code == 409
    call = client.post("/api/v1/calls", json={"lead_id": lead.id, "ignore_window": True}, headers=auth())
    assert call.status_code == 409


def test_dnc_survives_lead_deletion_and_blocks_reimport(client, auth, lead_factory):
    lead = lead_factory(phone="+6281299990000")
    h = auth()
    client.post(f"/api/v1/leads/{lead.id}/do-not-contact", json={}, headers=h)
    assert client.delete(f"/api/v1/leads/{lead.id}", headers=h).status_code == 204
    r = client.post("/api/v1/leads", headers=h, json={"full_name": "Again", "phone_number": "081299990000",
                                                      "consent_status": "GRANTED", "consent_source": "form"})
    assert r.status_code == 201
    assert r.json()["contact_eligibility_status"] == "DO_NOT_CONTACT"


def test_lead_search_filter_sort_paginate(client, auth, lead_factory):
    for i, name in enumerate(["Budi Santoso", "Siti Aminah", "Budi Hartono"]):
        lead_factory(phone=f"+62812555000{i}", name=name)
    h = auth()
    r = client.get("/api/v1/leads", params={"q": "budi", "sort": "full_name"}, headers=h).json()
    assert r["total"] == 2 and [i["full_name"] for i in r["items"]] == ["Budi Hartono", "Budi Santoso"]
    r = client.get("/api/v1/leads", params={"q": "5550001"}, headers=h).json()
    assert r["total"] == 1 and r["items"][0]["full_name"] == "Siti Aminah"
    r = client.get("/api/v1/leads", params={"contact_eligibility_status": "ELIGIBLE", "page_size": 2}, headers=h).json()
    assert r["total"] == 3 and len(r["items"]) == 2


# ----------------------------------------------------------------------------- CSV
CSV = (
    "full_name,phone_number,language_preference,consent_status,consent_source,mortgage_bank,monthly_installment,notes\n"
    "Budi Santoso,081234567890,id,GRANTED,Web form 2026-11,BCA,4500000,\n"
    "Sarah Tan,+6281298765432,en,NONE,,,,\n"
    "Dup In File,0812-3456-7890,id,GRANTED,form,,,\n"         # duplicate of row 2 after normalization
    "No Source,081211112222,id,GRANTED,,,,\n"                 # GRANTED without documented source
    "Bad Phone,12ab,id,NONE,,,,\n"
    ",081233334444,id,NONE,,,,\n"                              # missing name
)


def test_csv_import_dedupes_and_validates(client, auth, db):
    h = auth()
    r = client.post("/api/v1/leads/import", headers=h, files={"file": ("leads.csv", CSV.encode(), "text/csv")})
    assert r.status_code == 200, r.text
    res = r.json()
    assert (res["created"], res["duplicates"], res["invalid"]) == (2, 1, 3)
    assert {e["row"] for e in res["errors"]} == {4, 5, 6, 7}
    budi = db.query(Lead).filter_by(phone_number="+6281234567890").one()
    assert budi.contact_eligibility_status == ContactEligibility.ELIGIBLE and budi.monthly_installment == 4_500_000
    assert db.query(ConsentRecord).filter_by(lead_id=budi.id).one().consent_source == "Web form 2026-11"
    sarah = db.query(Lead).filter_by(phone_number="+6281298765432").one()
    assert sarah.contact_eligibility_status == ContactEligibility.PENDING_CONSENT

    again = client.post("/api/v1/leads/import", headers=h, files={"file": ("leads.csv", CSV.encode(), "text/csv")}).json()
    assert again["created"] == 0 and again["duplicates"] >= 2


def test_csv_import_rejects_missing_columns(client, auth):
    r = client.post("/api/v1/leads/import", headers=auth(), files={"file": ("x.csv", b"name,phone\nA,0812\n", "text/csv")})
    assert r.status_code == 422


def test_csv_template_and_export(client, auth, lead_factory):
    lead_factory(phone="+6281234567001", name="Exported Lead")
    h = auth()
    tpl = client.get("/api/v1/leads/import-template", headers=h)
    assert tpl.status_code == 200 and tpl.text.startswith("full_name,phone_number")
    exp = client.get("/api/v1/leads/export", headers=h)
    assert exp.status_code == 200 and "text/csv" in exp.headers["content-type"]
    lines = exp.text.strip().splitlines()
    assert lines[0].startswith("id,full_name,phone_number") and "Exported Lead" in lines[1]
    assert "+6281234567001" in lines[1]
