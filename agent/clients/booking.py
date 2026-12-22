from abc import ABC, abstractmethod

from agent.clients.medical_api import MedicalAPI


class BookingProvider(ABC):
    @abstractmethod
    def query(self, resource: str, **filters) -> dict:
        """Return a normalized directory, slot or appointment query."""

    @abstractmethod
    def commit(self, operation: str, payload: dict, key: str) -> dict:
        """Apply one confirmed booking command with a stable request key."""


class RealBookingProvider(BookingProvider):
    """Reserved abstract boundary for a future authorized integration."""


class MockBookingProvider(BookingProvider):
    def __init__(self, api: MedicalAPI):
        self.api = api

    def query(self, resource, **filters):
        paths = {"nearby": "clinics/nearby", "clinics": "clinics", "doctors": "doctors",
                 "slots": "schedules/available", "appointments": "appointments"}
        if resource == "appointment":
            return self.api.read(f"appointments/{filters['appointment_id']}")
        return self.api.read(paths[resource], {k: v for k, v in filters.items() if v is not None})

    def commit(self, operation, payload, key):
        data = dict(payload)
        path = "appointments"
        if operation != "create_appointment":
            action = {"cancel_appointment": "cancel", "reschedule_appointment": "reschedule"}[operation]
            path += f"/{data.pop('appointment_id')}/{action}"
        return self.api.write(path, {**data, "confirm": True}, key)
