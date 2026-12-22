from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from common.models import DemoRecord


class Room(DemoRecord):
    clinic = models.ForeignKey("clinics.Clinic", on_delete=models.PROTECT)
    number = models.CharField(max_length=20)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["clinic", "number"], name="clinic_room")]


class Schedule(DemoRecord):
    doctor = models.ForeignKey("doctors.DoctorProfile", on_delete=models.PROTECT)
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.ForeignKey(Room, on_delete=models.PROTECT)
    is_available = models.BooleanField(default=True)

    @property
    def room_number(self):
        return self.room.number

    def clean(self):
        if self.doctor_id and self.room_id and self.doctor.clinic_id != self.room.clinic_id:
            raise ValidationError("Room and doctor must belong to the same clinic")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["doctor", "date", "start_time"], name="doctor_slot"),
            models.UniqueConstraint(fields=["room", "date", "start_time"], name="room_slot"),
            models.CheckConstraint(
                condition=Q(start_time__minute__in=[0, 30], start_time__second=0,
                            end_time__gt=F("start_time"),
                            end_time=F("start_time") + timedelta(minutes=30)),
                name="half_hour_slot",
            ),
        ]
