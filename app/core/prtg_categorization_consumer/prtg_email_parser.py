def parse_prtg_email_body(body: str) -> dict:
    parsed = {}

    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue

        # if line.lower().startswith("history"):
        #     break

        if ":" in line:
            key, value = line.split(":", 1)
            parsed[key.strip().lower()] = value.strip()

    return parsed