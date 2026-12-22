from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from appointments.models import Appointment
from schedules.models import Schedule


class DemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data")
        cls.slots = list(Schedule.objects.filter(date__gt=timezone.localdate(), doctor__user__username="demo_doctor_099")
                         .order_by("date", "start_time")[:3])

    def test_repeat(self):
        before = Schedule.objects.count()
        call_command("seed_demo_data")
        self.assertEqual(Schedule.objects.count(), before)
        self.assertEqual(Appointment.objects.count(), 50)
        self.assertEqual(User.objects.count(), 150)

    def test_slot_unique(self):
        slot = self.slots[0]
        with self.assertRaises(IntegrityError), transaction.atomic():
            Schedule.objects.create(doctor=slot.doctor, room=slot.room, date=slot.date,
                                    start_time=slot.start_time, end_time=slot.end_time)

    def test_unique_occupancy(self):
        patient = User.objects.get(username="demo_patient_002")
        Appointment.objects.create(patient=patient, schedule=self.slots[0])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Appointment.objects.create(patient=patient, schedule=self.slots[0])
