"""Safety tests for the rules. They use a fake reader, so they are fast and do not need Llama 3."""
import runpy
from datetime import datetime, timedelta

import pytest

import reader
import clinic as clinic_file
import replay
from bot import Bot, choose, clean, says_time
from clinic import DATA, Clinic, Visit, clean_phone

ONE = "0000012044"     # one visit on Wed 9 Sep at 10:30, and a later one on 24 Sep
SHARED = "0000012975"  # two patients: Thu 10 Sep at 10:00 and at 10:30
EVE = datetime(2026, 9, 8, 19, 5)
SHARED_EVE = datetime(2026, 9, 9, 19, 5)

MEANINGS = {"kal nahi aa paunga": "cancel", "pls cancel": "cancel", "cancel 10:30": "cancel", "parso chalega?": "reschedule", "reschedule": "reschedule",
            "haan": "coming", "coming after all": "coming", "STOP": "stop",
            "yes cancel it": "cancel", "yes release it": "coming", "yes move it": "reschedule", "ok, another day?": "reschedule", "yes": "coming",
            "1 or 2": "cancel", "first one": "cancel"}   # Llama 3 really says "cancel" for these two


@pytest.fixture
def bot():
    return Bot(Clinic(), lambda text: MEANINGS.get(text, "other"))


def visit(bot, phone, now):
    return bot.clinic.next_visits(phone, now)[0]


def on_the_list(bot, phone):
    return [p for p in bot.clinic.waiting if p.phone == phone]


def test_whole_journey_from_reminder_to_released_slot(bot):
    file_before = (DATA / "appointments.csv").read_bytes()
    v = visit(bot, ONE, EVE)
    assert "09 Sep, 10:30" in bot.remind(v)
    question = bot.reply(ONE, "kal nahi aa paunga", EVE)
    assert "Reply YES" in question and "09 Sep, 10:30" in question
    assert not v.released and bot.clinic.open_slots(EVE) == []      # asking is not cancelling
    assert "released" in bot.reply(ONE, "YES", EVE)
    assert v.released and bot.clinic.open_slots(EVE) == [v]
    assert bot.remind(v) is None                                    # no reminder for a visit given up
    assert (DATA / "appointments.csv").read_bytes() == file_before  # DocLane's file is untouched


@pytest.mark.parametrize("answer", ["NO", "ok", "hmm", "yes but call me first", "yes cancel it", "ok thanks", "STOP", "", "kal nahi aa paunga"])
def test_nothing_is_released_without_a_clear_yes(bot, answer):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "kal nahi aa paunga", EVE)
    bot.reply(ONE, answer, EVE)
    assert not v.released


@pytest.mark.parametrize("answer", ["YES", "yes", " Yes! ", "y", "Yes, please", "ok yes", "haan", "ji", "हाँ"])
def test_clear_yes_in_english_or_hindi_is_accepted(bot, answer):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "kal nahi aa paunga", EVE)
    bot.reply(ONE, answer, EVE)
    assert v.released


@pytest.mark.parametrize("text, answer", [
    ("ok", "Sorry, we need a clear answer. "), ("yes cancel it", "Sorry, we need a clear answer. "),
    ("yes release it", "Sorry, we need a clear answer. "), ("what is the fee?", "The receptionist will get back to you.")])
def test_a_question_stays_open_until_yes_or_no(bot, text, answer):
    v = visit(bot, ONE, EVE)
    question = bot.reply(ONE, "kal nahi aa paunga", EVE)
    reply = bot.reply(ONE, text, EVE)
    assert answer in reply and reply.endswith(question) and not v.released
    bot.reply(ONE, "YES", EVE)
    assert v.released


def test_a_patient_can_ask_for_something_else_while_a_question_is_open(bot):
    question = bot.reply(ONE, "pls cancel", EVE)
    assert bot.reply(ONE, "pls cancel", EVE) == question
    assert bot.reply(ONE, "ok, another day?", EVE).startswith("Your doctor has these open times")
    assert bot.reply(ONE, "pls cancel", EVE) == question


