"""The web page: python3 app.py, then open http://127.0.0.1:5001. Everything is simulated; no real phone is contacted."""
from datetime import date, datetime, timedelta
from threading import Lock

from flask import Flask, redirect, render_template, request, url_for

import reader
from bot import Bot
from clinic import Clinic, Visit, clean_phone, turned_away

app = Flask(__name__)
clinic = Clinic()
bot = Bot(clinic, reader.read)
now = datetime(2026, 9, 8, 9, 0)    # the page has its own clock; it only moves when you press a button
messages = []                       # every text: (time, phone, who wrote it, text)
automatic = []                      # what the system did by itself: (time, phone, day, text)
doctors = {v.doctor: v.clinic for v in sorted(clinic.visits, key=lambda v: (v.clinic, v.doctor))}
FIRST_PHONE = "0000012044"          # the patient shown when the page opens
one_at_a_time = Lock()


@app.before_request
def wait_for_turn():
    one_at_a_time.acquire()   # two clicks at the same moment must never book the same slot


@app.teardown_request
def end_turn(error):
    one_at_a_time.release()


def send_reminders():
    reminders = bot.send_reminders(now)
    for phone, text in reminders:
        messages.append((now, phone, "DocLane", text))
    if reminders:
        automatic.append((now, "", None, f"Sent {len(reminders)} reminders for tomorrow's visits."))


def send_offers():
    for phone, text in bot.send_offers(now):
        messages.append((now, phone, "DocLane", text))
        automatic.append((now, phone, clinic.holds[phone][1].date(), text))


def board(day):
    """The day's slots. One row per time: (time, [(status, phone) for each doctor])."""
    given_up = {(v.doctor, v.start) for v in clinic.visits if v.released}
    booked = {(v.doctor, v.start): v.phone for v in clinic.visits if not v.released}
    offered = {(doctor, start): phone for phone, (doctor, start, _) in clinic.holds.items()}

    def slot(doctor, start):
        if (doctor, start) in booked:
            return "Refilled" if (doctor, start) in given_up else "Booked", booked[doctor, start]
        if (doctor, start) in offered:
            return "Offered", offered[doctor, start]
        return "Open" if (doctor, start) in given_up else "", ""

    times = sorted({start for _, start in booked.keys() | given_up if start.date() == day})
    return [(start, [slot(doctor, start) for doctor in doctors]) for start in times]


def read_phone():
    phone = clean_phone(request.values["phone"])
    if len(phone) != 10:
        raise ValueError("A phone number needs 10 digits.")
    return phone


def show(phone, day, problem=None):
    return render_template(
        "page.html", now=now, phone=phone, day=day, problem=problem, one_day=timedelta(days=1),
        chat=[m for m in messages if m[1] == phone], visits=clinic.next_visits(phone, now), board=board(day),
        waiting=[p for p in clinic.waiting if p.phone == phone], doctors=doctors, automatic=automatic[::-1], receptionist=bot.receptionist[::-1], llama_on=reader.is_running())


@app.get("/")
def home():
    phone = read_phone() if "phone" in request.args else FIRST_PHONE
    day = request.args.get("day")
    return show(phone, date.fromisoformat(day) if day else now.date() + timedelta(days=1))


@app.post("/message")
def message():
    """The patient sends a text. DocLane answers, and offers the slot if one has just opened."""
    phone, text = read_phone(), request.form["text"].strip()
    if not text:
        raise ValueError("Type a message first.")
    messages.append((now, phone, "Patient", text))
    messages.append((now, phone, "DocLane", bot.reply(phone, text, now)))
    send_offers()
    return redirect(url_for("home", phone=phone, day=request.form["day"]))


@app.post("/clock")
def clock():
    """Move the clock forward in half-hour steps, and send whatever falls due on the way."""
    global now
    for _ in range(2 * int(request.form["hours"])):
        now += timedelta(minutes=30)
        send_reminders()
        send_offers()
    return redirect(url_for("home", phone=read_phone(), day=request.form["day"]))


@app.post("/visit")
def new_visit():
    phone, doctor, start = read_phone(), request.form["doctor"], datetime.fromisoformat(request.form["start"])
    if start <= now:
        raise ValueError("The visit must be later than the clock on this page.")
    clinic.book(Visit(f"N{len(clinic.visits)}", doctors[doctor], doctor, phone, start))
    return redirect(url_for("home", phone=phone, day=start.date()))


@app.post("/waiting")
def new_person_waiting():
    phone, doctor, wanted = read_phone(), request.form["doctor"], date.fromisoformat(request.form["wanted"])
    if wanted < now.date():
        raise ValueError("The day they wanted has already passed.")
    clinic.waiting.append(turned_away(f"{phone} {wanted}", doctors[doctor], doctor, phone, now, wanted))
    send_offers()
    return redirect(url_for("home", phone=phone, day=wanted))


@app.errorhandler(ValueError)
def not_done(problem):
    """Something was typed wrongly, or the slot is full. Say so and change nothing."""
    phone = clean_phone(request.values.get("phone", ""))
    return show(phone if len(phone) == 10 else FIRST_PHONE, now.date() + timedelta(days=1), problem), 400


if __name__ == "__main__":
    app.run(port=5001)
