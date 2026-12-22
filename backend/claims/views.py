from decimal import Decimal

from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from accounts.permissions import role_of
from . import services
from .models import Claim, ClaimEvent


class ClaimAccess(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated or not user.is_active:
            return False
        if view.action == "review":
            return role_of(user) == "admin" and (user.is_superuser or user.is_staff)
        return role_of(user) == "patient"


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClaimEvent
        fields = ("status", "occurred_at")


class ClaimSerializer(serializers.ModelSerializer):
    simulated = serializers.BooleanField(default=True, read_only=True)
    history = EventSerializer(many=True, read_only=True)

    class Meta:
        model = Claim
        fields = ("id", "simulated", "claim_number", "policy", "treatment_type", "treatment_date",
                  "claim_amount", "approved_amount", "submitted_at", "updated_at", "status", "history")


class Confirmed(serializers.Serializer):
    confirm = serializers.BooleanField()

    def validate(self, attrs):
        if not attrs.pop("confirm"):
            raise serializers.ValidationError("Explicit confirmation required.")
        if self.initial_data.keys() - self.fields.keys():
            raise serializers.ValidationError("Unexpected fields.")
        return attrs


class Submission(Confirmed):
    policy_id = serializers.IntegerField(min_value=1)
    invoice_reference = serializers.CharField(max_length=64)
    treatment_type = serializers.ChoiceField(choices=["GP", "specialist"])
    treatment_date = serializers.DateField()
    referral = serializers.BooleanField(default=False)
    paid_in_full = serializers.BooleanField()
    claim_amount = serializers.DecimalField(10, 2, min_value=Decimal("0.01"))

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if not attrs.pop("paid_in_full") or attrs["treatment_date"] > timezone.localdate():
            raise serializers.ValidationError("Requires past or current fully paid consultation.")
        return attrs


class Review(Confirmed):
    decision = serializers.ChoiceField(choices=["approved", "rejected"])
    approved_amount = serializers.DecimalField(10, 2, min_value=Decimal(0), required=False)


@extend_schema_view(list=extend_schema(parameters=[OpenApiParameter("claim_number", str)]))
class Claims(viewsets.ReadOnlyModelViewSet):
    permission_classes = [ClaimAccess]
    serializer_class = ClaimSerializer
    queryset = Claim.objects.prefetch_related("history").order_by("-submitted_at")
    lookup_value_regex = "[0-9]{1,19}"

    def get_queryset(self):
        rows = self.queryset.filter(policy__user_id=self.request.user.pk)
        if "claim_number" in self.request.query_params:
            rows = rows.filter(claim_number=self.request.query_params["claim_number"].strip().upper())
        return rows

    @extend_schema(request=Submission, responses={201: ClaimSerializer})
    def create(self, request):
        form = Submission(data=request.data)
        form.is_valid(raise_exception=True)
        claim = services.submit(request.user, **form.validated_data)
        return Response(ClaimSerializer(claim).data, status=201)

    @action(detail=True)
    def status(self, request, pk):
        return self.retrieve(request, pk)

    @extend_schema(request=Review, responses=EventSerializer)
    @action(detail=True, methods=["post"])
    def review(self, request, pk):
        form = Review(data=request.data)
        form.is_valid(raise_exception=True)
        claim = services.review(request.user, pk, **form.validated_data)
        return Response({"simulated": True, "status": claim.status, "occurred_at": claim.updated_at})