def test_i_will_come_ends_the_question(bot):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "kal nahi aa paunga", EVE)
    assert bot.reply(ONE, "coming after all", EVE) == "Thank you. You are booked on Wed 09 Sep, 10:30."
    bot.reply(ONE, "yes", EVE)                  # this yes means "I am coming"
    assert not v.released


@pytest.mark.parametrize("no", ["NO", "no thanks", "nahi"])
def test_no_ends_the_question(bot, no):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "kal nahi aa paunga", EVE)
    assert "nothing has changed" in bot.reply(ONE, no, EVE)
    bot.reply(ONE, "yes", EVE)
    assert not v.released


def test_yes_to_a_later_reminder_does_not_release(bot):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "kal nahi aa paunga", EVE)   # asked, but the patient does not answer
    bot.remind(v)                               # the next reminder goes out
    assert "booked on Wed 09 Sep, 10:30" in bot.reply(ONE, "yes", EVE)   # this yes means "I am coming"
    assert not v.released


def test_yes_after_the_visit_time_releases_nothing(bot):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "kal nahi aa paunga", EVE)
    assert "passed" in bot.reply(ONE, "YES", v.start)
    assert not v.released


def test_shared_phone_asks_which_visit_and_releases_only_that_one(bot):
    ten, half_past = bot.clinic.next_visits(SHARED, SHARED_EVE)
    assert "10:00 or 10:30" in bot.reply(SHARED, "pls cancel", SHARED_EVE)
    assert "10:30" in bot.reply(SHARED, "10.30", SHARED_EVE)
    assert not half_past.released
    bot.reply(SHARED, "YES", SHARED_EVE)
    assert half_past.released and not ten.released


def test_shared_phone_yes_without_a_time_releases_nothing(bot):
    both = bot.clinic.next_visits(SHARED, SHARED_EVE)
    bot.reply(SHARED, "pls cancel", SHARED_EVE)
    bot.reply(SHARED, "yes", SHARED_EVE)
    bot.reply(SHARED, "yes", SHARED_EVE)
    assert not any(v.released for v in both)


def test_shared_phone_can_answer_in_other_words(bot):
    bot.reply(SHARED, "pls cancel", SHARED_EVE)
    assert bot.reply(SHARED, "ok", SHARED_EVE) == "Sorry, we need a clear answer. Which visit? Reply with the time: 10:00 or 10:30"
    assert "release your visit on Thu 10 Sep, 10:00" in bot.reply(SHARED, "first one", SHARED_EVE)
    assert bot.reply(SHARED, "yes cancel it", SHARED_EVE).endswith("Thu 10 Sep, 10:00 for someone else, or NO to keep it.")
    bot.reply(SHARED, "NO", SHARED_EVE)
    bot.reply(SHARED, "pls cancel", SHARED_EVE)
    assert "nothing has changed" in bot.reply(SHARED, "NO", SHARED_EVE)


def test_shared_phone_time_in_first_message_skips_the_which_question(bot):
    assert "Reply YES to release your visit on Thu 10 Sep, 10:30 for someone else" in bot.reply(SHARED, "cancel 10:30", SHARED_EVE)


def test_unclear_message_goes_to_the_receptionist_and_changes_nothing(bot):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "??", EVE)
    assert bot.receptionist == [(EVE, "Hilltop", ONE, "??")]
    answer = bot.reply(ONE, "hmm", EVE)
    assert "not changed any booking" in answer and answer.endswith("In an emergency, call 112.")
    assert not v.released


def test_if_llama_is_off_or_answers_oddly_a_person_reads_the_message(monkeypatch):
    def off(text):
        raise OSError("connection refused")
    monkeypatch.setattr(reader, "ask_llama", off)
    assert reader.read("pls cancel") == "other"
    monkeypatch.setattr(reader, "ask_llama", lambda text: "CANCEL EVERYTHING")
    assert reader.read("pls cancel") == "other"


