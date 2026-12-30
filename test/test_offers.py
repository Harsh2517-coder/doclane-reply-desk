"""Safety tests for offering open slots to people who are waiting. No AI needed."""
from datetime import date, datetime, timedelta

import pytest

from bot import Bot
from clinic import Clinic, Visit, turned_away

ONE = "0000012044"                                                  # booked on Wed 9 Sep at 10:30 with D41, Hilltop
FIRST, SECOND, THIRD = "0000024238", "0000024231", "0000024392"     # the next people waiting for that slot, in order
MORNING = datetime(2026, 9, 8, 10, 0)
SLOT = datetime(2026, 9, 9, 10, 30)
MEANINGS = {"pls cancel": "cancel", "reschedule": "reschedule", "yes": "coming", "ok": "coming", "haan aa jaunga": "coming", "STOP": "stop"}


@pytest.fixture
def bot():
    return Bot(Clinic(), lambda text: MEANINGS.get(text, "other"))


def give_up(bot, now=MORNING):
    """ONE gives up the visit on Wed 9 Sep at 10:30. Returns the offers sent."""
    bot.reply(ONE, "pls cancel", now)
    bot.reply(ONE, "YES", now)
    return bot.send_offers(now)


def phones(offers):
    return [phone for phone, _ in offers]


def booked(bot, phone):
    return [v.start for v in bot.clinic.visits if v.phone == phone and not v.released]


def person(phone, doctor="D41", clinic="Hilltop", asked_at=MORNING, wanted=SLOT.date()):
    return turned_away(f"T-{phone}", clinic, doctor, phone, asked_at, wanted)


def test_open_slot_is_offered_and_booked_only_after_yes(bot):
    assert bot.send_offers(MORNING) == []                            # nothing is open yet
    [(phone, text)] = give_up(bot)
    assert phone == FIRST and "D41 is open on Wed 09 Sep, 10:30" in text and "until Tue 08 Sep, 14:00" in text
    assert booked(bot, FIRST) == []                                  # an offer is not a booking
    assert "You are booked on Wed 09 Sep, 10:30" in bot.reply(FIRST, "YES", MORNING)
    assert booked(bot, FIRST) == [SLOT]
    assert FIRST not in [p.phone for p in bot.clinic.waiting]
    assert bot.send_offers(MORNING) == [] and bot.send_offers(MORNING + timedelta(hours=5)) == []


@pytest.mark.parametrize("answer", ["NO", "ok", "haan aa jaunga", "pls cancel", "reschedule", "hmm", "STOP", "yes but call me"])
def test_nobody_is_booked_without_a_clear_yes(bot, answer):
    give_up(bot)
    bot.reply(FIRST, answer, MORNING)
    assert booked(bot, FIRST) == []


@pytest.mark.parametrize("text", ["ok", "haan aa jaunga", "pls cancel", "reschedule"])
def test_an_answer_that_is_not_yes_or_no_is_asked_again(bot, text):
    give_up(bot)
    assert "Reply YES to take the visit on Wed 09 Sep, 10:30" in bot.reply(FIRST, text, MORNING)
    assert bot.send_offers(MORNING) == []                            # the slot is still kept for them
    bot.reply(FIRST, "yes", MORNING)
    assert booked(bot, FIRST) == [SLOT]


def test_a_question_about_the_offer_goes_to_the_receptionist_and_the_offer_stays(bot):
    give_up(bot)
    bot.reply(FIRST, "what is the fee?", MORNING)
    assert bot.receptionist == [(MORNING, "Hilltop", FIRST, "what is the fee?")]
    assert bot.send_offers(MORNING) == []
    bot.reply(FIRST, "YES", MORNING)
    assert booked(bot, FIRST) == [SLOT]


def test_after_four_hours_without_an_answer_the_next_person_is_asked(bot):
    give_up(bot)
    assert bot.send_offers(MORNING + timedelta(hours=3, minutes=59)) == []
    assert phones(bot.send_offers(MORNING + timedelta(hours=4))) == [SECOND]
    assert phones(bot.send_offers(MORNING + timedelta(hours=8))) == [THIRD]


def test_after_no_or_stop_the_next_person_is_asked_at_once(bot):
    give_up(bot)
    assert "someone else" in bot.reply(FIRST, "NO", MORNING)
    assert phones(bot.send_offers(MORNING)) == [SECOND]              # and not the first person again
    bot.reply(SECOND, "STOP", MORNING)
    assert phones(bot.send_offers(MORNING)) == [THIRD]


