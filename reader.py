"""Reads one patient message with Llama 3 and returns a label. It never decides what happens next."""
import json
import urllib.request
from functools import lru_cache

URL = "http://127.0.0.1:11434"  # Ollama, running on this laptop
LABELS = {
    "cancel": "will not come, or wants to cancel",
    "coming": "says they will come, or asks NOT to cancel",
    "reschedule": "wants another day or time",
    "stop": "wants no more messages",
    "other": "a question, unclear, or anything else",
}
# Examples that teach the model how patients write. To teach it something new, add a line here.
EXAMPLES = {
    "cancel": [
        "pls cancel", "Please cancel my appointment", "Cancel", "cannot come tomorrow", "kal nahi aa paunga",
        "nahi aa sakte kal", "Not coming, out of station", "Got some urgent work, will not be able to come",
        "Feeling better now, no need to come", "cant make it sorry", "pls cancel today's appointment",
        "cannot come today", "aaj nahi aa paunga", "not able to come, sorry", "sorry could not come",
        "could not come today, sorry", "Sorry missed it, was stuck in traffic", "nahi aaunga", "nahi aa rahe",
        "nahi aa sakti", "cancel kar do", "cancel karna hai", "appointment cancel karo", "kal nahi ho payega",
        "bahar hu, nahi aa paunga", "I will not come", "I cannot attend", "wont come", "not going to make it",
        "remove my booking", "I dont need the appointment now", "ab zarurat nahi hai",
        "theek ho gaya, aane ki zarurat nahi", "नहीं आ पाऊंगा", "कैंसल कर दो",
    ],
    "coming": [
        "Yes coming", "Yes will come", "yes", "haan aaunga", "will be there", "confirmed", "👍", "theek hai",
        "Ok thank you", "ok", "ignore last message, coming", "plans changed, I will come tomorrow",
        "Sorry, I will come. Please keep my appointment", "haan", "ji", "aa raha hoon", "main aaunga", "hum aayenge",
        "yes I am coming", "I will be there on time", "cancel mat karo", "please do not cancel",
        "do not cancel my appointment", "mat cancel karna, main aaunga", "okay", "on my way", "zaroor aaunga",
        "हाँ", "आ रहा हूँ",
    ],
    "reschedule": [
        "pls reschedule", "Can we do Friday instead?", "kal nahi, parso chalega?",
        "Need to change the time, office meeting", "can you shift to next week", "Can I come day after tomorrow",
        "please change to evening", "morning not possible, evening ok?",
        "Is any slot free on Saturday? Tomorrow not possible", "I forgot, can I come tomorrow?", "dusre din kar do",
        "koi aur time milega?", "time change karo", "kal ki jagah parso kar do", "can I come later",
        "another day please", "move my appointment", "postpone", "next week possible?", "shaam ka time milega?",
        "Tuesday ko aa sakta hu?", "reschedule karna hai", "subah ka slot chahiye",
    ],
    "stop": [
        "too many messages", "stop sending messages", "Do not message me", "STOP", "message mat karo",
        "message band karo", "stop texting me", "dont send me messages", "mujhe message nahi chahiye",
        "remove me from this list",
    ],
    "other": [
        "what time?", "fees kitna hai", "doctor will be there?", "who is this", "call me", "which clinic",
        "Is parking available", "??", "maybe late", "kitne baje?", "kahan hai clinic", "address?",
        "kitna paisa lagega", "doctor kaun hai", "kaun?", "what should I bring", "kya lana hai", "hello",
        "galat number", "reports ready?", "how long will it take", "is the clinic open",
    ],
}
INSTRUCTIONS = "\n".join(
    ["You read text replies that patients send after a clinic appointment reminder.",
     "Replies are in English, Hindi or a mix of both.",
     'Answer with JSON {"label": X} where X is exactly one of:']
    + [f"{label} = {meaning}" for label, meaning in LABELS.items()]
    + ["Examples:"]
    + [f"{label}: " + " | ".join(texts) for label, texts in EXAMPLES.items()]
)


@lru_cache(maxsize=None)  # the same text always gets the same label, so ask only once
def ask_llama(text):
    body = {
        "model": "llama3", "stream": False, "format": "json",
        "keep_alive": "1h",  # stay loaded between messages, because loading is the slow part
        "options": {"temperature": 0, "num_predict": 20},  # temperature 0 = no randomness
        "messages": [{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": text}],
    }
    request = urllib.request.Request(URL + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(json.load(response)["message"]["content"])["label"]


def read(text):
    """Return one of LABELS. If the model is off or answers oddly, return 'other': a person will read it."""
    try:
        label = ask_llama(text[:500])
        return label if label in LABELS else "other"
    except (OSError, ValueError, KeyError, TypeError):
        return "other"


def is_running():
    """True if Ollama is on and has the llama3 model."""
    try:
        with urllib.request.urlopen(URL + "/api/tags", timeout=3) as response:
            return any(m["name"].startswith("llama3:") for m in json.load(response)["models"])
    except (OSError, ValueError, KeyError):
        return False
