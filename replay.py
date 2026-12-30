"""Runs all four weeks of DocLane's real messages through the system: python3 replay.py

Assumptions: every patient we ask replies YES and takes the first open time. On a shared phone they mean the visit
that was really missed. For the people we offer slots to, it tries two cases: everyone says yes, and only every
second person does (the others never answer).
The real data cannot show this, because nobody was ever asked.
"""
from collections import Counter
from datetime import datetime, timedelta

import reader
from bot import Bot
from clinic import Clinic, clean_phone, load


def run(one_yes_in):
    """Run the four weeks. one_yes_in=2 means every second offer gets a yes."""
    clinic = Clinic()
    bot = Bot(clinic, reader.read)
    visits = {v.id: v for v in clinic.visits}
    outcome = {(a["doctor_id"], datetime.fromisoformat(a["slot_start"])): a["status"] for a in load("appointments.csv")}
    count = Counter()

    def send_offers(now):
        for phone, _ in bot.send_offers(now):
            count["offers sent"] += 1
            if count["offers sent"] % one_yes_in == 0:
                bot.reply(phone, "YES", now)
                count["people from the waiting list who got a visit"] += 1

    clock = datetime(2026, 9, 6)
    for m in sorted(load("messages.csv"), key=lambda m: m["sent_at"]):
        now, phone = datetime.fromisoformat(m["sent_at"]), clean_phone(m["phone"])
        while clock <= now:
            send_offers(clock)
            clock += timedelta(minutes=30)
        if m["direction"] == "out":
            count["reminders sent" if bot.remind(visits[m["appointment_id"]]) else "reminders not needed"] += 1
        elif bot.reply(phone, m["text"], now, m["message_id"]) is None:
            count["repeated messages ignored"] += 1
        else:
            count["replies read"] += 1
            while phone in bot.questions:  # answer for the patient until nothing is left to ask
                asked, answer = bot.questions[phone][0], "YES"
                if asked == "pick":
                    answer = "1"
                if asked == "which":
                    count["shared phones asked which visit"] += 1
                    booked = clinic.next_visits(phone, now)
                    missed = [v for v in booked if outcome.get((v.doctor, v.start)) == "no_show"]
                    answer = (missed or booked)[0].start.strftime("%H:%M")
                bot.reply(phone, answer, now)
            send_offers(now)

    given_up = {(v.doctor, v.start) for v in clinic.visits if v.released} & outcome.keys()
    filled = {slot for slot in given_up if clinic.is_taken(*slot)}
    did_not_come = {slot for slot, status in outcome.items() if status == "no_show"}
    count["slots given up"] = len(given_up)
    count["  of these, the patient really did not come"] = len(given_up & did_not_come)
    count["  of these, the patient really came"] = len(given_up - did_not_come)
    count["  of these, filled again"] = len(filled)
    count["messages for the receptionist"] = len(bot.receptionist)
    # A slot is a no-show if nobody came. New patients are assumed to miss visits as often as today.
    before = len(did_not_come) / len(outcome)
    after = (len(did_not_come - given_up) + len(given_up - filled) + len(filled) * before) / len(outcome)
    return count, before, after


def main():
    if not reader.is_running():
        raise SystemExit("Llama 3 is not running. See README.md.")
    for one_yes_in, title in ((1, "Everyone we offer a slot says yes"), (2, "Every second person says yes")):
        count, before, after = run(one_yes_in)
        print(f"\n{title}")
        for name, number in count.items():
            print(f"{number:6}  {name}")
        print(f"{before:6.1%}  no-shows before\n{after:6.1%}  no-shows after")


if __name__ == "__main__":
    main()
