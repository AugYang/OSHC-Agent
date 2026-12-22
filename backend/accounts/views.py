from django.contrib.auth import get_user_model
from rest_framework import serializers
from rest_framework.generics import RetrieveAPIView
from accounts.permissions import HasRole, role_of


class AccountSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    def get_role(self, obj) -> str | None:
        return role_of(obj)

    class Meta:
        model = get_user_model()
        fields = ("id", "username", "role")


class CurrentAccountView(RetrieveAPIView):
    permission_classes = [HasRole]
    allowed_roles = ("patient", "doctor", "admin", None)
    serializer_class = AccountSerializer

    def get_object(self):
        return self.request.user
