"""The booking system. Reads appointments.csv and turned_away.csv; the files themselves are never changed."""
import csv
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path

DATA = Path(__file__).parent / "data"


def load(name):
    with open(DATA / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def show_time(time):
    return time.strftime("%a %d %b, %H:%M")


def clean_phone(phone):
    """Keep the last 10 digits, so '+91 00000 12975' and '0000012975' are the same phone."""
    return "".join(c for c in phone if c.isdigit())[-10:]


@dataclass
class Visit:
    id: str
    clinic: str
    doctor: str
    phone: str
    start: datetime
    released: bool = False

    def when(self):
        return show_time(self.start)


@dataclass
class Person:
    """Someone waiting for a visit: turned away because the day was full, or gave up a visit and wants another time."""
    id: str
    clinic: str
    doctor: str
    phone: str
    asked_at: datetime
    first_day: date
    last_day: date


def turned_away(id, clinic, doctor, phone, asked_at, wanted):
    """A person who was told the day is full. They may get a slot on that day or up to three days later."""
    return Person(id, clinic, doctor, clean_phone(phone), asked_at, wanted, wanted + timedelta(days=3))


class Clinic:
    def __init__(self):
        self.visits = [
            Visit(r["appointment_id"], r["clinic"], r["doctor_id"], clean_phone(r["phone"]),
                  datetime.fromisoformat(r["slot_start"]))
            for r in load("appointments.csv")
        ]
        self.waiting = [
            turned_away(r["request_id"], r["clinic"], r["doctor_id"], r["phone"],
                        datetime.fromisoformat(r["requested_at"]), date.fromisoformat(r["wanted_date"]))
            for r in load("turned_away.csv")
        ]
        self.holds = {}      # phone -> (doctor, start, end of the hold): a slot kept while that person decides
        self.timetable = {}  # doctor -> every time that doctor works: their usual hours on each of their days
        for doctor in {v.doctor for v in self.visits}:
            days = {v.start.date() for v in self.visits if v.doctor == doctor}
            hours = {v.start.time() for v in self.visits if v.doctor == doctor}
            self.timetable[doctor] = [datetime.combine(day, hour) for day in days for hour in hours]

    def next_visits(self, phone, now):
        """Booked visits on this phone's next visit day. More than one means a shared phone."""
        booked = [v for v in self.visits if v.phone == phone and v.start > now and not v.released]
        first_day = min((v.start.date() for v in booked), default=None)
        return sorted((v for v in booked if v.start.date() == first_day), key=lambda v: v.start)

    def just_had_visit(self, phone, now):
        """True if this phone had a booked visit in the last 24 hours."""
        return any(v.phone == phone and not v.released and now - timedelta(days=1) < v.start <= now for v in self.visits)

    def taken_times(self, doctor):
        """Times when this doctor has a patient, or a slot is held for someone who was offered it."""
        booked = {v.start for v in self.visits if v.doctor == doctor and not v.released}
        held = {start for held_doctor, start, _ in self.holds.values() if held_doctor == doctor}
        return booked | held

    def is_taken(self, doctor, start):
        return start in self.taken_times(doctor)

    def open_slots(self, now):
        """Slots that patients gave up and nobody has taken yet. A slot given up twice is listed once."""
        slots = {(v.doctor, v.start): v for v in self.visits if v.released and v.start > now}
        return [v for v in slots.values() if not self.is_taken(v.doctor, v.start)]

    def open_times(self, visit, now):
        """Up to five open times with the same doctor, nearest to the booked one.

        They are at least 3 hours from now and within 7 days of the booked visit.
        """
        def distance(time):
            return abs(time - visit.start)

        taken = self.taken_times(visit.doctor)
        times = [t for t in self.timetable.get(visit.doctor, [])
                 if t not in taken and t >= now + timedelta(hours=3) and distance(t) <= timedelta(days=7)]
        return sorted(sorted(times, key=lambda t: (distance(t), t))[:5])

    def book(self, visit):
        """Add a new visit, or book a released one again. Never puts two patients in one slot."""
        if self.is_taken(visit.doctor, visit.start):
            raise ValueError("That slot is already taken.")
        visit.released = False
        if visit not in self.visits:
            self.visits.append(visit)

    def move(self, visit, start):
        """Move a visit to another time. Its old slot stays behind as an open slot that belongs to nobody."""
        if self.is_taken(visit.doctor, start):
            raise ValueError("That slot is already taken.")
        self.visits.append(replace(visit, phone="", released=True))
        visit.start = start
