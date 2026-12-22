from rest_framework.permissions import BasePermission


def role_of(user):
    if user.is_superuser:
        return "admin"
    return getattr(getattr(user, "user", None), "role", None)


class HasRole(BasePermission):
    def has_permission(self, request, view):
        return (request.user.is_authenticated and request.user.is_active
                and role_of(request.user) in getattr(view, "allowed_roles", ()))
