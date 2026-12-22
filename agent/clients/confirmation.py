"""The model can propose actions. Only the UI owns the one-shot confirmation."""
import json
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from uuid import uuid4

from agent.clients.medical_api import result
from agent.telemetry import timed, trace


@dataclass(frozen=True)
class Proposal:
    session: str
    action: str
    arguments: str
    preview: str
    key: str
    expires: float


class Confirmation:
    def __init__(self, session, booking=None):
        self.booking = booking
        self.session = session
        self.pending = None
        self._lock = Lock()
        self._approved = ContextVar("approved", default=None)
        self.tools = {}

    def discard(self):
        with self._lock:
            self.pending = None
            if self.booking:
                self.booking.confirmation_state = "idle"

    def request(self, action, args, preview, execute):
        arguments = json.dumps(args, sort_keys=True, ensure_ascii=False)
        approved = self._approved.get()
        if approved:
            if (approved.session, approved.action, approved.arguments) != (self.session, action, arguments):
                return result("failure", error="confirmation_mismatch")
            return execute(approved)
        details = preview()
        if details["status"] != "success":
            return details
        proposal = Proposal(self.session, action, arguments, json.dumps(details["data"], ensure_ascii=False),
                            uuid4().hex, monotonic() + 300)
        with self._lock:
            if self.pending:
                return result("failure", error="one_action_at_a_time")
            self.pending = proposal
            if self.booking:
                self.booking.confirmation_state = "awaiting_user"
                if "selected" in details["data"]:
                    slot = details["data"]["selected"]
                    self.booking.selected_schedule = slot["id"]
                    self.booking.selected_doctor = slot["doctor"]
                    self.booking.selected_clinic = slot.get("clinic_id")
        return result("confirmation_required", action=action, data=details["data"])

    def confirm(self, session, key):
        with self._lock:
            item = self.pending
            if not item or (item.session, item.key) != (session, key) or monotonic() >= item.expires:
                return result("failure", error="invalid_or_expired_confirmation")
            self.pending = None
        token = self._approved.set(item)
        try:
            with trace(), timed("tool", item.action) as fields:
                outcome = self.tools[item.action].invoke(json.loads(item.arguments))
                fields["status"] = outcome["status"]
            if self.booking:
                self.booking.confirmation_state = outcome["status"]
                if outcome["status"] == "success" and item.action != "submit_claim":
                    self.booking.candidates = [s for s in self.booking.candidates
                                               if s["id"] != self.booking.selected_schedule]
                    self.booking.selected_schedule = None
            return outcome
        finally:
            self._approved.reset(token)
