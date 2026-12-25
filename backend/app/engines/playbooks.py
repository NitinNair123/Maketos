"""Built-in Flagship Indian Sales Playbooks (EdTech, B2B SaaS, FinTech SMB) + Quick Custom Product helper."""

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

FLOWSYNC_CRM_PLAYBOOK = {
    "name": "FlowSync Ops CRM — Annual B2B Team Plan",
    "category": "B2B SaaS",
    "selling_price": 60000.0,
    "currency": "INR",
    "short_description": (
        "Unified B2B lead pipeline, WhatsApp Business automation, GST quote-to-invoice sync, "
        "and real-time team SLA tracking for Indian SMB sales and operations teams up to 25 seats."
    ),
    "target_buyer_summary": (
        "Founders, Sales VPs, and Operations Heads at 10–100 person Indian SMBs replacing chaotic "
        "Excel + WhatsApp workflows or over-complex enterprise CRMs like Zoho CRM Plus."
    ),
    "verified_facts_json": {
        "key_usp": "7-day white-glove migration SLA from Excel/Zoho with 99.9% uptime and 2-hour India support response",
        "migration_sla": "7-day guided data migration SLA with zero lead downtime",
        "uptime_sla": "99.9% uptime SLA hosted on India-region servers with automated daily backups",
        "trial_policy": "14-day guided live pilot for up to 10 reps before annual commitment",
        "refund_policy": "30-day pro-rata refund guarantee if written onboarding milestones are not met",
        "risk_reversal": "14-day guided pilot + 30-day onboarding SLA refund guarantee",
        "pricing": {
            "annual_plan": "₹60,000/year flat for up to 25 team seats (₹200/seat/month effective)",
            "quarterly_option": "₹16,500/quarter flexible billing with zero per-workflow add-on fees",
            "setup_fee": "₹0 onboarding or migration fee on the Annual Team Plan",
        },
        "competitors": [
            {
                "name": "Zoho CRM Plus",
                "typical_price": 32000,
                "tradeoff": "Per-seat add-ons, steep admin setup, and slow ticket-only support",
            },
            {
                "name": "Excel + WhatsApp Manual",
                "typical_price": 0,
                "tradeoff": "Zero audit trail, leaked follow-ups, and 6+ hours/week spent on manual reporting",
            },
        ],
        "common_misconceptions": [
            "Switching CRMs mid-quarter will disrupt active customer deals for weeks",
            "Field and inside-sales reps refuse to update another complex CRM tool",
            "Hidden per-user and WhatsApp automation charges double the quoted annual price",
        ],
        "objection_tree": {
            "price_vs_zoho": "Zoho starts cheaper per seat but charges extra for WhatsApp sync, workflow automation, and priority migration.",
            "status_quo_excel": "Manual Excel + WhatsApp costs zero software fees but leaks 10-15% of inbound leads and 6 hours/week in reporting.",
            "migration_risk": "Our 7-day migration SLA assigns a dedicated implementation engineer so live pipelines never pause.",
        },
        "system_prompt_facts": [
            "Annual Team Plan is ₹60,000/year flat for up to 25 seats with zero hidden setup fees.",
            "Includes 7-day migration SLA, 99.9% uptime SLA, 2-hour support response, and 14-day guided pilot.",
            "30-day written refund guarantee applies if onboarding milestones are missed.",
        ],
    },
    "inferred_assumptions_json": {},
    "is_builtin_template": True,
}

SHIELDPAY_POS_PLAYBOOK = {
    "name": "ShieldPay Smart POS & Instant Settlement",
    "category": "FinTech (SMB Payments)",
    "selling_price": 18000.0,
    "currency": "INR",
    "short_description": (
        "All-in-one 4G + Wi-Fi smart payment terminal with T+0 instant bank settlement 365 days a year, "
        "0% MDR on UPI QR/dynamic UPI, tap-to-pay cards, EMI checkout, and GST receipt sync."
    ),
    "target_buyer_summary": (
        "Retail store owners, multi-counter clinics, pharmacies, and restaurant operators comparing "
        "basic QR soundboxes (₹3,600/yr) and legacy bank EDC machines (₹28,000/yr)."
    ),
    "verified_facts_json": {
        "key_usp": "T+0 instant bank settlement 365 days a year with 0% MDR on UPI and zero monthly rental",
        "settlement_speed": "T+0 instant settlement to merchant bank account including Sundays and bank holidays",
        "upi_pricing": "0% MDR on all static and dynamic UPI payments",
        "card_pricing": "1.1% debit card / 1.75% credit card MDR with ₹0 hidden monthly terminal rental",
        "trial_policy": "14-day risk-free live store trial with 24-hour doorstep terminal swap warranty",
        "risk_reversal": "14-day risk-free store trial + 24-hour doorstep hardware replacement guarantee",
        "pricing": {
            "annual_bundle": "₹18,000/year all-inclusive Smart POS terminal, 4G SIM, and thermal paper rolls",
            "monthly_option": "₹1,650/month zero-deposit plan with instant activation in 24 hours",
        },
        "competitors": [
            {
                "name": "Generic QR Soundbox",
                "typical_price": 3600,
                "tradeoff": "No card tap-to-pay or EMI checkout, and T+1/T+2 bank settlement delays",
            },
            {
                "name": "Legacy Bank EDC",
                "typical_price": 28000,
                "tradeoff": "Heavy security deposit, 3-day weekend settlement hold, and slow branch support",
            },
        ],
        "common_misconceptions": [
            "Smart POS terminals lock merchant cash for 2-3 days over weekends and holidays",
            "Hidden monthly SIM rentals, paper charges, and surprise MDR slabs eat into store margins",
            "A cheap QR soundbox handles all customer payment needs without losing high-ticket card sales",
        ],
        "objection_tree": {
            "soundbox_cheaper": "Soundboxes miss high-ticket credit card and no-cost EMI buyers who spend 2.3x more per basket.",
            "settlement_hold": "ShieldPay settles T+0 in under 15 minutes 365 days a year, unlike legacy bank EDCs that hold weekend funds.",
            "hardware_downtime": "24-hour doorstep swap warranty ensures a billing counter is never stuck during peak hours.",
        },
        "system_prompt_facts": [
            "Smart POS bundle is ₹18,000/year all-inclusive (or ₹1,650/month) with ₹0 security deposit.",
            "Offers T+0 instant settlement 365 days, 0% MDR on UPI, 14-day store trial, and 24-hour swap warranty.",
        ],
    },
    "inferred_assumptions_json": {},
    "is_builtin_template": True,
}

BUILTIN_PLAYBOOKS: list[dict] = [
    FLAGSHIP_JEE_PLAYBOOK,
    FLOWSYNC_CRM_PLAYBOOK,
    SHIELDPAY_POS_PLAYBOOK,
]