def test_late_yes_never_double_books(bot):
    give_up(bot)
    later = MORNING + timedelta(hours=4)
    bot.send_offers(later)                                           # now it is kept for the second person
    assert "nothing is booked" in bot.reply(FIRST, "YES", later)
    assert "You are booked" in bot.reply(SECOND, "YES", later)
    assert booked(bot, FIRST) == [] and booked(bot, SECOND) == [SLOT]


def test_late_yes_works_if_nobody_else_has_the_slot(bot):
    bot.clinic.waiting = [person(FIRST)]
    give_up(bot)
    later = MORNING + timedelta(hours=6)
    assert bot.send_offers(later) == []
    bot.reply(FIRST, "YES", later)
    assert booked(bot, FIRST) == [SLOT]


@pytest.mark.parametrize("now, taken", [(SLOT - timedelta(hours=3), True), (SLOT - timedelta(hours=2, minutes=59), False)])
def test_nobody_is_booked_with_less_than_three_hours_notice(bot, now, taken):
    bot.clinic.waiting = [person(FIRST)]
    give_up(bot)
    bot.reply(FIRST, "YES", now)
    assert booked(bot, FIRST) == ([SLOT] if taken else [])


def test_a_slot_kept_for_someone_cannot_be_taken_by_anyone_else(bot):
    give_up(bot)
    assert bot.clinic.open_slots(MORNING) == []
    with pytest.raises(ValueError):
        bot.clinic.book(Visit("NEW", "Hilltop", "D41", "9999900001", SLOT))
    other = next(v for v in bot.clinic.visits if v.doctor == "D41" and v.start == datetime(2026, 9, 9, 11, 0))
    assert SLOT not in bot.clinic.open_times(other, MORNING)         # not shown to a patient who is rescheduling
    other_doctor = next(v for v in bot.clinic.visits if v.doctor == "D42" and v.start == SLOT)
    other_doctor.released = True
    assert bot.clinic.open_slots(MORNING) == [other_doctor]          # only the held slot is blocked
    bot.reply(ONE, "ok", MORNING)
    assert "gone to someone else" in bot.reply(ONE, "YES", MORNING)  # the first patient wants it back
    assert SLOT not in booked(bot, ONE) and "slot back" in bot.receptionist[0][3]


@pytest.mark.parametrize("hour, minute, sent", [(7, 59, 0), (8, 0, 1), (20, 59, 1), (21, 0, 0)])
def test_no_offers_at_night(bot, hour, minute, sent):
    slot = next(v for v in bot.clinic.visits if v.doctor == "D41" and v.start == datetime(2026, 9, 9, 18, 30))
    slot.released = True
    assert len(bot.send_offers(datetime(2026, 9, 8, hour, minute))) == sent


def test_everyone_gets_at_least_an_hour_to_answer(bot):
    bot.clinic.waiting = [person(FIRST, asked_at=MORNING - timedelta(days=1))]
    afternoon = next(v for v in bot.clinic.visits if v.doctor == "D41" and v.start == datetime(2026, 9, 9, 17, 0))
    afternoon.released = True
    assert bot.send_offers(datetime(2026, 9, 9, 13, 1)) == []
    [(_, text)] = bot.send_offers(datetime(2026, 9, 9, 13, 0))
    assert "until Wed 09 Sep, 14:00" in text                         # three hours before the visit


def test_the_right_person_is_asked(bot):
    day = SLOT.date()
    wrong = [person("1", clinic="Lakeside"), person("2", asked_at=MORNING + timedelta(minutes=1)),
             person("3", wanted=day + timedelta(days=1)), person("4", wanted=day - timedelta(days=4)), person("5")]
    bot.stopped.add("5")
    right = [person("6", doctor="D42"), person("7"), person("8", wanted=day - timedelta(days=3))]
    bot.clinic.waiting = wrong + right
    order = phones(give_up(bot))
    for _ in range(4):
        bot.reply(order[-1], "NO", MORNING)
        order += phones(bot.send_offers(MORNING))
    assert order == ["7", "8", "6"]                                  # same doctor first, then the clinic's other doctor


