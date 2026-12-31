def can_update(user_id, owner_id, assignee_id):
    """Called only after resolving the task through the user's memberships."""
    return user_id in (owner_id, assignee_id)


def status_change(current, requested):
    if requested not in ("open", "active", "done"):
        raise ValueError("Unknown status")
    if current == requested:
        return ""
    return f"{current} → {requested}"