@pytest.mark.parametrize("text", ["Ok ", "okay!", "sure", "👍"])
def test_a_short_friendly_answer_needs_no_ai(text):
    def off(text):
        raise AssertionError("Llama 3 should not be asked")
    assert "You are booked on Wed 09 Sep, 10:30" in Bot(Clinic(), off).reply(ONE, text, EVE)


def test_change_of_mind_gets_the_slot_back(bot):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "kal nahi aa paunga", EVE)
    bot.reply(ONE, "YES", EVE)
    question = bot.reply(ONE, "coming after all", EVE)
    assert "Wed 09 Sep, 10:30 was released" in question             # not confused with the visit on 24 Sep
    assert v.released                                               # "ok" or "thanks" alone must not re-book
    assert "booked again" in bot.reply(ONE, "YES", EVE)
    assert not v.released


def test_sorry_after_a_missed_visit_does_not_touch_the_next_one(bot):
    missed, next_one = [v for v in bot.clinic.visits if v.phone == ONE and v.start > EVE][:2]
    for late in (missed.start, missed.start.replace(hour=21)):
        assert "receptionist" in bot.reply(ONE, "kal nahi aa paunga", late)
        assert ONE not in bot.questions
    two_days_later = datetime(2026, 9, 11, 12, 0)
    assert "24 Sep" in bot.reply(ONE, "kal nahi aa paunga", two_days_later)   # now it can only mean the next one


def test_ok_is_about_the_nearest_visit_not_an_old_given_up_one(bot):
    v = visit(bot, ONE, EVE)
    v.released = True
    sooner = Visit("SOON", "Hilltop", "D41", ONE, datetime(2026, 9, 8, 20, 0))
    bot.clinic.book(sooner)
    assert bot.reply(ONE, "ok", EVE) == f"Thank you. You are booked on {sooner.when()}."


def test_shared_phone_can_take_back_the_visit_given_up(bot):
    ten, half_past = bot.clinic.next_visits(SHARED, SHARED_EVE)
    half_past.released = True
    assert "10:30 was released" in bot.reply(SHARED, "coming after all", SHARED_EVE)
    ten.released = True
    assert "You have no visit booked" in bot.reply(SHARED, "coming after all", SHARED_EVE)
    assert "no visit booked" in bot.reply(SHARED, "ok", half_past.start) and SHARED not in bot.questions


def test_a_visit_that_has_started_is_no_longer_booked_ahead_or_open(bot):
    v = visit(bot, ONE, EVE)
    assert v not in bot.clinic.next_visits(ONE, v.start)
    v.released = True
    assert bot.clinic.open_slots(EVE) == [v] and bot.clinic.open_slots(v.start) == []


def test_four_weeks_of_messages_run_from_start_to_finish(monkeypatch, capsys):
    taught = {t.lower(): label for label, texts in reader.EXAMPLES.items() for t in texts}
    monkeypatch.setattr(reader, "is_running", lambda: True)
    monkeypatch.setattr(reader, "read", lambda text: taught[text.lower()])
    replay.main()
    shown = capsys.readouterr().out
    everyone, half = shown.split("Every second person says yes")
    for line in ("5349  reminders sent",
                 "227  reminders not needed",
                 "1188  replies read",
                 "53  repeated messages ignored",
                 "30  shared phones asked which visit",
                 "340  offers sent",
                 "340  people from the waiting list who got a visit",
                 "381  slots given up",
                 "349    of these, the patient really did not come",
                 "32    of these, the patient really came",
                 "349    of these, filled again",
                 "108  messages for the receptionist",
                 "21.5%  no-shows before",
                 "12.8%  no-shows after"):
        assert line in everyone
    for line in ("566  offers sent", "283  people from the waiting list who got a visit", "287    of these, filled again",
                 "14.6%  no-shows after"):
        assert line in half
    monkeypatch.setattr(reader, "is_running", lambda: False)
    with pytest.raises(SystemExit):
        runpy.run_path(replay.__file__, run_name="__main__")


