"""Checks Llama 3 on 60 messages that are not in its examples. Skipped if Ollama is off."""
import pytest

import reader

NEW = {
    "cancel": ["kal nai aa paungi", "nahi aa payenge kal", "mai kal nahi aa sakta", "tabiyat theek hai ab, nahi aana",
               "kal ka appointment cancel kar do", "cancel kar dijiye please", "plz cancl my booking",
               "I wont be able to make it", "unable to attend tomorrow", "drop my appointment", "no longer need the doctor",
               "shaadi hai ghar pe, nahi aa paunga", "I am travelling, cannot visit", "booking hata do", "not coming tmrw",
               "kal mushkil hai, nahi ho payega", "कल नहीं आ पाऊंगा", "please remove my name for tomorrow"],
    "coming": ["haan ji aa raha hu", "pakka aaunga", "I am coming", "see you tomorrow", "ji haan",
               "yes i will be coming at 10", "aa jaunga time pe", "sure, will reach", "ok ji", "done, coming",
               "cancel mat karna, aa raha hu", "dont cancel, I am coming", "हाँ आऊंगा", "bilkul aayenge", "k"],
    "reschedule": ["can i come on monday", "kisi aur din ho sakta hai?", "shaam ko ho sakta hai kya",
                   "postpone to next week please", "time badal do", "agle hafte kar do", "is there any later slot",
                   "kal nahi, monday ko aa sakta hu", "prepone possible?", "move it to 6 pm", "different day please",
                   "somvar ko kar dijiye"],
    "stop": ["msg mat bhejo", "band karo ye messages", "unsubscribe", "please dont text me again", "bar bar message mat karo"],
    "other": ["kitne baje aana hai", "address bhejo", "kya report lana hai?", "doctor sahab hain kal?", "kaun bol raha hai",
              "how much is the fee", "can i bring my mother also", "hmm", "wrong number", "do I need to fast before the test"],
}


@pytest.mark.skipif(not reader.is_running(), reason="Llama 3 is not running")
def test_llama_understands_new_messages():
    cases = [(text, label) for label, texts in NEW.items() for text in texts]
    taught = {t for texts in reader.EXAMPLES.values() for t in texts}
    assert not taught & {text for text, _ in cases}
    wrong = [(text, label, got) for text, label in cases if (got := reader.read(text)) != label]
    print(f"\nunderstood {60 - len(wrong)} of 60; wrong: {wrong}")
    assert len(wrong) <= 9, wrong                                                  # at least 85% right
    assert not [w for w in wrong if w[1] == "coming" and w[2] == "cancel"], wrong   # the dangerous mistake
