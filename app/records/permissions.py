def _active(user):
    return bool(user and user.is_authenticated and user.is_active)


def is_developer(user):
    return _active(user) and user.role == "developer"


def can_manage_users(user):
    return _active(user) and user.role in {"developer", "admin"}


def can_edit_parcel(user, parcel):
    return _active(user) and (is_developer(user) or parcel.owner_id == user.pk)
