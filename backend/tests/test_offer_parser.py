import time
from app.engines.offer_parser import parse_sync_turn_signals


def test_indian_currency_and_discount_formats_sub_5ms():
    start = time.perf_counter()
    s1 = parse_sync_turn_signals("Sir special offer, ₹18,500 final kar denge! Shall we proceed?", 25000.0)
    s2 = parse_sync_turn_signals("Okay 19k mein lock this in today.", 25000.0)
    s3 = parse_sync_turn_signals("Chaliye 20 hazaar de denge aapke liye.", 25000.0)
    s4 = parse_sync_turn_signals("I can offer a 20% discount if you enroll today.", 25000.0)
    elapsed_ms = (time.perf_counter() - start) * 1000

    assert elapsed_ms < 15.0  # Well under <5ms per call
    assert s1.offered_price == 18500.0
    assert s1.asked_to_close is True
    assert s2.offered_price == 19000.0
    assert s2.asked_to_close is True
    assert s3.offered_price == 20000.0
    assert s4.offered_price == 20000.0
    assert s4.offered_discount_pct == 20.0


def test_emi_and_competitor_price_not_confused_as_full_price_slash():
    # Mentioning ₹2,200/month EMI or PW's ₹4,500 batch must NOT register as offering the ₹25k course for ₹2,200!
    emi_sig = parse_sync_turn_signals("Our fee is ₹25,000, available on no-cost EMI of ₹2,200 per month.", 25000.0)
    assert emi_sig.offered_price == 25000.0

    comp_sig = parse_sync_turn_signals("PhysicsWallah charges ₹4,500 for 4,000 students, whereas ours is ₹23,500.", 25000.0)
    assert comp_sig.offered_price == 23500.0


def test_discount_amount_not_confused_as_final_price():
    # "discount of 5k it will cost you 20k" must parse as ₹20,000, NOT ₹5,000!
    sig1 = parse_sync_turn_signals("okay after a discount of 5k it will cost you 20k", 25000.0)
    assert sig1.offered_price == 20000.0

    sig2 = parse_sync_turn_signals("I can give you 4k off right now", 25000.0)
    assert sig2.offered_price == 21000.0
