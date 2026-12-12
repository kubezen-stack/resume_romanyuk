from functools import wraps

from flask import abort
from flask_login import current_user, login_required


VALID_ROLES = frozenset({"student", "teacher", "admin"})


def role_required(*roles: str):
    invalid_roles = set(roles) - VALID_ROLES
    if not roles or invalid_roles:
        raise ValueError(f"Unknown or missing role(s): {sorted(invalid_roles)}")

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator
