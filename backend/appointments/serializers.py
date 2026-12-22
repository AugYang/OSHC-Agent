import math

from rest_framework import serializers

from clinics.models import Clinic
from doctors.models import DoctorProfile
from schedules.models import Schedule
from .models import Appointment
from .services import billing


class SearchSerializer(serializers.Serializer):
    latitude = serializers.FloatField(min_value=-90, max_value=90, required=False)
    longitude = serializers.FloatField(min_value=-180, max_value=180, required=False)
    radius_km = serializers.FloatField(min_value=0.001, max_value=20000, required=False)
    specialization = serializers.CharField(required=False)
    language = serializers.CharField(required=False)
    insurance_plan = serializers.SlugField(required=False, help_text="OSHC rule_key, e.g. plus")
    direct_billing = serializers.BooleanField(required=False)
    date = serializers.DateField(required=False)
    start_time = serializers.TimeField(required=False)
    end_time = serializers.TimeField(required=False)
    available = serializers.BooleanField(required=False)
    schedule_id = serializers.IntegerField(min_value=1, required=False)
    doctor_id = serializers.IntegerField(min_value=1, required=False)
    clinic_id = serializers.IntegerField(min_value=1, required=False)

    def validate(self, data):

        coords = {"latitude", "longitude"}
        if self.context.get("nearby") or data.keys() & (coords | {"radius_km"}):
            if not coords <= data.keys():
                raise serializers.ValidationError("Both coordinates are required.")
            data.setdefault("radius_km", 10)
        if any(isinstance(v, float) and not math.isfinite(v) for v in data.values()):
            raise serializers.ValidationError("Invalid coordinate or radius.")
        if "start_time" in data and "end_time" in data and data["start_time"] >= data["end_time"]:
            raise serializers.ValidationError("Invalid time range.")
        return data


class ClinicSerializer(serializers.ModelSerializer):
    distance_km = serializers.FloatField(read_only=True, required=False)

    class Meta:
        model = Clinic
        exclude = ("demo_key",)


class DoctorSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username")
    distance_km = serializers.FloatField(read_only=True, required=False)

    class Meta:
        model = DoctorProfile
        exclude = ("demo_key", "user")


class SlotSerializer(serializers.ModelSerializer):
    clinic_id = serializers.IntegerField(source="doctor.clinic_id")
    clinic_name = serializers.CharField(source="doctor.clinic.name")
    doctor_name = serializers.SerializerMethodField()
    specialization = serializers.CharField(source="doctor.specialization")
    consultation_fee = serializers.DecimalField(source="doctor.consultation_fee", max_digits=8, decimal_places=2)
    direct_billing = serializers.SerializerMethodField()

    def get_doctor_name(self, obj) -> str:
        user = obj.doctor.user
        if user.get_full_name():
            return user.get_full_name()
        if user.username.startswith("demo_doctor_"):
            return "Dr. Demo " + user.username.removeprefix("demo_doctor_")
        return user.username

    def get_direct_billing(self, obj) -> bool | None:
        request = self.context.get("request")
        if request is None:
            return None
        cache = self.context.setdefault("billing_by_day", {})
        key = (obj.doctor.clinic_id, obj.date)
        if key not in cache:
            cache[key] = billing(request.user.pk, obj)["direct_billing"]
        return cache[key]

    room_number = serializers.CharField(source="room.number")

    class Meta:
        model = Schedule
        fields = ("id", "doctor", "date", "start_time", "end_time", "room_number", "doctor_name", "clinic_name",
                  "clinic_id", "specialization", "consultation_fee", "direct_billing")


class VisitSerializer(serializers.ModelSerializer):
    schedule = SlotSerializer()

    class Meta:
        model = Appointment
        fields = ("id", "schedule", "status", "symptoms", "notes", "created_at", "updated_at")


class Confirmation(serializers.Serializer):
    expected_updated_at = serializers.DateTimeField(required=False)
    confirm = serializers.BooleanField(help_text="Explicit user confirmation required.")

    def validate_confirm(self, value):
        if not value:
            raise serializers.ValidationError("Confirmation required.")
        return value


class MoveRequest(Confirmation):
    schedule_id = serializers.IntegerField(min_value=1, max_value=2**63-1)


class BookRequest(MoveRequest):
    symptoms = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class ReceiptSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    schedule_id = serializers.IntegerField()
    status = serializers.ChoiceField(choices=Appointment.Status)
    direct_billing = serializers.BooleanField(required=False)
    warning = serializers.CharField(required=False)
