"""credence tool schemas."""

CREDENCE_STATUS = {
    "type": "object",
    "properties": {},
    "required": [],
    "description": (
        "Show every identity Hermes knows, its trust level "
        "(Stranger < Acquaintance < Verified < Owner), strike counts, and the "
        "caller's own level."
    ),
}

CREDENCE_PROMOTE = {
    "type": "object",
    "properties": {
        "user_key": {
            "type": "string",
            "description": "Platform identity key, e.g. 'telegram:12345678'. "
                           "Run credence_status to see known keys.",
        },
        "level": {
            "type": "integer",
            "description": "Target level: 0 Stranger, 1 Acquaintance, 2 Verified. "
                           "3 (Owner) is configuration-only and cannot be granted.",
        },
    },
    "required": ["user_key", "level"],
    "description": "Raise a platform user's trust level. Owner only.",
}

CREDENCE_DEMOTE = {
    "type": "object",
    "properties": {
        "user_key": {
            "type": "string",
            "description": "Platform identity key to drop back to Stranger.",
        },
    },
    "required": ["user_key"],
    "description": "Drop a platform user back to Stranger. Owner only.",
}
