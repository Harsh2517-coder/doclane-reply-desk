"""Tests for the web page. They click and type like a person would, with a fake reader instead of Llama 3."""
import importlib
import re
import runpy
import time
from datetime import datetime
from threading import Thread

import pytest
from flask import Flask

import app as page
import reader

ONE, FIRST, SECOND = "0000012044", "0000024238", "0000024231"
DAY = "2026-09-09"
MEANINGS = {"pls cancel": "cancel", "YES": "coming"}


@pytest.fixture
def web(monkeypatch):
    """A fresh page. web(address, **form) sends the form and returns the page shown next."""
    monkeypatch.setattr(reader, "read", lambda text: MEANINGS.get(text, "other"))
    monkeypatch.setattr(reader, "is_running", lambda: True)
    importlib.reload(page)
    browser = page.app.test_client()

    def use(address, **form):
        if form:
            answer = browser.post(address, data={"phone": ONE, "day": DAY, **form}, follow_redirects=True)
        else:
            answer = browser.get(address)
        return answer.get_data(as_text=True)
    return use


def slots(html):
    """How many slots of each colour the page shows."""
    return {status: len(re.findall(f'class="{status}[ "]', html)) for status in ("Booked", "Open", "Offered", "Refilled")}


def section(html, title):
    return html.split(f"<h2>{title}")[1].split("</section>")[0]


def test_whole_journey_on_the_page(web):
    html = web("/")
    assert "Slots on Wed 09 Sep" in html                             # the page opens on tomorrow
    assert "Tue 08 Sep 2026, 09:00" in html and "Booked: Wed 09 Sep, 10:30, Hilltop, doctor D41" in html
    assert slots(html) == {"Booked": 114, "Open": 0, "Offered": 0, "Refilled": 0}
    html = web("/clock", hours="1")
    assert "Tue 08 Sep 2026, 10:00" in html and "Sent 114 reminders" in html
    assert "Reminder from DocLane Hilltop" in section(html, "Patient")
    html = web("/message", text="pls cancel")
    assert "Reply YES to release your visit on Wed 09 Sep, 10:30" in html and slots(html)["Booked"] == 114
    assert "Patient, 08 Sep 10:00</small>pls cancel" in html
    html = web("/message", text="YES")
    assert slots(html) == {"Booked": 113, "Open": 0, "Offered": 1, "Refilled": 0}
    assert f'href="/?phone={FIRST}&day={DAY}"' in section(html, "Sent automatically")
    html = web("/clock", hours="4")                                  # the first person never answers
    sent = section(html, "Sent automatically")
    assert sent.count("<li>") == 3 and sent.index(SECOND) < sent.index(FIRST) < sent.index("114 reminders")   # newest first
    assert "is open on Wed 09 Sep, 10:30" in section(web(f"/?phone={SECOND}&day={DAY}"), "Patient")
    html = web("/message", phone=SECOND, text="YES")
    assert "You are booked on Wed 09 Sep, 10:30" in html
    assert slots(html) == {"Booked": 113, "Open": 0, "Offered": 0, "Refilled": 1}
    assert f'class="Refilled this" href="/?phone={SECOND}' in html


def test_messages_wait_for_the_receptionist(web):
    assert "Nothing to read" in web("/")
    html = section(web("/message", text="call me <b>now</b>"), "For the receptionist (1)")
    assert ONE in html and "call me &lt;b&gt;now&lt;/b&gt;" in html  # shown as text, never run as code
    html = section(web("/message", phone=FIRST, text="??"), "For the receptionist (2)")
    assert html.index("??") < html.index("call me")                  # newest first


def test_new_patient_typed_in_can_cancel(web):
    html = web("/visit", phone="+91 99999 00001", doctor="D41", start="2026-09-09T14:00")
    assert "Booked: Wed 09 Sep, 14:00, Hilltop, doctor D41" in html and slots(html)["Booked"] == 115
    web("/message", phone="9999900001", text="pls cancel")
    assert "14:00 is released" in web("/message", phone="9999900001", text="YES")


@pytest.mark.parametrize("address, form, problem", [
    ("/visit", {"phone": "99999 00001", "doctor": "D41", "start": "2026-09-09T10:30"}, "already taken"),
    ("/visit", {"phone": "99999", "doctor": "D41", "start": "2026-09-09T14:00"}, "needs 10 digits"),
    ("/visit", {"phone": "99999 00001", "doctor": "D41", "start": "2026-09-08T09:00"}, "must be later"),
    ("/visit", {"phone": "99999 00001", "doctor": "D41", "start": "soon"}, "Not done"),
    ("/waiting", {"phone": "99999 00002", "doctor": "D41", "wanted": "2026-09-07"}, "already passed"),
    ("/message", {"text": "   "}, "Type a message first"),
    ("/?phone=12", {}, "needs 10 digits")])
def test_wrong_input_is_refused_and_changes_nothing(web, address, form, problem):
    html = web(address, **form)
    assert problem in html and 'role="alert"' in html and "Slots on Wed 09 Sep" in html
    assert slots(web("/"))["Booked"] == 114 and page.messages == []


def test_after_a_problem_the_same_phone_stays_open(web):
    assert f'value="{FIRST}"' in web("/message", phone=FIRST, text=" ")
    assert f'value="{ONE}"' in web("/message", phone="123", text="hi")


def test_new_person_waiting_gets_the_open_slot(web):
    page.clinic.waiting.clear()
    web("/message", text="pls cancel")
    assert slots(web("/message", text="YES"))["Open"] == 1           # nobody is waiting for it
    html = web("/waiting", phone="99999 00002", doctor="D42", wanted=DAY)
    assert "is open on Wed 09 Sep, 10:30" in section(html, "Patient") and slots(html)["Offered"] == 1
    assert "You are booked" in web("/message", phone="9999900002", text="YES")


def test_new_person_waiting_is_shown_until_they_get_a_visit(web):
    html = web("/waiting", phone="99999 00002", doctor="D42", wanted="2026-09-08")    # today is allowed
    assert "Waiting for a visit: Hilltop, doctor D42 first, 08 Sep to 11 Sep" in html
    assert "Waiting for a visit" not in web("/")


def test_page_warns_if_llama_is_off(web, monkeypatch):
    assert "Llama 3 is not running" not in web("/")
    monkeypatch.setattr(reader, "is_running", lambda: False)
    assert "Llama 3 is not running" in web("/")


def test_other_days_can_be_opened(web):
    html = web(f"/?phone={ONE}&day=2026-09-10")
    assert "Slots on Thu 10 Sep" in html and "day=2026-09-09" in html and "day=2026-09-11" in html
    assert "No visits on this day" in web(f"/?phone={ONE}&day=2026-09-13")


def test_two_clicks_at_once_are_handled_one_after_the_other(web, monkeypatch):
    inside, most = [], []

    def slow(phone, text, now):
        inside.append(text)
        most.append(len(inside))
        time.sleep(0.05)
        inside.remove(text)
        return "ok"
    monkeypatch.setattr(page.bot, "reply", slow)
    clicks = [Thread(target=lambda: page.app.test_client().post("/message", data={"phone": ONE, "day": DAY, "text": "hi"})) for _ in range(3)]
    for click in clicks:
        click.start()
    for click in clicks:
        click.join()
    assert most == [1, 1, 1]


def test_the_page_starts_on_this_laptop_only(monkeypatch):
    started = []
    monkeypatch.setattr(Flask, "run", lambda self, **options: started.append(options))
    runpy.run_path(page.__file__, run_name="__main__")
    assert started == [{"port": 5001}]                               # Flask's own default is this laptop only
