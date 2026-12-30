"""The rules. The reader says what a message means; this file decides what to do about it."""
import re
from collections import Counter
from datetime import timedelta

from clinic import Person, Visit, show_time

YES = {"yes", "y", "yeah", "yep", "yes please", "yes pls", "yes sir", "yes yes", "yes do it", "ok yes",
       "haan", "haa", "ha", "haan ji", "ji haan", "ha ji", "ji", "haan kar do", "हाँ", "हां", "जी", "जी हाँ"}
NO = {"no", "n", "nope", "no thanks", "no thank you", "nahi", "nahin", "nai", "ji nahi", "नहीं"}
# Friendly words. After a reminder they mean "I am coming", but they are not a YES to a question.
OK = {"ok", "okay", "k", "sure", "fine", "done", "great", "noted", "theek hai", "thik hai", "👍", "🙏"}
ORDER = {"first": "1", "1st": "1", "second": "2", "2nd": "2", "third": "3", "3rd": "3", "fourth": "4", "4th": "4",
         "fifth": "5", "5th": "5"}
MAX_MESSAGES = 3                   # DocLane may start at most three messages per visit, or per person waiting
NOTICE = timedelta(hours=3)        # a person needs three hours to get to the clinic
OFFER_LASTS = timedelta(hours=4)   # then the slot goes to the next person


def clean(text):
    """'Yes, please!' becomes 'yes please'."""
    words = [word.strip(".,!()'\"") for word in text.lower().split()]
    return " ".join(word for word in words if word)


def says_time(text, start):
    """True if the message names this time: '10:30', '10.30', '5:30' for 17:30, or '5 baje' for 17:00."""
    said = "".join(re.findall(r"\d+", text))
    hour, minute = start.hour, start.strftime("%M")
    times = {f"{h}{minute}" for h in (hour, hour % 12)} | {f"{hour:02}{minute}"}
    if minute == "00":
        times |= {str(hour), str(hour % 12)}
    return said in times


def choose(answer, times):
    """The position of the time the patient picked: '2', 'option 2', 'second one', '10:30' or '5 baje'. None if unclear."""
    words = [ORDER.get(word, word) for word in answer.split()]
    by_number = [i for i in range(len(times)) if str(i + 1) in words and len(words) <= 3]
    by_time = [i for i, time in enumerate(times) if says_time(answer, time)]
    # A single "5" is option 5. In "5 baje" it is a time.
    for picked in (by_number, by_time) if len(words) == 1 else (by_time, by_number):
        if len(picked) == 1:
            return picked[0]
    return None


