from app.config import settings
from app.core.prtg_categorization_consumer.ai_enrichment import generate_ai_description

def get_alert_type(parsed_body: dict) -> str:
    status = parsed_body.get("status", "").lower()

    if "down ended" in status or "now: up" in status:
        return "RECOVERY"

    if status == "down":
        return "DOWN"

    return "OTHER"

def is_single_line_alert(raw_body: str) -> bool:

    if not isinstance(raw_body, str):
        return False
    
    lines = [
        line.strip()
        for line in raw_body.splitlines()
        if line.strip()
    ]

    return (
        len(lines) == 1
        and "location is not available" in lines[0].lower()
    )


def determine_priority(parsed_body: dict, raw_body: str) -> str:

    if is_single_line_alert(raw_body):
        return "Highest"
    
    stars = parsed_body.get("priority", "").count("*")

    if stars <= 2:
        return "Low"
    elif stars <= 4:
        return "Medium"
    elif stars == 5:
        return "High"
    else:
        return "Medium"


def build_error_signature(parsed_body: dict) -> str:
    device = parsed_body.get("device", "").strip().lower()
    sensor = parsed_body.get("sensor", "").strip().lower()

    return f"{device}::{sensor}"


def categorize(email, parsed_body: dict, open_ticket_exists: bool) -> dict:

    error_signature = build_error_signature(parsed_body)
    status = parsed_body.get("status", "").lower()

    # ------------------------------------------------
    # SINGLE LINE ALERT (location unavailable)
    # ------------------------------------------------
    if is_single_line_alert(email.body):

        if open_ticket_exists:
            return {"action": "IGNORE"}

        print("🤖 Generating AI summary...")
        ai_text = generate_ai_description(parsed_body)
        print("✅ AI summary generated")

        email_data = {
            "source": settings.SOURCE_NAME,
            "subject": email.subject,
            "body": f"\n------RAW ALERT------\n{email.body}\n\n{ai_text}",
            "priority": "High",   # always highest
            "resource_name": error_signature, # device + sensor
            "timestamp": parsed_body.get("state since", ""),
            "sender": "Kshitiz.Zamindar@bitzerasia.com"
        }

        return {
            "action": "CREATE_TICKET",
            "payload": email_data
        }

    # ------------------------------------------------
    # DOWN ALERT
    # ------------------------------------------------
    if status == "down":

        if open_ticket_exists:
            return {"action": "IGNORE"}

        priority = determine_priority(parsed_body, email.body)

        print("🤖 Generating AI summary...")
        ai_text = generate_ai_description(parsed_body)
        print("✅ AI summary generated")

        email_data = {
            "source": settings.SOURCE_NAME,
            "subject": email.subject,
            "assigned_to": "Telecommunications Team",
            "body": f"\n------RAW ALERT------\n{email.body}\n\n{ai_text}",
            "priority": priority,
            "resource_name": error_signature, # device + sensor
            "timestamp": parsed_body.get("state since", ""),
            "sender": "Kshitiz.Zamindar@bitzerasia.com",
            "attachments": []
        }

        return {
            "action": "CREATE_TICKET",
            "payload": email_data
        }

    # ------------------------------------------------
    # RECOVERY → IGNORE
    # ------------------------------------------------
    if "down ended" in status or "now: up" in status:
        return {"action": "IGNORE"}

    return {"action": "NO_ACTION"}