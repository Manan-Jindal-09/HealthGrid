"""Safe LIKE/ILIKE patterns for user-typed search text (Part 11, B-53).

Values are always bound parameters, so this is not about SQL injection: it stops ``%`` and
``_`` typed by a user from acting as wildcards (``q=%`` used to match every row). Use with
``column.ilike(pattern, escape=LIKE_ESCAPE)``.
"""

LIKE_ESCAPE = "\\"


def escape_like(text: str) -> str:
    """Escape the LIKE metacharacters in ``text`` so it matches literally."""
    return (
        text.replace(LIKE_ESCAPE, LIKE_ESCAPE * 2)
        .replace("%", f"{LIKE_ESCAPE}%")
        .replace("_", f"{LIKE_ESCAPE}_")
    )


def contains(text: str) -> str:
    """Pattern matching values that contain ``text`` (stripped) literally."""
    return f"%{escape_like(text.strip())}%"


def exact(text: str) -> str:
    """Pattern matching values equal to ``text`` (stripped), case-insensitively."""
    return escape_like(text.strip())
