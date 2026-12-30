# DocLane reply desk

58% of DocLane's no-shows had already written before their visit, and nobody read the message.
This project reads those replies, releases or moves a visit **only after the patient replies YES**, and offers each freed slot to the next person who is waiting for one.

Everything is simulated. No real phone is ever contacted.

## Run it

You need Python 3.10 or newer and [Ollama](https://ollama.com/download), a free app that runs an AI model on your own laptop. No account is needed.

1. Open Ollama, then download the model once (4.7 GB):
   ```bash
   ollama pull llama3
   ```
2. Install Flask (the web page) and pytest (the tests):
   ```bash
   python3 -m pip install -r requirements.txt
   ```
   If pip says `externally-managed-environment`, run `python3 -m venv .venv && source .venv/bin/activate` first, then try again. On Windows, type `python` instead of `python3`.
3. Start the page, then open http://127.0.0.1:5001 in a browser:
   ```bash
   python3 app.py
   ```
4. Run all the tests (under a minute, nearly all of it Llama 3):
   ```bash
   python3 -m pytest
   ```
5. Optional: run all four weeks of messages through the system (about 30 seconds):
   ```bash
   python3 replay.py
   ```

If Llama 3 is not running, the page still works, but every message except short ones like "ok" and answers to a question goes to the receptionist and the Llama 3 test is skipped.

## Try this on the page

The page has its own clock, which starts on Tue 8 Sep 2026 at 09:00 and moves only when you press a button. Restart `app.py` to begin again.

| Do this | What happens |
|---|---|
| Press **+1 hour** | It is 10:00, so tomorrow's 114 patients get a reminder |
| Type `shaadi hai kal, nahi aa paunga` | It asks for a YES. Nothing is released yet |
| Type `YES` | The slot turns to **Offered**, and the first person waiting gets a text |
| Press **+4 hours** | That person did not answer, so the next one gets the offer |
| Click the **Offered** slot, then type `YES` | The slot turns to **Refilled** |
| Open phone `00000 12975`, then type `pls cancel` | Two patients share this phone, so it asks which visit |
| Open phone `00000 12114`, then type `reschedule` | It offers open times with the same doctor. For a doctor with no open time within 7 days, it says so and asks whether to release the visit |
| Type `??` | The visit stays booked and the receptionist sees the message |
| Use **Add your own data** | Add a new patient, or a new person who was turned away |

## How it works

```mermaid
flowchart TD
    A[Patient replies] --> B[Llama 3 labels the message]
    B -->|coming| C[Visit stays booked]
    B -->|stop| D[No more reminders. Visit stays booked]
    B -->|unclear| E[Receptionist reads it. Visit stays booked]
    B -->|cancel or reschedule| F{Two visits on this phone that day?}
    F -->|yes| G[Ask which time] --> H
    F -->|no| H{Cancel or reschedule?}
    H -->|cancel| I[Ask: reply YES to release]
    H -->|reschedule| J{Any open time with this doctor?}
    J -->|yes| K[Offer up to five times]
    J -->|no| I
    K -->|none suits| I
    K -->|picks one| L[Ask: reply YES to move]
    I -->|YES| M[Slot is open]
    L -->|YES| N[Visit moved] --> M
    I -->|NO, or I will come| C
    L -->|NO| C
    I -->|unclear| I
    L -->|unclear| L
    M --> O[Offer it to the next person waiting]
    O -->|YES| P[Booked for them]
    O -->|NO, STOP, or no answer in 4 hours| O
```

| File | Job |
|---|---|
| `clinic.py` | Loads the appointments and the people waiting, finds open times, and books, moves and holds slots |
| `reader.py` | Asks Llama 3 what a message means |
| `bot.py` | The rules: what to do about each message, and who is offered an open slot |
| `app.py`, `templates/page.html` | The web page |
| `replay.py` | Runs the whole data pack through the system |
| `test/` | All the tests: `test_bot.py` (replies), `test_offers.py` (offers), `test_page.py` (the page) and `test_reader.py` (Llama 3). `conftest.py` lets them find the main files |
| `docs/` | My slides and my one-page plan from day 1 |

## My three biggest decisions

1. **The AI reads, but it never decides.** Llama 3 only labels a message. Plain Python rules decide what happens, and only a person's own YES releases, moves or books a visit. If the AI is wrong, the patient is asked a question they can say NO to.
2. **Llama 3 on the laptop instead of a list of phrases.** On 60 new messages written for this test, a phrase list understood 3 and Llama 3 understood 56. It is free and works offline. The cost is a 4.7 GB download.
3. **When it is unclear, nothing changes and a person reads it.** In the data pack this is 108 messages in four weeks, or 0.75 per clinic per day.

## What could hurt a patient or DocLane, and which test catches it

All tests are in `test/test_bot.py` unless another file in the `test` folder is named.

| What could go wrong | Test |
|---|---|
| A visit is released without the patient's YES | `test_nothing_is_released_without_a_clear_yes` |
| A patient answers "ok" or asks about the fee, and the system forgets its own question | `test_a_question_stays_open_until_yes_or_no`, `test_an_unclear_yes_to_a_move_is_asked_again`, `test_an_unclear_choice_shows_the_times_again` |
| "First one" in the list of times is read as a cancel | `test_an_unclear_choice_shows_the_times_again` |
| Someone writes about an emergency and waits for a reply | `test_unclear_message_goes_to_the_receptionist_and_changes_nothing` |
| A "yes" meant for a later reminder releases the visit | `test_yes_to_a_later_reminder_does_not_release` |
| A visit is moved before the patient chooses a time and says YES | `test_reschedule_moves_the_visit_only_after_yes`, `test_reschedule_without_a_choice_and_a_yes_changes_nothing` |
| A patient is offered a time that is taken, too soon, or when the doctor does not work | `test_only_truly_open_times_are_offered`, `test_a_patient_is_never_offered_hours_when_their_doctor_does_not_work` |
| Two patients pick the same open time | `test_time_taken_while_the_patient_decides_is_never_double_booked` |
| The wrong family member's visit is released | `test_shared_phone_asks_which_visit_and_releases_only_that_one` |
| "Sorry, could not come" about a missed visit cancels the next one | `test_sorry_after_a_missed_visit_does_not_touch_the_next_one` |
| An unclear message is ignored or guessed at | `test_unclear_message_goes_to_the_receptionist_and_changes_nothing` |
| The AI is off or gives a strange answer | `test_if_llama_is_off_or_answers_oddly_a_person_reads_the_message` |
| The AI reads "I am coming" as a cancel | `test_llama_understands_new_messages` in `test_reader.py` |
| Two patients get the same slot | `test_a_full_slot_cannot_be_booked_twice`, `test_change_of_mind_never_double_books`, and in `test_offers.py`: `test_late_yes_never_double_books`, `test_a_slot_kept_for_someone_cannot_be_taken_by_anyone_else` |
| Someone is booked into an open slot without their YES | `test_nobody_is_booked_without_a_clear_yes` in `test_offers.py` |
| A slot stays empty because one person never answers | `test_after_four_hours_without_an_answer_the_next_person_is_asked` in `test_offers.py` |
| Someone gets a slot too late to reach the clinic | `test_nobody_is_booked_with_less_than_three_hours_notice` in `test_offers.py` |
| People get offers at night, or too many | `test_no_offers_at_night`, `test_nobody_gets_more_than_three_offers_or_two_at_once` in `test_offers.py` |
| A patient changes their mind and loses the slot | `test_change_of_mind_gets_the_slot_back` |
| A patient keeps getting messages after STOP | `test_stop_ends_reminders_but_keeps_the_visit` |
| A patient gets too many messages | `test_never_more_than_three_messages_per_visit` |
| The same message arrives twice and is handled twice | `test_same_message_delivered_twice_is_handled_once` |
| The page shows the wrong thing, or new data typed in does not work | `test_wrong_input_is_refused_and_changes_nothing`, `test_new_patient_typed_in_can_cancel` in `test_page.py` |
| The full journey breaks | `test_whole_journey_on_the_page` in `test_page.py`, `test_four_weeks_of_messages_run_from_start_to_finish` |

## Results on the data pack

`replay.py` runs all four weeks. A no-show is any slot where nobody came, before and after.

| | Everyone offered a slot says yes | Every second person says yes |
|---|---|---|
| Slots given up | 381 | 381 |
| Filled again | 349 | 287 |
| No-shows (21.5% before) | **12.8%** | **14.6%** |

- **This is not yet the 12% target, or the 11.8% in my one-page plan.** The plan also counts a text at booking that catches wrong numbers, worth about half a point, which is not built. It also expected slightly more slots to be filled.
- **Why 32 slots stay empty even at best:** 17 opened less than 4 hours before the visit, 4 opened at night, and nobody suitable was waiting for 11.
- **In 32 of the 381 the patient really came.** Some had changed their mind. That is why the system asks for a YES, and says the slot will go to someone else.

These numbers assume that every patient we ask replies YES and takes the first open time, that on a shared phone they mean the visit that was really missed, and that new patients miss visits as often as today. The data cannot show how many people would say yes, because nobody was ever asked.

## Assumptions

- A phone's message is about its next visit day.
- A cancel or a change request within 24 hours after a visit could be about the visit just missed, so a person reads it if there is a later visit.
- A time is open if the doctor usually works then and nobody is booked. The data has no list of open times. This fits the data: nobody was turned away on a day that had such a gap.
- A patient is offered up to five times with the same doctor, nearest first, within 7 days of the booked visit and at least 3 hours from now.
- A question stays open until the patient says YES or NO, asks for something else, or gets the next reminder. "I will come" also ends the question about releasing a visit.
- Only a short, plain yes counts, such as "yes", "y", "yes please", "haan" or "ji". "Ok" and "yes cancel it" are asked again.
- Every message passed to the receptionist is answered with "In an emergency, call 112", because the system cannot judge how urgent it is.
- STOP applies to the whole phone, including a phone that a family shares.
- The three-message limit counts the messages DocLane starts, not answers to a patient. A moved visit starts a new count. A person waiting gets at most three offers.
- A person who was turned away may be offered a slot on the day they wanted or up to three days later. A patient who wants another time may be offered one within 7 days of their old visit.
- Offers go to the same doctor's waiting people first, then to those waiting for the clinic's other doctor, in the order they asked.
- An offer lasts 4 hours, but ends 3 hours before the visit. It is sent only if there is at least an hour to answer, and only between 08:00 and 21:00.
- A late YES still works if the slot is free. Otherwise the person is told that nothing is booked.
- Only slots that a patient gave up are offered. Times that were never booked are used for rescheduling only.
- After a reminder, "ok", "okay", "sure", "fine" and "done" mean the patient is coming. These words are handled in code because Llama 3 calls them unclear.

## Known limits

- Llama 3 got 4 of the 60 new messages wrong. None of the four would release a visit.
- It offers the nearest open times. It does not pick out a day the patient names, such as "Friday".
- It always asks about the phone's next visit. A later visit cannot be cancelled by naming its date.
- Greetings and questions, such as "hi" or "what time?", go to the receptionist. The system does not answer them itself.
- Everything is kept in memory, so restarting the page starts again from the data pack.
- If a patient wants a slot back and it is taken or on offer, the receptionist sorts it out.
- The page has no login, so it runs only on this laptop.

## What I would do next

1. Send a text at booking, to catch wrong numbers early. This is in my plan but not built.
2. Save bookings, questions and offers in a database.
3. Try it for four weeks in three clinics (Hilltop, Old Market and Station Road), compare them with the other three, and count how many people really say yes to an offer.
