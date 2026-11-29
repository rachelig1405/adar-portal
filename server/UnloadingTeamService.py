"""Helper for the existing Containers.py module; NOT a new FastAPI router/model.

Airtable configuration required:
- AIRTABLE_UNLOADING_TEAM_TABLE points to 'צוות פריקה'
- In that table: 'סוג עובד' (פנימי/חיצוני), 'עובד חברה' (link to Employees),
  'שם עובד חיצוני' (text), 'חברה' (link to Suppliers),
  'שם לתצוגה' (formula primary field, optional for this service).
- In Containers: 'מלגזן', 'עוזר מלגזן', 'מזין משטחים במיקום'
  are MULTIPLE link-to-record fields pointing to 'צוות פריקה'.
"""
import json
from fastapi import HTTPException

ROLE_FIELDS = {
    "forklift_operator": "מלגזן",
    "assistant_forklift_operator": "עוזר מלגזן",
    "pallet_location_worker": "מזין משטחים במיקום",
}
TEAM_TABLE = "AIRTABLE_UNLOADING_TEAM_TABLE"


def _rec_id(value):
    return isinstance(value, str) and value.startswith("rec") and len(value) >= 10


def parse_team(raw_json):
    """Validate the 3 role arrays before side effects (file upload or Airtable writes)."""
    try:
        payload = json.loads(raw_json)
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, "מבנה חלוקת הצוות אינו תקין") from exc
    if not isinstance(payload, dict):
        raise HTTPException(422, "חלוקת צוות חייבת להיות אובייקט")
    normalized = {}
    for key, title in ROLE_FIELDS.items():
        role = payload.get(key, {})
        if not isinstance(role, dict):
            raise HTTPException(422, f"הרכב צוות לא תקין: {title}")
        internal, external = role.get("internal", []), role.get("external", [])
        if not isinstance(internal, list) or not isinstance(external, list):
            raise HTTPException(422, f"הרכב צוות לא תקין: {title}")
       
        if len(internal) + len(external) > 30 or len(internal) != len(set(str(x) for x in internal)):
            raise HTTPException(422, f"כמות/כפילויות עובדים לא תקינות: {title}")
        if not all(_rec_id(x) for x in internal):
            raise HTTPException(422, f"מזהי עובדי חברה לא תקינים: {title}")
        clean_external = []
        seen = set()
        for person in external:
            if not isinstance(person, dict):
                raise HTTPException(422, f"פרטי עובד חיצוני לא תקינים: {title}")
            name = person.get("name", "")
            company_id = person.get("company_id", "")
            if not isinstance(name, str) or not name.strip() or len(name.strip()) > 150 or not _rec_id(company_id):
                raise HTTPException(422, f"שם/חברה חסרים או לא תקינים: {title}")
            k = (name.strip().casefold(), company_id)
            if k in seen:
                raise HTTPException(422, f"עובד חיצוני כפול: {title}")
            seen.add(k)
            clean_external.append({"name": name.strip(), "company_id": company_id})
        normalized[key] = {"internal": internal, "external": clean_external}
    return normalized


def resolve_team(normalized, api, records):
    """Resolve/create team table records and return {Airtable container field: [team rec IDs]}.
    Call only after validating container status/photo and with an authorized user.
    """
    workers = records("AIRTABLE_WORKERS_TABLE", fields=["שם", "תפקיד", "פעיל"])
    valid_worker_ids = {
        r["id"] for r in workers
        if r.get("fields", {}).get("פעיל") is True
        and str(r.get("fields", {}).get("תפקיד") or "").strip().lower() == "warehouse"
    }
    selected_worker_ids = {
        wid for role in normalized.values() for wid in role["internal"]
    }
    if not selected_worker_ids.issubset(valid_worker_ids):
        raise HTTPException(422, "נבחר עובד חברה שאינו פעיל או אינו בתפקיד warehouse")

    companies = records("AIRTABLE_SUPPLIERS_TABLE")
    company_ids = {r["id"] for r in companies}
    selected_company_ids = {
        p["company_id"] for role in normalized.values() for p in role["external"]
    }
    if not selected_company_ids.issubset(company_ids):
        raise HTTPException(422, "נבחרה חברה שאינה קיימת בטבלת ספקים")

    team_records = records(TEAM_TABLE)
    internal_index = {}
    external_index = {}
    for r in team_records:
        f = r.get("fields", {})
        kind = str(f.get("סוג עובד") or "").strip()
        if kind == "פנימי":
            for worker_id in (f.get("עובד חברה") or []):
                internal_index.setdefault(worker_id, r["id"])
        elif kind == "חיצוני":
            name = str(f.get("שם עובד חיצוני") or "").strip().casefold()
            for company_id in (f.get("חברה") or []):
                external_index.setdefault((name, company_id), r["id"])

    result = {}
    for role_key, airtable_field in ROLE_FIELDS.items():
        role = normalized[role_key]
        ids = []
        
        for worker_id in role["internal"]:
            team_id = internal_index.get(worker_id)

            print(
                "TEAM INTERNAL:",
                "ROLE:", role_key,
                "WORKER:", worker_id,
                "EXISTING:", team_id,
                flush=True
            )

            if not team_id:
                created = api(
                    "POST",
                    TEAM_TABLE,
                    payload={
                        "fields": {
                            "סוג עובד": "פנימי",
                            "עובד חברה": [worker_id]
                        }
                    }
                )

                team_id = created["id"]
                internal_index[worker_id] = team_id

            ids.append(team_id)

        for p in role["external"]:
            k = (p["name"].casefold(), p["company_id"])
            team_id = external_index.get(k)
            if not team_id:
                created = api("POST", TEAM_TABLE, payload={"fields": {
                    "סוג עובד": "חיצוני",
                    "שם עובד חיצוני": p["name"],
                    "חברה": [p["company_id"]],
                }})
                team_id = created["id"]
                external_index[k] = team_id
            ids.append(team_id)
        result[airtable_field] = ids
    return result