def test_nobody_gets_more_than_three_offers_or_two_at_once(bot):
    bot.clinic.waiting = [person(FIRST)]
    slots = [v for v in bot.clinic.visits if v.doctor == "D41" and v.start.date() == SLOT.date()][:4]
    for slot in slots:
        slot.released = True
    asked = 0
    for _ in range(5):
        offers = bot.send_offers(MORNING)
        assert len(offers) <= 1
        asked += len(offers)
        bot.reply(FIRST, "NO", MORNING)
    assert asked == 3


def test_two_open_slots_go_to_two_people(bot):
    other = next(v for v in bot.clinic.visits if v.doctor == "D41" and v.start == datetime(2026, 9, 9, 11, 0))
    other.released = True
    offers = give_up(bot)
    assert sorted(phones(offers)) == sorted([FIRST, SECOND])


def test_a_slot_given_up_twice_is_offered_to_one_person(bot):
    give_up(bot)
    bot.reply(FIRST, "YES", MORNING)
    bot.reply(FIRST, "pls cancel", MORNING)
    bot.reply(FIRST, "YES", MORNING)
    assert phones(bot.send_offers(MORNING)) == [SECOND]


def test_yes_to_a_reminder_never_takes_an_old_offer(bot):
    bot.clinic.book(Visit("OTHER", "Hilltop", "D42", FIRST, datetime(2026, 9, 9, 14, 0)))
    give_up(bot)
    bot.remind(visit := bot.clinic.next_visits(FIRST, MORNING)[0])
    assert "You are booked on Wed 09 Sep, 14:00" in bot.reply(FIRST, "yes", MORNING)
    assert booked(bot, FIRST) == [visit.start]
    assert phones(bot.send_offers(MORNING)) == [SECOND]


def test_someone_with_an_offer_can_still_cancel_their_own_visit(bot):
    own = Visit("OTHER", "Hilltop", "D42", FIRST, datetime(2026, 9, 9, 14, 0))
    bot.clinic.book(own)
    give_up(bot)
    assert "release your visit on Wed 09 Sep, 14:00" in bot.reply(FIRST, "pls cancel", MORNING)
    bot.reply(FIRST, "YES", MORNING)
    assert own.released and booked(bot, FIRST) == []                 # the YES was about their own visit only


def test_patient_who_wants_another_time_is_offered_one_that_opens_later(bot):
    bot.clinic.waiting = []
    for text in ("reschedule", "NONE", "YES"):
        bot.reply(ONE, text, MORNING)
    [p] = bot.clinic.waiting
    assert (p.first_day, p.last_day) == (date(2026, 9, 8), date(2026, 9, 16))
    assert bot.send_offers(MORNING) == []                            # never the slot they have just given up
    bot.clinic.visits.append(Visit("GAP", "Hilltop", "D41", "", datetime(2026, 9, 11, 11, 0), released=True))
    assert bot.send_offers(MORNING) == []                            # nor a time they have just said no to
    opened = next(v for v in bot.clinic.visits if v.doctor == "D41" and v.start == datetime(2026, 9, 11, 9, 30))
    opened.released = True
    assert phones(bot.send_offers(MORNING)) == [ONE]
    bot.reply(ONE, "YES", MORNING)
    assert datetime(2026, 9, 11, 9, 30) in booked(bot, ONE) and bot.clinic.waiting == []
    assert bot.reply(ONE, "ok", MORNING) == "Thank you. You are booked on Fri 11 Sep, 09:30."   # not asked about the old visit


def test_patient_who_cancels_is_not_put_on_the_waiting_list(bot):
    give_up(bot)
    assert ONE not in [p.phone for p in bot.clinic.waiting]


def test_patient_who_takes_the_visit_back_leaves_the_waiting_list(bot):
    others = [person("7", clinic="Lakeside")]
    bot.clinic.waiting = list(others)
    for text in ("reschedule", "NONE", "YES", "ok", "YES"):
        bot.reply(ONE, text, MORNING)
    assert SLOT in booked(bot, ONE) and bot.clinic.waiting == others


def test_reminders_go_out_at_ten_and_seven_for_tomorrow_only(bot):
    tomorrow = {v.phone for v in bot.clinic.visits if v.start.date() == SLOT.date()}
    bot.reply(ONE, "STOP", MORNING)
    for hour in (10, 19):
        assert set(phones(bot.send_reminders(datetime(2026, 9, 8, hour, 0)))) == tomorrow - {ONE}
    assert bot.send_reminders(datetime(2026, 9, 8, 10, 30)) == [] and bot.send_reminders(datetime(2026, 9, 8, 9, 0)) == []
