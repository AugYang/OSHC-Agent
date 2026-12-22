from django.apps import apps
from claims.demo_v1 import install_demo_rules
import os
from datetime import time, timedelta
from decimal import Decimal
from random import Random

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from appointments.models import Appointment
from claims.models import Claim
from clinics.models import Clinic, ClinicInsurance
from doctors.models import DoctorProfile
from insurance.models import InsurancePlan, Policy
from schedules.models import Room, Schedule

AREAS = [
    ("Sydney", "2000", "-33.870", "151.207"),
    ("Newtown", "2042", "-33.897", "151.180"),
    ("Chatswood", "2067", "-33.797", "151.182"),
    ("Parramatta", "2150", "-33.815", "151.002"),
    ("Randwick", "2031", "-33.914", "151.240"),
]


def demo(model, key, **fields):
    obj, _ = model.objects.get_or_create(demo_key=f"DEMO-{key}", defaults=fields)
    return obj


def account(role, index, password):
    name = f"demo_{role}_{index:03}"
    key = f"DEMO-{name}"
    user = User.objects.filter(demo_key=key).first()
    if user:
        return user
    user = User(username=name, role=role, demo_key=key, email=f"{name}@example.invalid")
    if index == 1:
        user.set_password(password)
    else:
        user.set_unusable_password()
    user.save()
    return user


def populate_slots(doctors, today):
    existing = set(Schedule.objects.filter(
        date__range=(today + timedelta(days=1), today + timedelta(days=30)),
        demo_key__startswith="DEMO-slot-",
    ).values_list("demo_key", flat=True))
    rows = []
    for index, doctor, room in doctors:
        for offset in range(1, 31):
            day = today + timedelta(days=offset)
            if day.weekday() >= 5 or day.weekday() == index % 5:
                continue
            rng = Random(f"42-{index}-{day}")
            morning = range(rng.choice([16, 17, 18]), 24)
            afternoon = range(26, rng.choice([32, 33, 34]))
            for half in [*morning, *afternoon]:
                key = f"DEMO-slot-{index}-{day}-{half}"
                if key in existing:
                    continue
                rows.append(Schedule(
                    demo_key=key, doctor=doctor, room=room, date=day,
                    start_time=time(half // 2, half % 2 * 30),
                    end_time=time((half + 1) // 2, (half + 1) % 2 * 30),
                ))
    Schedule.objects.bulk_create(rows, batch_size=500)
    return len(rows)


class Command(BaseCommand):
    help = "Add simulated OSHC records without clearing or resetting existing data."

    @transaction.atomic
    def handle(self, **options):
        password = os.getenv("DEMO_PASSWORD")
        if not password or len(password) < 16:
            raise CommandError("Set DEMO_PASSWORD in backend/.env (at least 16 characters)")
        today = timezone.localdate()
        rng = Random(42)
        plans = [demo(InsurancePlan, key, name=f"DEMO OSHC {key.title()}",
                      coverage_type="OSHC", rule_key=key) for key in ("essential", "plus")]
        doctors = []
        for i in range(20):
            suburb, postcode, lat, lon = AREAS[i % len(AREAS)]
            delta = Decimal(i // 5) / 1000
            clinic = demo(
                Clinic, f"clinic-{i}", name=f"DEMO Sydney Clinic {i+1:02}",
                address=f"{i+1} SIMULATED Street", suburb=suburb, postcode=postcode,
                latitude=Decimal(lat) + delta, longitude=Decimal(lon) + delta,
                phone=f"DEMO-02-{i:04}", opening_hours={"Mon-Fri": ["08:00-12:00", "13:00-17:00"]},
            )
            for j, plan in enumerate(plans):
                demo(ClinicInsurance, f"link-{i}-{j}", clinic=clinic, insurance_plan=plan,
                     direct_billing=(i+j) % 2 == 0, is_active=(i+j) % 5 != 0)
            for j, specialty in enumerate(["GP", "GP", "GP", "Dermatology", "Cardiology"]):
                index = i * 5 + j + 1
                doctor = demo(
                    DoctorProfile, f"doctor-{index}", user=account("doctor", index, password),
                    clinic=clinic, specialization=specialty, qualification="DEMO MBBS",
                    experience_years=rng.randint(2, 30), consultation_fee=Decimal(rng.randrange(70, 200)),
                    languages=["English", rng.choice(["Mandarin", "Hindi", "Arabic"])],
                )
                room = demo(Room, f"room-{index}", clinic=clinic, number=str(101+j))
                doctors.append((index, doctor, room))
        added = populate_slots(doctors, today)
        for i in range(1, 51):
            patient = account("patient", i, password)
            policy = demo(
                Policy, f"policy-{i}", policy_number=f"DEMO-P{i:04}", user=patient,
                insurance_plan=plans[i % 2], start_date=today-timedelta(days=60),
                end_date=today+timedelta(days=305), status="active",
            )
            status = ["submitted", "approved", "rejected"][i % 3]
            demo(Claim, f"claim-{i}", claim_number=f"DEMO-C{i:04}", policy=policy,
                 treatment_type="GP", claim_amount=Decimal("90.00"), status=status,
                 approved_amount={"submitted": None, "approved": Decimal(65 if i % 2 else 60), "rejected": Decimal(0)}[status])
            key = f"DEMO-visit-{i}"
            if Appointment.objects.filter(demo_key=key).exists():
                continue
            slot = Schedule.objects.filter(
                doctor=doctors[i-1][1], date__gt=today, is_available=True,
                demo_key__startswith="DEMO-slot-",
            ).exclude(appointment__occupied=True).order_by("date", "start_time").first()
            if not slot:
                raise CommandError("Missing free demo slot")
            Appointment.objects.create(
                demo_key=key, patient=patient, schedule=slot, notes="SIMULATED",
                status=["pending", "accepted", "cancelled"][i % 3],
            )
            if i % 3 != 2:
                slot.is_available = False
                slot.save(update_fields=["is_available"])
        install_demo_rules(apps)
        self.stdout.write(f"DEMO schedules added: {added}")
