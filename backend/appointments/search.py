from django.db.models import Exists, F, FloatField, OuterRef, Q
from django.db.models.functions import ASin, Cast, Cos, Least, Radians, Sin, Sqrt
from django.utils import timezone

from clinics.models import Clinic, ClinicInsurance
from doctors.models import DoctorProfile
from schedules.models import Schedule


def nearby(rows, params, prefix=""):
    if "latitude" not in params:
        return rows.order_by("pk")
    lat = Cast(prefix + "latitude", FloatField())
    lon = Cast(prefix + "longitude", FloatField())
    origin = params["latitude"]
    a = (Sin(Radians(lat - origin) / 2) ** 2.0
         + Cos(Radians(origin)) * Cos(Radians(lat))
         * Sin(Radians(lon - params["longitude"]) / 2) ** 2.0)
    distance = 12742.0 * ASin(Sqrt(Least(1.0, a)))
    return rows.annotate(distance_km=distance).filter(
        distance_km__lte=params["radius_km"]
    ).order_by("distance_km", "pk")


def slots(params):
    now = timezone.localtime()
    rows = Schedule.objects.filter(
        Q(date__gt=now.date()) | Q(date=now.date(), start_time__gt=now.time()),
        is_available=True, room__clinic_id=F("doctor__clinic_id"),
    ).exclude(appointment__occupied=True)
    if "schedule_id" in params:
        rows = rows.filter(pk=params["schedule_id"])
    for key, lookup in (("date", "date"), ("start_time", "start_time__gte"),
                        ("end_time", "end_time__lte")):
        if key in params:
            rows = rows.filter(**{lookup: params[key]})
    return rows


def clinics(params):
    rows = Clinic.objects.filter(is_active=True)
    if "clinic_id" in params:
        rows = rows.filter(pk=params["clinic_id"])
    if "insurance_plan" in params or "direct_billing" in params:
        links = ClinicInsurance.objects.filter(clinic_id=OuterRef("pk"), is_active=True)
        if "insurance_plan" in params:
            links = links.filter(insurance_plan__rule_key=params["insurance_plan"])
        if "direct_billing" in params:
            links = links.filter(direct_billing=params["direct_billing"])
        rows = rows.filter(Exists(links))
    return nearby(rows, params)


def doctors(params):
    rows = DoctorProfile.objects.filter(
        clinic_id__in=clinics(params).values("pk"), is_available=True,
        user__role="doctor", user__is_active=True,
    )
    if "doctor_id" in params:
        rows = rows.filter(pk=params["doctor_id"])
    if "specialization" in params:
        rows = rows.filter(specialization__iexact=params["specialization"])
    if "language" in params:
        rows = rows.filter(languages__contains=[params["language"]])
    return rows


def matching(rows, params):
    if params.keys() & {"date", "start_time", "end_time", "available"}:
        free = Exists(slots(params).filter(doctor_id=OuterRef("pk")))
        rows = rows.filter(free if params.get("available", True) else ~free)
    return rows


def clinic_results(params):
    rows = clinics(params)
    if params.keys() & {"specialization", "language", "doctor_id", "date", "start_time",
                        "end_time", "available"}:
        eligible = doctors(params).filter(clinic_id=OuterRef("pk"))
        free = matching(eligible, {**params, "available": True})
        if params.get("available") is False:
            return rows.filter(Exists(eligible), ~Exists(free))
        if params.keys() & {"date", "start_time", "end_time", "available"}:
            eligible = free
        rows = rows.filter(Exists(eligible))
    return rows
