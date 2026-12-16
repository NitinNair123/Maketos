"""Built-in Flagship Indian Sales Playbook (₹25,000 JEE Course) + Quick Custom Product helper."""

FLAGSHIP_JEE_PLAYBOOK = {
    "name": "RankBoost Live — 1-Year Online JEE Main & Advanced Batch",
    "category": "EdTech (India Inside Sales)",
    "selling_price": 25000.0,
    "currency": "INR",
    "short_description": (
        "12-month live online JEE preparation program with 1-on-1 evening mentor doubt rooms, "
        "weekly CBT mock tests with rank analytics, and printed modules couriered home."
    ),
    "target_buyer_summary": (
        "Class 11/12 science students and middle-class Indian parents comparing affordable mass batches "
        "(PhysicsWallah ₹4,500) vs expensive offline coaching (Allen/FIITJEE ₹1.4 Lakh)."
    ),
    "verified_facts_json": {
        "batch_size": "Max 45 students per live batch with 2-way mic doubt asking",
        "doubt_support": "Dedicated IIT/NIT mentor live video doubt room 6 PM - 11 PM daily",
        "refund_policy": "14-day no-questions-asked 100% fee refund window",
        "emi_options": "No-cost EMI at ₹2,200/month via UPI AutoPay or debit card",
        "competitors": [
            {"name": "PhysicsWallah (PW)", "typical_price": 4500, "tradeoff": "4,000+ students per chat, slow personal doubt resolution"},
            {"name": "Allen Digital", "typical_price": 78000, "tradeoff": "3x more expensive for online format"},
            {"name": "Local Offline Coaching", "typical_price": 120000, "tradeoff": "2 hours daily travel fatigue"},
        ],
        "common_misconceptions": [
            "Online JEE batches are just recorded videos where nobody solves doubts",
            "Without offline classroom pressure, students stop studying after 3 weeks",
            "Only ₹1.5 Lakh Kota institutes produce under-5,000 ranks",
        ],
    },
    "inferred_assumptions_json": {},
    "is_builtin_template": True,
}
