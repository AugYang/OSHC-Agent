from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import HasRole
from .models import Policy
from .services import active, eligibility


class PolicySerializer(serializers.ModelSerializer):
    simulated = serializers.BooleanField(default=True, read_only=True)
    plan = serializers.CharField(source="insurance_plan.name")
    rule_key = serializers.CharField(source="insurance_plan.rule_key")
    active = serializers.SerializerMethodField()

    def get_active(self, obj) -> bool:
        return active(obj, timezone.localdate())

    class Meta:
        model = Policy
        fields = ("id", "simulated", "plan", "rule_key", "policy_number",
                  "start_date", "end_date", "status", "active")


class VisitQuery(serializers.Serializer):
    date = serializers.DateField(default=timezone.localdate)
    treatment_type = serializers.CharField(default="GP", max_length=80)
    referral = serializers.BooleanField(default=False)

    def validate_treatment_type(self, value):
        return "GP" if value.lower() == "gp" else value.lower()


class Eligibility(serializers.Serializer):
    simulated = serializers.BooleanField()
    date = serializers.DateField()
    treatment_type = serializers.CharField()
    active = serializers.BooleanField()
    covered = serializers.BooleanField()
    eligible = serializers.BooleanField()
    reason = serializers.CharField(required=False)
    waiting_until = serializers.DateField(required=False)
    waiting_complete = serializers.BooleanField(required=False)
    referral_required = serializers.BooleanField(required=False)
    remaining = serializers.DecimalField(10, 2, required=False)
    period_limit = serializers.DecimalField(10, 2, required=False)
    visit_limit = serializers.DecimalField(10, 2, required=False)
    percent = serializers.IntegerField(required=False)


class Policies(viewsets.ReadOnlyModelViewSet):
    permission_classes = [HasRole]
    allowed_roles = ("patient",)
    serializer_class = PolicySerializer
    queryset = Policy.objects.select_related("insurance_plan").order_by("-start_date")

    def get_queryset(self):
        return self.queryset.filter(user_id=self.request.user.pk)

    @extend_schema(responses=Eligibility(many=True))
    @action(detail=True)
    def coverage(self, request, pk):
        policy = self.get_object()
        kinds = {"GP", "specialist", "dental_cleaning", "otc"}
        kinds.update(policy.insurance_plan.benefits.values_list("treatment_type", flat=True))
        rows = [eligibility(policy, timezone.localdate(), kind) for kind in sorted(kinds)]
        return Response(Eligibility(rows, many=True).data)

    @extend_schema(parameters=[VisitQuery], responses=Eligibility)
    @action(detail=True)
    def eligibility(self, request, pk):
        query = VisitQuery(data=request.query_params.dict())
        query.is_valid(raise_exception=True)
        return Response(Eligibility(eligibility(self.get_object(), **query.validated_data)).data)