def test_change_of_mind_never_double_books(bot):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "kal nahi aa paunga", EVE)
    bot.reply(ONE, "YES", EVE)
    bot.clinic.book(Visit("NEW", v.clinic, v.doctor, "9999900001", v.start))
    assert bot.clinic.open_slots(EVE) == []
    bot.reply(ONE, "coming after all", EVE)
    bot.reply(ONE, "YES", EVE)
    assert v.released and len(bot.receptionist) == 1                # a person sorts it out


def test_change_of_mind_after_the_visit_time_books_nothing(bot):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "kal nahi aa paunga", EVE)
    bot.reply(ONE, "YES", EVE)
    bot.reply(ONE, "coming after all", EVE)
    assert "passed" in bot.reply(ONE, "YES", v.start)
    assert v.released


def test_a_full_slot_cannot_be_booked_twice(bot):
    v = visit(bot, ONE, EVE)
    with pytest.raises(ValueError):
        bot.clinic.book(Visit("NEW", v.clinic, v.doctor, "9999900001", v.start))


def test_stop_ends_reminders_but_keeps_the_visit(bot):
    v = visit(bot, ONE, EVE)
    assert "no more reminders or offers" in bot.reply(ONE, "STOP", EVE)
    assert bot.remind(v) is None
    assert not v.released


def test_never_more_than_three_messages_per_visit(bot):
    v = visit(bot, ONE, EVE)
    assert [bool(bot.remind(v)) for _ in range(4)] == [True, True, True, False]


def test_same_message_delivered_twice_is_handled_once(bot):
    v = visit(bot, ONE, EVE)
    assert bot.reply(ONE, "kal nahi aa paunga", EVE, "M1")
    assert bot.reply(ONE, "kal nahi aa paunga", EVE, "M1") is None
    bot.reply(ONE, "YES", EVE, "M2")
    assert v.released


def test_reschedule_moves_the_visit_only_after_yes(bot):
    v, old, new = visit(bot, ONE, EVE), datetime(2026, 9, 9, 10, 30), datetime(2026, 9, 11, 11, 0)
    offer = bot.reply(ONE, "reschedule", EVE)
    assert "1) Wed 09 Sep, 18:00\n  2) Fri 11 Sep, 11:00" in offer and "10:30 stays booked" in offer
    assert "from Wed 09 Sep, 10:30 to Fri 11 Sep, 11:00" in bot.reply(ONE, "2", EVE)
    assert v.start == old and bot.clinic.open_slots(EVE) == []       # choosing is not moving
    assert "moved to Fri 11 Sep, 11:00" in bot.reply(ONE, "YES", EVE)
    assert v.start == new and not v.released
    assert [s.start for s in bot.clinic.open_slots(EVE)] == [old]    # the old slot is open for someone else
    assert bot.reply(ONE, "ok", EVE) == "Thank you. You are booked on Fri 11 Sep, 11:00."
    assert "Fri 11 Sep, 11:00" in bot.remind(v)


@pytest.mark.parametrize("answers", [["2", "NO"], ["2", "ok"], ["yes"], ["9", "YES"], ["none", "NO"], ["no", "hmm"], ["STOP", "YES"]])
def test_reschedule_without_a_choice_and_a_yes_changes_nothing(bot, answers):
    v = visit(bot, ONE, EVE)
    for text in ["reschedule"] + answers:
        bot.reply(ONE, text, EVE)
    assert v.start == datetime(2026, 9, 9, 10, 30) and not v.released


@pytest.mark.parametrize("answer", ["4", "18:30", "6.30 pm"])
def test_open_time_can_be_chosen_by_number_or_by_time(bot, answer):
    bot.reply(ONE, "reschedule", EVE)
    assert "to Tue 15 Sep, 18:30" in bot.reply(ONE, answer, EVE)


@pytest.mark.parametrize("text, position", [
    ("2", 1), ("2)", 1), ("option 2", 1), ("2nd", 1), ("the second one", 1), ("5", 4), ("5 baje", 0), ("17:00", 0),
    ("6", None), ("1 or 2", None), ("we are 2 people", None), ("11:00", None), ("", None)])
