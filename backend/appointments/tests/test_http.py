import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from django.utils import timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from django.core.management import call_command
from django.db.models.deletion import ProtectedError
from django.test import LiveServerTestCase
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from appointments.models import Appointment
from schedules.models import Schedule


class BookingHTTP(LiveServerTestCase):
    def api(self, path, token=None, body=None, expected=200, key=None):
        headers = {"Content-Type": "application/json", "Idempotency-Key": key or uuid4().hex}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        payload = None if body is None else json.dumps(body).encode()
        req = Request(self.live_server_url + "/api/v1/" + path, data=payload, headers=headers)
        try:
            response = urlopen(req, timeout=30)
        except HTTPError as exc:
            response = exc
        with response:
            result = json.load(response)
            self.assertIn(response.status, [expected] if isinstance(expected, int) else expected,
                          (path, response.status, result.get("error")))
            return result

    def test_booking_http(self):
        call_command("seed_demo_data")
        from django.db import connection
        self.assertEqual(connection.vendor, "mysql")
        patient = self.api("auth/token/", body={
            "username": "demo_patient_001", "password": os.environ["DEMO_PASSWORD"],
        })["access"]

        def token(username):
            return str(AccessToken.for_user(User.objects.get(username=username)))

        other = token("demo_patient_002")
        doctor = token("demo_doctor_001")
        outsider = token("demo_doctor_002")
        admin = User.objects.create(username="demo_admin", role="admin")
        staff = token(admin.username)
        self.api("appointments/", staff, expected=403)
        admin.is_staff = True
        admin.save(update_fields=["is_staff"])
        self.api("appointments/", staff)
        self.api("appointments/", expected=401)
        self.api("clinics/nearby/?latitude=100", patient, expected=400)
        area = "latitude=-33.87&longitude=151.207&radius_km=1"
        nearby = self.api("clinics/nearby/?" + area, patient)["results"]
        self.assertAlmostEqual(nearby[0]["distance_km"], 0, places=4)
        self.assertEqual(len(nearby), 4)
        self.assertAlmostEqual(nearby[1]["distance_km"], 0.14453, places=4)
        self.assertTrue(self.api("clinics/?insurance_plan=plus&direct_billing=true",
                                 patient)["results"])
        filters = "specialization=GP&language=English&insurance_plan=plus&direct_billing=false&available=true"
        self.assertTrue(self.api("clinics/?" + filters, patient)["results"])
        doctors = self.api("doctors/?" + area + "&" + filters, patient)["results"]
        first = next(d for d in doctors if d["username"] == "demo_doctor_001")
        self.api(f"doctors/{first['id']}/", patient)
        slots = self.api(f"schedules/available/?doctor_id={first['id']}&start_time=13:00&end_time=16:00",
                         patient)["results"]
        ids = [s["id"] for s in slots[:4]]
        dated = self.api("schedules/available/?date=" + slots[0]["date"], patient)
        self.assertTrue(all(s["date"] == slots[0]["date"] for s in dated["results"]))
        confirm = {"confirm": True}
        slot = Schedule.objects.get(pk=ids[3])
        slot.date = timezone.localdate() - timedelta(days=1)
        slot.save()
        self.api("appointments/", patient, {**confirm, "schedule_id": slot.pk}, 409)
        slot.doctor.is_available = False
        slot.doctor.save()
        self.api("appointments/", patient, {**confirm, "schedule_id": ids[0]}, 409)
        slot.doctor.is_available = True
        slot.doctor.save()
        create = {**confirm, "schedule_id": ids[0]}
        self.api("appointments/", patient, {"schedule_id": ids[0]}, 400)
        self.api("appointments/", doctor, create, 403)
        self.api("appointments/", patient, {**confirm, "schedule_id": 99999999}, 404)
        receipt = self.api("appointments/", patient, create, 201, "create")
        self.assertIn("warning", receipt)
        self.assertEqual(receipt, self.api("appointments/", patient, create, 201, "create"))
        self.api("appointments/", patient, {**confirm, "schedule_id": ids[1]}, 409, "create")
        path = f"appointments/{receipt['id']}/"
        self.api("appointments/", doctor)
        self.api(path, patient)
        self.api(path, staff)
        self.assertFalse(Schedule.objects.get(pk=ids[0]).is_available)
        self.api(path, other, expected=404)
        self.api(path + "accept/", patient, confirm, 403)
        self.api(path + "accept/", outsider, confirm, 404)
        self.api(path + "accept/", doctor, confirm)
        self.api(path + "reschedule/", patient, {**confirm, "schedule_id": ids[1]})
        self.assertTrue(Schedule.objects.get(pk=ids[0]).is_available)
        self.assertFalse(Schedule.objects.get(pk=ids[1]).is_available)
        self.api(path + "accept/", doctor, confirm)
        self.api(path + "complete/", doctor, confirm)
        self.api(path + "cancel/", patient, confirm, 409)
        barrier = Barrier(2)

        def compete(actor):
            barrier.wait(timeout=10)
            return self.api("appointments/", actor, create, [201, 409])

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(compete, [patient, other]))
        self.assertEqual(sum("id" in r for r in results), 1)
        visit = Appointment.objects.get(schedule_id=ids[0], occupied=True)
        self.assertFalse(visit.schedule.is_available)
        self.assertEqual(Appointment.objects.filter(schedule_id=ids[0], occupied=True).count(), 1)
        with self.assertRaises(ProtectedError):
            visit.patient.delete()
        winner = [patient, other][next(i for i, r in enumerate(results) if "id" in r)]
        path = f"appointments/{visit.pk}/"
        self.api(path + "reschedule/", winner, {**confirm, "schedule_id": ids[1]}, 409)
        self.assertFalse(Schedule.objects.get(pk=ids[0]).is_available)
        self.api(path + "cancel/", winner, confirm)
        self.assertTrue(Schedule.objects.get(pk=ids[0]).is_available)
        self.api("appointments/", patient, create, 201)

        # A retried client request can overlap the original transaction.
        repeat = {**confirm, "schedule_id": ids[2]}
        def retry(_):
            barrier.wait(timeout=10)
            return self.api("appointments/", patient, repeat, 201, "parallel-retry")

        with ThreadPoolExecutor(2) as pool:
            original, replay = pool.map(retry, range(2))
        self.assertEqual(original, replay)
        self.assertEqual(Appointment.objects.filter(schedule_id=ids[2], occupied=True).count(), 1)
