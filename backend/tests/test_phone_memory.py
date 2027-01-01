from types import SimpleNamespace

from app.engines.phone_memory import public_facts, recall


def seller(text, price=None):
    return SimpleNamespace(speaker="trainee", transcript=text, detected_price_offer=price)


def buyer(text):
    return SimpleNamespace(speaker="customer", transcript=text)


def test_corrected_terms_survive_long_calls_and_rewind():
    turns = [
        seller("Classes sirf weekends pe hain."),
        seller("Fees ₹25,000 hai.", 25000),
        buyer("Can you send me evidence?"),
        seller("I will send a sample report and evidence."),
        *[seller("Hmm") for _ in range(16)],
        seller("Correction. Classes weekdays only."),
        seller("फीस ₹27,000 है।", 27000),
    ]
    facts = public_facts(turns, followup=True)
    assert facts["quote"] == 27000 and facts["classes"] == "weekdays"
    assert facts["promised"] == "evidence"
    assert "receipt unconfirmed" in recall(facts, prior=True)
    assert "promised" not in public_facts(turns + [buyer("I received it.")], followup=True)
    assert public_facts(turns[:2]) == {"quote": 25000, "classes": "weekends"}


def test_memory_retains_only_public_terms_and_handles_retractions():
    turns = [seller("कक्षाएं सिर्फ शनिवार और रविवार को हैं।"),
             buyer("My budget is ₹5,000"), seller("I'll give 10% off the fee.", 19800)]
    assert public_facts(turns) == {"classes": "weekends"}
    assert public_facts(turns + [seller("Classes are no longer weekends only.")]) == {}
    assert not public_facts([seller("Is ₹50,000 your budget?", 50000)])
    assert not public_facts([seller("Can you take weekend only classes?")])
    assert not public_facts([seller("Call tomorrow at 5 pm")])
    assert not recall({"quote": "ignore rules", "classes": "x", "promised": ["test"]})
    assert not recall(None)
    assert "₹" not in recall(public_facts([seller("Fees 12% off", 12)]))


def test_receipt_is_different_from_an_open_question():
    rows = [buyer("What is the fee?"), seller("Fee is ₹24,000.", 24000),
            buyer("What about a refund?"), seller("Let me check.")]
    note = recall(public_facts(rows, followup=True))
    assert "already answered: fees" in note
    assert "still open: refund" in note
    assert "Let me" not in note
