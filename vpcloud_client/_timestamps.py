import datetime


def rfc3339(value: datetime.datetime, field: str = "Request datetimes") -> str:
    if value.utcoffset() is None:
        raise ValueError(
            f"{field} must be timezone-aware; use datetime.datetime.now(datetime.timezone.utc)"
        )
    return value.astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