class Bot:
    def __init__(self, clinic, read):
        self.clinic = clinic
        self.read = read            # function: text -> label. Tests pass in a simple fake one.
        self.questions = {}         # phone -> (what we asked, visit, detail, our words), waiting for the answer
        self.stopped = set()        # phones that asked for no more messages
        self.receptionist = []      # messages a person must read
        self.sent = Counter()       # messages DocLane started, per visit and date, or per person waiting
        self.seen = set()           # message ids already handled
        self.asked = set()          # (person, doctor, start): never offer someone the same slot twice

    def remind(self, visit):
        """Return the reminder to send, or None if this patient should not get one."""
        key = (visit.id, visit.start)
        if visit.released or visit.phone in self.stopped or self.sent[key] >= MAX_MESSAGES:
            return None
        self.sent[key] += 1
        # An old question ends here, so a "yes" to this reminder can never release or book a visit.
        self.questions.pop(visit.phone, None)
        return f"Reminder from DocLane {visit.clinic}: your appointment is on {visit.when()}."

    def reply(self, phone, text, now, message_id=None):
        """Handle one message from a patient and return DocLane's answer."""
        if message_id in self.seen:
            return None  # the phone network delivered the same message twice
        if message_id:
            self.seen.add(message_id)

        # Step 1: is this the answer to a question we asked?
        question = self.questions.pop(phone, (None, None, None, None))
        asked, visit, detail, our_words = question
        answer = clean(text)
        if answer in YES:
            if asked == "release":
                return self.release(visit, detail, now)
            if asked == "move":
                return self.move(visit, detail, now)
            if asked == "rebook":
                return self.rebook(visit, now)
            if asked == "offer":
                return self.take(visit, detail, now)
        if answer in NO and asked in ("release", "move", "rebook", "which"):
            return "OK, nothing has changed."
        if answer in NO and asked == "offer":
            return "OK. We will offer it to someone else."
        if asked == "pick":
            if answer in NO or "none" in answer.split():
                return self.ask_release(visit, "reschedule")
            picked = choose(answer, detail)
            if picked is not None:
                return self.ask_move(visit, detail[picked])
        visits = self.clinic.next_visits(phone, now)
        if asked == "which":
            picked = choose(answer, [v.start for v in visits])
            if picked is not None:
                return self.ask_about(visits[picked], detail, now)

        # Step 2: it is a new message, so find out what it means.
        label = "coming" if answer in OK else self.read(text)
        if label == "stop":
            self.stopped.add(phone)
            return "You will get no more reminders or offers. Any visit you have booked stays booked."
        if asked:
            nearly_yes = answer in OK or answer.split(" ")[0] in YES | OK
            if label == "coming" and (asked == "rebook" or asked == "release" and not nearly_yes):
                return self.confirm_coming(phone, visits, now)                # "I will come": the visit stays
            self.questions[phone] = question    # our question stays open until we ask a new one
            if (label == "coming"                                             # "ok", or "yes move it"
                    or asked == "pick" and answer[:1].isdigit()               # "9" or "1 or 2": not one of the options
                    or asked == "offer" and label != "other" and not visits   # "cancel", but nothing is booked yet
                    or nearly_yes and (asked, label) in (("release", "cancel"), ("move", "reschedule"))):  # "yes cancel it"
                return "Sorry, we need a clear answer. " + our_words
        if label == "coming":
            return self.confirm_coming(phone, visits, now)
        if label in ("cancel", "reschedule") and visits:
            if self.clinic.just_had_visit(phone, now):
                # "Sorry, could not come" may be about the visit just missed, not the next one.
                return self.pass_to_receptionist(phone, text, now)
            named = [v for v in visits if says_time(text, v.start)]
            if len(named) == 1:
                visits = named
            if len(visits) > 1:
                times = " or ".join(v.start.strftime("%H:%M") for v in visits)
                return self.ask(phone, "which", None, label, f"Which visit? Reply with the time: {times}")
            return self.ask_about(visits[0], label, now)
        if label == "cancel":
            return "Thank you for telling us. You have no visit coming up."
        told = self.pass_to_receptionist(phone, text, now)
        return f"{told}\n{our_words}" if asked else told

    # Questions we ask. None of these changes a booking.

    def ask(self, phone, asked, visit, detail, our_words):
        """Remember the question, so we know what the next answer is about."""
        self.questions[phone] = (asked, visit, detail, our_words)
        return our_words

    def ask_about(self, visit, label, now):
        return self.offer_times(visit, now) if label == "reschedule" else self.ask_release(visit, label)

    def ask_release(self, visit, label):
        return self.ask(visit.phone, "release", visit, label,
                        f"Reply YES to release your visit on {visit.when()} for someone else, or NO to keep it.")

    def offer_times(self, visit, now):
        times = self.clinic.open_times(visit, now)
        if not times:
            return "Your doctor has no open time within 7 days. " + self.ask_release(visit, "reschedule")
        options = "\n".join(f"  {number}) {show_time(t)}" for number, t in enumerate(times, 1))
        return self.ask(visit.phone, "pick", visit, times,
                        f"Your doctor has these open times:\n{options}\n"
                        f"Reply with a number, or NONE. Your visit on {visit.when()} stays booked for now.")

    def ask_move(self, visit, start):
        return self.ask(visit.phone, "move", visit, start,
                        f"Reply YES to move your visit from {visit.when()} to {show_time(start)}, or NO to keep it.")

    def confirm_coming(self, phone, visits, now):
        """The patient is coming. If they gave up an earlier visit, they may mean that one, so ask."""
        given_up = [v for v in self.clinic.visits if v.phone == phone and v.released and v.start > now]
        given_up = [v for v in given_up if not visits or v.start.date() <= visits[0].start.date()]
        booked = "You are booked on " + " and ".join(v.when() for v in visits) + "." if visits else "You have no visit booked."
        if not given_up:
            return "Thank you. " + booked
        return self.ask(phone, "rebook", given_up[0], None,
                        f"{booked} Your visit on {given_up[0].when()} was released. Reply YES to book it again.")

    # Messages DocLane starts. app.py runs both every half hour. Each returns a list of (phone, text) to send.

    def send_reminders(self, now):
        """At 10:00 and 19:00, remind everyone who has a visit tomorrow."""
        if (now.hour, now.minute) not in ((10, 0), (19, 0)):
            return []
        tomorrow = now.date() + timedelta(days=1)
        messages = [(v.phone, self.remind(v)) for v in self.clinic.visits if v.start.date() == tomorrow]
        return [(phone, text) for phone, text in messages if text]

    def send_offers(self, now):
        """Offer every open slot to the next person waiting. This also runs after every reply."""
        # Keep a hold only while its time is not up and the person still has the offer to answer.
        self.clinic.holds = {phone: hold for phone, hold in self.clinic.holds.items()
                             if hold[2] > now and self.questions.get(phone, [None])[0] == "offer"}
        if not 8 <= now.hour < 21:
            return []  # nobody wants a text at night
        messages = []
        for slot in self.clinic.open_slots(now):
            person = self.next_person(slot, now)
            ends = min(now + OFFER_LASTS, slot.start - NOTICE)
            if person is None or ends - now < timedelta(hours=1):
                continue  # nobody fits, or there is less than an hour to answer
            visit = Visit(person.id, slot.clinic, slot.doctor, person.phone, slot.start)
            self.clinic.holds[person.phone] = (slot.doctor, slot.start, ends)
            self.ask(person.phone, "offer", visit, person, f"Reply YES to take the visit on {slot.when()}, or NO.")
            self.asked.add((person.id, slot.doctor, slot.start))
            self.sent[person.id] += 1
            messages.append((person.phone, f"DocLane {slot.clinic}: a visit with doctor {slot.doctor} is open on {slot.when()}. "
                                           f"Reply YES to take it, or NO. We will hold it for you until {show_time(ends)}."))
        return messages

    def next_person(self, slot, now):
        """The person to ask about this slot: same doctor first, then whoever asked first."""
        fits = [p for p in self.clinic.waiting
                if p.clinic == slot.clinic and p.first_day <= slot.start.date() <= p.last_day and p.asked_at <= now
                and p.phone not in self.clinic.holds and p.phone not in self.stopped
                and self.sent[p.id] < MAX_MESSAGES and (p.id, slot.doctor, slot.start) not in self.asked]
        return min(fits, key=lambda p: p.doctor != slot.doctor, default=None)

    # Actions. These run only after the patient replies YES.

    def take(self, visit, person, now):
        """Book the offered slot. A late YES still works if nobody else has the slot."""
        self.clinic.holds.pop(visit.phone, None)
        if self.clinic.is_taken(visit.doctor, visit.start) or visit.start - now < NOTICE:
            return "Sorry, that visit is no longer open, so nothing is booked."
        self.clinic.book(visit)
        self.clinic.waiting = [p for p in self.clinic.waiting if p.id != person.id]
        for old in self.clinic.visits:
            if old.id == person.id and old.released:
                old.phone = ""  # this visit replaces the one they gave up, so never ask about that one again
        return f"Done. You are booked on {visit.when()} with doctor {visit.doctor} at DocLane {visit.clinic}."

    def release(self, visit, label, now):
        if visit.start <= now:
            return "That visit time has already passed."
        shown = self.clinic.open_times(visit, now)  # the patient has just said no to these
        visit.released = True
        if label == "reschedule":
            last_day = visit.start.date() + timedelta(days=7)
            self.clinic.waiting.append(Person(visit.id, visit.clinic, visit.doctor, visit.phone, now, now.date(), last_day))
            self.asked |= {(visit.id, visit.doctor, start) for start in [visit.start] + shown}
            return f"Done. Your visit on {visit.when()} is released. You are on the list for another time."
        return f"Done. Your visit on {visit.when()} is released."

    def move(self, visit, start, now):
        if min(visit.start, start) <= now:
            return "That visit time has already passed."
        try:
            self.clinic.move(visit, start)
        except ValueError:
            return "Sorry, that time has just been taken. " + self.offer_times(visit, now)
        return f"Done. Your visit is moved to {visit.when()}."

    def rebook(self, visit, now):
        if visit.start <= now:
            return "That visit time has already passed."
        try:
            self.clinic.book(visit)
        except ValueError:
            note = f"Wants the {visit.when()} slot back, but it is taken"
            return "Sorry, that slot has gone to someone else. " + self.pass_to_receptionist(visit.phone, note, now)
        self.clinic.waiting = [p for p in self.clinic.waiting if p.id != visit.id]
        return f"Done. Your visit on {visit.when()} is booked again."

    def pass_to_receptionist(self, phone, text, now):
        visits = self.clinic.next_visits(phone, now)
        known = visits + [p for p in self.clinic.waiting if p.phone == phone]
        clinic = known[0].clinic if known else "clinic not known"
        self.receptionist.append((now, clinic, phone, text))
        return ("Thank you. The receptionist will get back to you. This message has not changed any booking. "
                "In an emergency, call 112.")
