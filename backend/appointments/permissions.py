from rest_framework.permissions import BasePermission

from accounts.permissions import role_of


def visible_to(queryset, user):
    role = role_of(user)
    if role == "patient":
        return queryset.filter(patient_id=user.pk)
    if role == "doctor":
        return queryset.filter(schedule__doctor__user_id=user.pk)
    if role == "admin" and (user.is_staff or user.is_superuser):
        return queryset
    return queryset.none()


class VisitPermission(BasePermission):
    actions = {
        "patient": {"list", "retrieve", "create", "cancel", "reschedule"},
        "doctor": {"list", "retrieve", "accept", "cancel", "complete"},
        "admin": {"list", "retrieve", "accept", "cancel", "complete", "reschedule"},
    }

    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated or not user.is_active:
            return False
        role = role_of(user)
        if role == "admin" and not (user.is_staff or user.is_superuser):
            return False
        return view.action in self.actions.get(role, ())
