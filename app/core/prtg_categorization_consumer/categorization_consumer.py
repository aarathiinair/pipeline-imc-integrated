from app.core.prtg_categorization_consumer.prtg_email_parser import parse_prtg_email_body
from app.core.prtg_categorization_consumer.categorization_business_logic import categorize


def process_message(email):
    """
    RabbitMQ consumer entry point
    """
    parsed_body = parse_prtg_email_body(email.body)

    print("---- Parsed email body ----")
    for k, v in parsed_body.items():
        print(f"{k}: {v}")
    print("---------------------")

    # Placeholder: DB/Jira dedup logic will go here
    open_ticket_exists = False

    result = categorize(
        email=email,
        parsed_body=parsed_body,
        open_ticket_exists=open_ticket_exists
    )

    print("\n================ FINAL JSON SENT TO QUEUE ================")
    print(result)

    if result.get("jira"):
        print("\n================ AI DESCRIPTION ================")
        print(result["jira"]["description"])
        print("================================================\n")

    return result
