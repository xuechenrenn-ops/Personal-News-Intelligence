from datetime import datetime


def parse_dispatch_slot(beijing_date, edition, scheduled_beijing, acceptance_id=""):
    slot_times = {"morning": "06:30:00", "evening": "19:30:00"}
    if edition not in slot_times:
        raise ValueError("Invalid dispatch edition")
    if acceptance_id:
        if not acceptance_id.startswith(f"acceptance-{beijing_date.replace('-', '')}-{edition}-"):
            raise ValueError("Invalid acceptance identity")
        expected = scheduled_beijing
    else:
        expected = f"{beijing_date}T{slot_times[edition]}+08:00"
    if scheduled_beijing != expected:
        raise ValueError("Dispatch time does not match its Beijing date and edition")
    nominal = datetime.fromisoformat(expected)
    if (nominal.isoformat() != expected or nominal.date().isoformat() != beijing_date
            or nominal.utcoffset().total_seconds() != 8 * 3600):
        raise ValueError("Dispatch slot requires an ISO Beijing date and time")
    return nominal