def test_a_choice_is_understood(text, position):
    times = [datetime(2026, 9, 9, 17, 0)] + [datetime(2026, 9, d, 11, 0) for d in (10, 11, 12, 14)]
    assert choose(clean(text), times) == position


@pytest.mark.parametrize("text", ["9", "1 or 2", "ok", "what is the fee?"])
def test_an_unclear_choice_shows_the_times_again(bot, text):
    times = bot.reply(ONE, "reschedule", EVE)
    assert bot.reply(ONE, text, EVE).endswith(times)
    assert [m[3] for m in bot.receptionist] == [text] * (text == "what is the fee?")    # she gets only the real question
    assert "Reply YES to move" in bot.reply(ONE, "first one", EVE)


@pytest.mark.parametrize("text", ["ok", "yes move it"])
def test_an_unclear_yes_to_a_move_is_asked_again(bot, text):
    bot.reply(ONE, "reschedule", EVE)
    question = bot.reply(ONE, "2", EVE)
    assert bot.reply(ONE, text, EVE) == "Sorry, we need a clear answer. " + question
    assert "moved to Fri 11 Sep, 11:00" in bot.reply(ONE, "YES", EVE)


def test_none_of_these_leads_to_the_release_question(bot):
    bot.reply(ONE, "reschedule", EVE)
    assert "Reply YES to release" in bot.reply(ONE, "None of these", EVE)


def test_only_truly_open_times_are_offered(bot):
    for v in [v for v in bot.clinic.visits if v.start > EVE][:300]:
        now = v.start - timedelta(hours=16)
        for t in bot.clinic.open_times(v, now):
            assert not bot.clinic.is_taken(v.doctor, t)              # nobody else has it
            assert t >= now + timedelta(hours=3) and abs(t - v.start) <= timedelta(days=7)
            assert t.weekday() != 6 and (9 <= t.hour < 12 or 17 <= t.hour <= 19)   # the doctor works then


def test_offered_times_are_the_nearest_and_respect_the_limits(bot):
    v = visit(bot, ONE, EVE)
    times = [datetime(2026, 9, d, h, m) for d, h, m in ((9, 9, 30), (9, 11, 0), (9, 11, 30), (9, 17, 0), (9, 18, 0), (9, 19, 0))]
    for x in bot.clinic.visits:
        if x.doctor == v.doctor and x.start in times:
            x.released = True
    assert bot.clinic.open_times(v, EVE) == times[:5]                # five at most, nearest first
    assert bot.clinic.open_times(v, datetime(2026, 9, 9, 6, 30))[0] == times[0]    # exactly 3 hours is enough
    assert bot.clinic.open_times(v, datetime(2026, 9, 9, 6, 31))[0] == times[1]
    for x in bot.clinic.visits:
        x.released = x.start in (datetime(2026, 9, 16, 10, 30), datetime(2026, 9, 16, 11, 0))
    bot.clinic.timetable[v.doctor] = [datetime(2026, 9, 16, 10, 30), datetime(2026, 9, 16, 11, 0)]
    assert bot.clinic.open_times(v, EVE) == [datetime(2026, 9, 16, 10, 30)]        # exactly 7 days is allowed


def test_a_patient_is_never_offered_hours_when_their_doctor_does_not_work(monkeypatch, tmp_path):
    rows = ["appointment_id,clinic,doctor_id,phone,slot_start", "A,Hill,D1,1,2026-09-09 09:30:00", "B,Hill,D1,2,2026-09-10 10:00:00",
            "C,Hill,D2,3,2026-09-09 17:00:00", "D,Hill,D2,4,2026-09-11 18:00:00"]
    (tmp_path / "appointments.csv").write_text("\n".join(rows))
    (tmp_path / "turned_away.csv").write_text("request_id,clinic,doctor_id,phone,requested_at,wanted_date")
    monkeypatch.setattr(clinic_file, "DATA", tmp_path)
    small = Clinic()
    assert small.open_times(small.visits[0], EVE) == [datetime(2026, 9, 9, 10, 0), datetime(2026, 9, 10, 9, 30)]
    assert small.open_times(small.visits[2], EVE) == [datetime(2026, 9, 9, 18, 0), datetime(2026, 9, 11, 17, 0)]


