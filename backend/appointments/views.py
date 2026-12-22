from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from clinics.models import Clinic
from doctors.models import DoctorProfile
from schedules.models import Schedule
from . import search, serializers, services
from .models import Appointment
from .permissions import VisitPermission, visible_to


class Pages(PageNumberPagination):
    page_size = 50


class Directory(mixins.ListModelMixin, viewsets.GenericViewSet):
    pagination_class = Pages

    def params(self):
        query = serializers.SearchSerializer(data=self.request.query_params.dict(),
                                             context={"nearby": self.action == "nearby"})
        query.is_valid(raise_exception=True)
        return query.validated_data


search_schema = extend_schema(parameters=[serializers.SearchSerializer])


@extend_schema_view(list=search_schema)
class Clinics(Directory):
    serializer_class = serializers.ClinicSerializer
    queryset = Clinic.objects.none()

    def get_queryset(self):
        return search.clinic_results(self.params())

    @extend_schema(parameters=[serializers.SearchSerializer], responses=serializers.ClinicSerializer(many=True),
                   description="Requires latitude and longitude. Default radius 10 km.")
    @action(detail=False)
    def nearby(self, request):
        return self.list(request)


@extend_schema_view(list=search_schema)
class Doctors(Directory, mixins.RetrieveModelMixin):
    lookup_value_regex = "[0-9]{1,19}"
    serializer_class = serializers.DoctorSerializer
    queryset = DoctorProfile.objects.none()

    def get_queryset(self):
        params = self.params()
        rows = search.matching(search.doctors(params), params)
        return search.nearby(rows, params, "clinic__").select_related("user")


class Schedules(viewsets.GenericViewSet):
    serializer_class = serializers.SlotSerializer
    queryset = Schedule.objects.none()
    pagination_class = Pages

    @extend_schema(parameters=[serializers.SearchSerializer], responses=serializers.SlotSerializer(many=True))
    @action(detail=False)
    def available(self, request):
        query = serializers.SearchSerializer(data=request.query_params.dict())
        query.is_valid(raise_exception=True)
        params = query.validated_data
        rows = search.slots(params).filter(doctor__in=search.doctors(params))
        rows = rows.select_related("room", "doctor__user", "doctor__clinic").order_by("date", "start_time", "pk")
        return self.get_paginated_response(self.get_serializer(self.paginate_queryset(rows), many=True).data)


def command_schema(body, success=200):
    return extend_schema(
        request=body,
        parameters=[OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True)],
        responses={success: serializers.ReceiptSerializer, 400: dict, 401: dict, 403: dict,
                   404: dict, 409: dict},
    )


class Visits(viewsets.ReadOnlyModelViewSet):
    lookup_value_regex = "[0-9]{1,19}"
    serializer_class = serializers.VisitSerializer
    permission_classes = [VisitPermission]
    pagination_class = Pages
    queryset = Appointment.objects.select_related("schedule__room", "schedule__doctor__user", "schedule__doctor__clinic").order_by("-created_at", "-pk")

    def get_queryset(self):
        return visible_to(self.queryset, self.request.user)

    def submit(self, body, pk=None):
        form = body(data=self.request.data)
        form.is_valid(raise_exception=True)
        result = services.execute(self.request.user, self.action, int(pk) if pk else None,
                                  form.validated_data, self.request.headers.get("Idempotency-Key"))
        return Response(result, status=201 if pk is None else 200)

    @command_schema(serializers.BookRequest, 201)
    def create(self, request):
        return self.submit(serializers.BookRequest)

    @command_schema(serializers.Confirmation)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk):
        return self.submit(serializers.Confirmation, pk)

    @command_schema(serializers.MoveRequest)
    @action(detail=True, methods=["post"])
    def reschedule(self, request, pk):
        return self.submit(serializers.MoveRequest, pk)

    @command_schema(serializers.Confirmation)
    @action(detail=True, methods=["post"])
    def accept(self, request, pk):
        return self.submit(serializers.Confirmation, pk)

    @command_schema(serializers.Confirmation)
    @action(detail=True, methods=["post"])
    def complete(self, request, pk):
        return self.submit(serializers.Confirmation, pk)
