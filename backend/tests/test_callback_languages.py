"""Representative callback phrases and conservative rejection behavior in each mode."""

import pytest

from app.engines.conversation_engine import finish_accepted_callback, is_callback_offer


@pytest.mark.parametrize("language, offer, reply, expected, rejection", [
    ("english", "Would tomorrow at 6 pm work for a short call?", "Tomorrow at 6 pm works, but what's the fee?", "Tomorrow at 6 pm works.", "Tomorrow doesn't work, but what is the fee?"),
    ("hinglish", "Kal call kar sakta hoon?", "Haan, theek hai, lekin fees kya hai?", "Haan, theek hai.", "Nahi chalega, lekin fees kya hai?"),
    ("hindi", "क्या मैं कल फोन करूँ?", "ठीक है, लेकिन फीस कितनी है?", "ठीक है.", "नहीं चलेगा, लेकिन फीस कितनी है?"),
    ("tamil", "நாளை அழைக்கலாமா?", "சரி, ஆனால் கட்டணம் எவ்வளவு?", "சரி.", "முடியாது, ஆனால் கட்டணம் எவ்வளவு?"),
    ("telugu", "రేపు కాల్ చేయవచ్చా?", "సరే, కానీ ఫీజు ఎంత?", "సరే.", "కుదరదు, కానీ ఫీజు ఎంత?"),
    ("kannada", "ನಾಳೆ ಕರೆ ಮಾಡಬಹುದೇ?", "ಸರಿ, ಆದರೆ ಶುಲ್ಕ ಎಷ್ಟು?", "ಸರಿ.", "ಸಾಧ್ಯವಿಲ್ಲ, ಆದರೆ ಶುಲ್ಕ ಎಷ್ಟು?"),
    ("bengali", "কাল ফোন করতে পারি?", "ঠিক আছে, কিন্তু ফি কত?", "ঠিক আছে.", "চলবে না, কিন্তু ফি কত?"),
    ("marathi", "उद्या फोन करू का?", "ठीक आहे, पण फी किती?", "ठीक आहे.", "चालणार नाही, पण फी किती?"),
    ("gujarati", "કાલે ફોન કરું?", "ઠીક છે, પણ ફી કેટલી?", "ઠીક છે.", "નહીં ચાલે, પણ ફી કેટલી?"),
    ("malayalam", "നാളെ വിളിക്കാമോ?", "ശരി, പക്ഷേ ഫീസ് എത്ര?", "ശരി.", "പറ്റില്ല, പക്ഷേ ഫീസ് എത്ര?"),
    ("punjabi", "ਕੱਲ੍ਹ ਫੋਨ ਕਰਾਂ?", "ਠੀਕ ਹੈ, ਪਰ ਫੀਸ ਕਿੰਨੀ ਹੈ?", "ਠੀਕ ਹੈ.", "ਨਹੀਂ ਚੱਲੇਗਾ, ਪਰ ਫੀਸ ਕਿੰਨੀ ਹੈ?"),
    ("odia", "କାଲି ଫୋନ କରିବି କି?", "ଠିକ୍ ଅଛି, କିନ୍ତୁ ଫିସ କେତେ?", "ଠିକ୍ ଅଛି.", "ଚଳିବ ନାହିଁ, କିନ୍ତୁ ଫିସ କେତେ?"),
])
def test_callback_language_examples(language, offer, reply, expected, rejection):
    assert is_callback_offer(offer, language)
    assert finish_accepted_callback(offer, reply, language) == expected
    assert finish_accepted_callback(offer, rejection, language) == rejection
    assert finish_accepted_callback("hello", reply, language) == reply


@pytest.mark.parametrize("language, offer, reply", [
    ("hindi", "कल फोन करूँ?", "ठीक है, लेकिन सिर्फ दस मिनट।"),
    ("tamil", "நாளை அழைக்கலாமா?", "சரி, ஆனால் பத்து நிமிடம் மட்டும்."),
    ("telugu", "రేపు కాల్ చేయవచ్చా?", "సరే, కానీ పది నిమిషాలు మాత్రమే."),
    ("english", "Would tomorrow at 6 pm work for a short call?", "Tomorrow at 6 pm works, but only for ten minutes. What is the price?"),
])
def test_scheduling_conditions_remain_intact(language, offer, reply):
    assert finish_accepted_callback(offer, reply, language) == reply


def test_hindi_callback_with_time_between_day_and_phone():
    assert is_callback_offer("क्या मैं कल शाम छह बजे फोन करूँ?", "hindi")
    assert not is_callback_offer("कल शाम छह बजे पढ़ाई करूँ? फोन अभी बंद है।", "hindi")