def test_time_taken_while_the_patient_decides_is_never_double_booked(bot):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "reschedule", EVE)
    bot.reply(ONE, "2", EVE)
    bot.clinic.book(Visit("NEW", v.clinic, v.doctor, "9999900001", datetime(2026, 9, 11, 11, 0)))
    answer = bot.reply(ONE, "YES", EVE)
    assert "just been taken" in answer and "11 Sep" not in answer and "stays booked" in answer
    assert v.start == datetime(2026, 9, 9, 10, 30)


@pytest.mark.parametrize("late", [datetime(2026, 9, 9, 10, 30), datetime(2026, 9, 9, 18, 0)])
def test_yes_to_a_move_after_the_visit_time_changes_nothing(bot, late):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "reschedule", EVE)
    bot.reply(ONE, "1", EVE)
    assert "passed" in bot.reply(ONE, "YES", late)
    assert v.start == datetime(2026, 9, 9, 10, 30)


def test_no_open_time_suits_so_the_patient_joins_the_list(bot):
    v = visit(bot, ONE, EVE)
    bot.reply(ONE, "reschedule", EVE)
    assert "Reply YES to release" in bot.reply(ONE, "NONE", EVE)
    assert on_the_list(bot, ONE) == [] and not v.released
    assert "list for another time" in bot.reply(ONE, "YES", EVE)
    assert v.released and len(on_the_list(bot, ONE)) == 1


def test_doctor_with_no_open_time_still_gets_a_clear_answer(bot):
    bot.clinic.timetable = {}
    v = visit(bot, ONE, EVE)
    answer = bot.reply(ONE, "reschedule", EVE)
    assert "no open time" in answer and "Reply YES to release" in answer and not v.released


def test_shared_phone_reschedules_only_the_visit_named(bot):
    ten, half_past = bot.clinic.next_visits(SHARED, SHARED_EVE)
    assert "10:00 or 10:30" in bot.reply(SHARED, "reschedule", SHARED_EVE)
    assert "10:00 stays booked" in bot.reply(SHARED, "10:00", SHARED_EVE)
    bot.reply(SHARED, "1", SHARED_EVE)
    bot.reply(SHARED, "YES", SHARED_EVE)
    assert ten.start == datetime(2026, 9, 12, 11, 0) and half_past.start == datetime(2026, 9, 10, 10, 30)


def test_messages_from_people_without_a_visit(bot):
    assert "no visit coming up" in bot.reply("9999900001", "pls cancel", EVE)
    assert "no visit booked" in bot.reply("9999900001", "ok", EVE)
    bot.reply("9999900001", "parso chalega?", EVE)
    assert bot.receptionist == [(EVE, "clinic not known", "9999900001", "parso chalega?")]


def test_ok_from_a_booked_patient_confirms_the_visit(bot):
    assert bot.reply(ONE, "ok", EVE) == "Thank you. You are booked on Wed 09 Sep, 10:30."


@pytest.mark.parametrize("text,hour,minute,expected", [
    ("10:30", 10, 30, True), ("1030 wala", 10, 30, True), ("5.30", 17, 30, True), ("17:30", 17, 30, True),
    ("5 baje", 17, 0, True), ("09:30", 9, 30, True), ("9:30", 9, 30, True), ("12", 12, 0, True),
    ("10", 10, 30, False), ("5 baje", 17, 30, False), ("no time", 10, 0, False)])
def test_times_are_understood(text, hour, minute, expected):
    assert says_time(text, datetime(2026, 9, 9, hour, minute)) is expected


def test_phone_numbers_match_however_they_are_typed():
    assert clean_phone("+91 00000 12044") == clean_phone("00000-12044") == ONE
