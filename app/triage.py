"""Rule-based triage engine. Runs fully offline: no LLM, no network, no model download.

Pipeline:  normalise text -> score categories -> detect sentiment -> decide priority
           -> route to a team -> fill a reply template.
Every step is a plain, inspectable rule, so a wrong answer can be traced and fixed.
"""
from __future__ import annotations

import re

from .schema import MAX_CHARS, TriageResult


def _c(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I)


# --------------------------------------------------------------------------- categories
# (regex, weight). Each rule counts once per ticket; the category with the most weight wins.
CATEGORY_RULES: dict[str, list[tuple[re.Pattern, float]]] = {
    "Billing": [
        (_c(r"charged (me )?twice|double[- ]?charg|billed twice|two (identical )?charges|charged two"), 5),
        (_c(r"over-?charg"), 4),
        (_c(r"debited|deducted|money (was )?taken"), 4),
        (_c(r"refund"), 3),
        (_c(r"unauthori[sz]ed (charge|transaction|payment)|never authori[sz]ed|(did not|didn'?t) make"), 3),
        (_c(r"coupon|promo code|promo|voucher|discount"), 4),
        (_c(r"invoice|receipt|statement"), 2),
        (_c(r"\bcharge[ds]?\b"), 2),
        (_c(r"\bbill(ing|ed)?\b"), 2),
        (_c(r"card (was )?declined|transfer|transaction|\bbank\b"), 2),
        (_c(r"delivery fee|\bfees?\b"), 2),
        (_c(r"cancel\w* (my )?subscription"), 3),
        (_c(r"subscription|\bplans?\b|premium|upgrade|downgrade"), 1.5),
        (_c(r"payment|\bpaid\b|\bpay\b"), 1.5),
        (_c(r"revers(e|ed|al)"), 1.5),
    ],
    "Bug report": [
        (_c(r"crash(es|ed|ing)?"), 4),
        (_c(r"\bbugs?\b"), 4),
        (_c(r"website (is )?down|site (is )?down|\b50\d error|shows a 50\d"), 4),
        (_c(r"not working|doesn'?t work|stopped working|won'?t (load|open|work)"), 3.5),
        (_c(r"freez(e|es|ing)|frozen"), 3.5),
        (_c(r"glitch"), 3.5),
        (_c(r"blank screen|white screen"), 3.5),
        (_c(r"something went wrong"), 3),
        (_c(r"not respond|unresponsive|(doesn'?t|does not) respond"), 3),
        (_c(r"\berrors?\b"), 2.5),
        (_c(r"\bslow\b|laggy|\blag\b|takes (more than|too long)|time[- ]?out|timing out"), 2.5),
        (_c(r"\bbutton\b|\bload(s|ing)?\b"), 1),
    ],
    "Account": [
        (_c(r"hack(ed)?|compromised|data (breach|leak)|breach|accessed my account|login from|(someone|somebody) (has |have )?(accessed|logged)"), 4),
        (_c(r"delete my (account|data)|close my account"), 4),
        (_c(r"password|passcode|\bpin\b"), 3.5),
        (_c(r"locked( out)?|suspended|deactivat"), 3.5),
        (_c(r"two-?factor|\b2fa\b|\botp\b|verification code"), 3.5),
        (_c(r"log ?in|sign ?in|logged out"), 3),
        (_c(r"e-?mail address|phone number|username|\bprofile\b"), 2),
        (_c(r"\breset\b|verify|verification"), 2),
        (_c(r"\baccount\b"), 1.5),
        (_c(r"loyalty|reward points|\bpoints\b"), 2),
    ],
    "Order issue": [
        (_c(r"missing (item|from)|was missing|without the|wrong item|received (a|the) wrong|instead of"), 4),
        (_c(r"never (arrived|got|received)|didn'?t arrive|did not arrive|not (been )?(delivered|arrived)"), 4),
        (_c(r"food poisoning|got (really )?sick after|poison"), 4),
        (_c(r"package|parcel|shipment|shipping|shipp?(ed|s)\b|tracking"), 3),
        (_c(r"allerg|peanut"), 3),
        (_c(r"deliver(y|ed|ies|ing)?\b|dispatch"), 2.5),
        (_c(r"\bcold\b|stale|soaked|spilled|damaged|leaking"), 2.5),
        (_c(r"cancel(l)?ed"), 2.5),
        (_c(r"\b(late|delayed|delay)\b"), 2),
        (_c(r"rider|driver|courier"), 2),
        (_c(r"replacement|exchange|\breturn(ed)?\b"), 1.5),
        (_c(r"burger|pizza|fries|meal|food|drink|wrap|outlet|restaurant|jacket|parcel"), 1.5),
        (_c(r"\border(s|ed)?\b"), 1),
    ],
    "Feature request": [
        (_c(r"feature request|suggestion|\bsuggest\b"), 4),
        (_c(r"would be (great|nice|helpful|awesome)|it'?d be (great|nice)|that'?d be"), 3.5),
        (_c(r"please add|can you add|could you (please )?add|add (a|an|support|the)\b"), 3.5),
        (_c(r"dark mode"), 3),
        (_c(r"\bwish\b|i'?d love (it )?if|option to|way to"), 2.5),
        (_c(r"\bexport\b"), 2),
    ],
}

GRATITUDE = _c(r"thank(s| you)|appreciate|great (service|job|app|support)|love (the|this|your)|wonderful|keep it up")
COMPLAINT = _c(r"\b(but|still|not|never|wrong|missing|didn'?t|can'?t|cannot|won'?t|doesn'?t|problem|charged twice)\b")

# --------------------------------------------------------------------------- sentiment
ANGRY = [
    _c(p)
    for p in (
        r"unacceptable|furious|outrag|livid|appalling|pathetic|incompetent",
        r"\bworst\b|terrible|horrible|awful|ridiculous|disgust",
        r"useless|fed up|never again|sick of|\bscam\b|\brude\b",
        r"!{2,}",
        r"switch(ing)? to (another|a different)",
    )
]
FRUSTRATED = [
    _c(p)
    for p in (
        r"frustrat|annoy|disappoint|not happy|unhappy|upset",
        r"\bagain\b|\bstill\b|(second|third|fourth) time",
        r"\bwait(ing|ed)\b|ignored|nobody|no one|no (response|reply)",
        r"\bkeeps\b|keep (getting|happening|failing|crashing)|every time|\burgent(ly)?\b|\basap\b",
        r"why (is|does|did|do)\b|worried|stuck|confus|\bserious\b",
    )
]
POSITIVE = [
    _c(p)
    for p in (
        r"thank(s| you)|appreciate",
        r"\bgreat\b|\blove\b|awesome|wonderful|excellent|amazing|fantastic",
        r"\bhelpful\b|pleased|happy with|keep it up|resolved",
    )
]


def _sentiment(text: str, category: str) -> str:
    a = sum(1 for p in ANGRY if p.search(text))
    f = sum(1 for p in FRUSTRATED if p.search(text))
    p = sum(1 for x in POSITIVE if x.search(text))
    if a >= 1:
        return "Angry"
    if f >= 1:
        return "Frustrated"
    if p >= 2 or (p >= 1 and category == "Other"):
        return "Positive"
    return "Neutral"


# --------------------------------------------------------------------------- priority
P1 = _c(
    r"hack(ed)?|compromised|data (breach|leak)|breach|unauthori[sz]ed|never authori[sz]ed|"
    r"(did not|didn'?t) (make|authori[sz]e)|fraud|(someone|somebody) (has |have )?(accessed|logged)|"
    r"login from (another|a different|unknown)|accessed my account|"
    r"food poisoning|got (really )?sick after|allerg|anaphyla|\breaction\b|hospital|poison|"
    r"down for (everyone|all)|(cannot|can'?t) place any orders|outage|everyone in (our|the) office"
)
URGENT = _c(
    r"urgent(ly)?|\basap\b|immediately|right away|as soon as possible|\btoday\b|by (tonight|tomorrow)|"
    r"before it ships|emergency|deadline|(can'?t|cannot) (access|log ?in|sign ?in)|locked out|"
    r"account (is )?locked|suspended"
)
MONEY_LOSS = _c(
    r"charged (me )?twice|double[- ]?charg|billed twice|two (identical )?charges|debited|deducted|"
    r"still (not|have not|haven'?t|hasn'?t|has not)|not (showing|credited|received)|pending for|"
    r"not active"
)
BUG_BLOCKING = _c(
    r"(crash|freez|blank screen|won'?t open)\w*.*(every time|immediately|always|since|after)|"
    r"(every time|immediately|since|after the (latest )?update).*(crash|freez|blank screen)|"
    r"(can'?t|cannot|unable to) (place|pay|checkout|check out|order|log|open|load)|something went wrong"
)
ORDER_FAILED = _c(
    r"never (arrived|got|received)|didn'?t arrive|did not arrive|not (been )?delivered|before it ships|"
    r"hours? late|waiting for (\d+|an?|two|three|several) hours?"
)
LOW_URGENCY = _c(r"\bminor\b|not critical|no rush|not urgent|when you get a chance|whenever you can")
QUESTION = _c(r"how (do|can|would) i|what('s| is) the difference|just wondering|is it possible|\bcurious\b")


def _priority(text: str, category: str, sentiment: str, gratitude_only: bool) -> str:
    if P1.search(text):
        return "P1"
    level = 3
    if URGENT.search(text):
        level = 2
    if category == "Billing" and MONEY_LOSS.search(text):
        level = 2
    if category == "Bug report" and BUG_BLOCKING.search(text):
        level = 2
    if category == "Order issue" and ORDER_FAILED.search(text):
        level = 2
    if category == "Feature request" or gratitude_only:
        level = 4
    elif QUESTION.search(text) and not COMPLAINT.search(text):
        level = 4
    elif LOW_URGENCY.search(text) and level == 3:
        level = 4
    if sentiment == "Angry" and level == 3:
        level = 2
    return f"P{level}"


# --------------------------------------------------------------------------- routing
TEAM_BY_CATEGORY = {
    "Billing": "Payments team",
    "Bug report": "Engineering",
    "Account": "Account support",
    "Order issue": "Fulfilment team",
    "Feature request": "Product team",
    "Other": "General support",
}


def _team(category: str, priority: str, text: str) -> str:
    if category == "Account" and priority == "P1":
        return "Security team"
    return TEAM_BY_CATEGORY[category]


# --------------------------------------------------------------------------- replies
ORDER_REF = re.compile(r"(?:order\s*(?:no\.?|number)?\s*|#)\s*#?(\d{3,})", re.I)
AMOUNT = re.compile(r"(?:[$₹€£]|rs\.?\s?)\s?\d[\d,]*(?:\.\d+)?", re.I)

OPENING = {
    "Angry": "I'm really sorry about this experience. It's not the standard we aim for.",
    "Frustrated": "Sorry for the trouble, and thanks for letting us know.",
    "Neutral": "Thanks for getting in touch.",
    "Positive": "Thank you so much for the kind words!",
}
CLOSING = {
    "P1": "I've escalated this as top priority, and a specialist will contact you within 1 hour.",
    "P2": "I've marked this as high priority and will confirm by email within one business day.",
    "P3": "You'll hear back from us by email within 2 business days.",
    "P4": "We'll get back to you by email within 3 to 5 business days.",
}


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.I) is not None


def _body(category: str, text: str) -> str:
    order = ORDER_REF.search(text)
    amount = AMOUNT.search(text)
    o = f" for order #{order.group(1)}" if order else ""
    a = f" of {amount.group(0).strip()}" if amount else ""

    if category == "Billing":
        if _has(r"unauthori|never authori|did not make|didn'?t make|fraud", text):
            return f"I've flagged the charge{a} as possibly unauthorised, and our payments team will review it and start a reversal if it isn't yours."
        if _has(r"twice|double|two (identical )?charges|billed twice", text):
            return f"I've flagged the duplicate charge{a}{o} for a refund. You don't need to do anything else."
        if _has(r"debited|deducted", text):
            return f"I've asked our payments team to trace the amount{a} that was taken from your account and either complete the payment or return it."
        if _has(r"refund", text):
            return f"I've asked our payments team to check the status of your refund{a}{o} and share the exact date it will reach you."
        if _has(r"coupon|promo|voucher|discount", text):
            return "I've asked our payments team to check why your code was rejected. If it should have worked, we'll apply the discount manually."
        if _has(r"invoice|receipt", text):
            return "I've asked our payments team to send the invoice for your payment to this email address."
        if _has(r"over-?charg|fee", text):
            return f"I've asked our payments team to review the extra fee{a}{o} and refund anything charged in error."
        if _has(r"cancel", text):
            return "I've passed your cancellation request to our payments team. You won't be billed again once it's processed."
        return f"I've passed this to our payments team to look into{o}."
    if category == "Account":
        if _has(r"hack|compromis|breach|accessed my account|login from|someone (has )?accessed|unauthori", text):
            return "Please change your password now and sign out of all devices if you can. Our security team is reviewing your account activity."
        if _has(r"delete my (account|data)|close my account", text):
            return "I've passed your deletion request to our account team. We'll confirm by email once your account and data are removed."
        if _has(r"locked|suspended|deactivat", text):
            return "Our account team is reviewing why your account was restricted and will restore access as soon as it's verified."
        if _has(r"verification|2fa|two-?factor|otp", text):
            return "I've asked our account team to check why your verification code isn't reaching you and to help you sign in another way."
        if _has(r"password|reset", text):
            return "I've asked our account team to send you a fresh password reset link. Check your spam folder if it doesn't show up."
        return "I've passed this to our account team, who will take care of it."
    if category == "Bug report":
        if _has(r"crash|freez|blank screen|won'?t open", text):
            return "I've shared this with our engineers along with your details. If you can tell us your device and app version, it will help them fix it faster."
        if _has(r"slow|lag|time[- ]?out", text):
            return "I've shared the slowness with our engineers so they can investigate. Thanks for the detail."
        return "I've logged this as a bug for our engineers, with the details you sent."
    if category == "Order issue":
        if _has(r"poison|allerg|peanut|sick|reaction", text):
            return "This is a health and safety matter and our fulfilment team is investigating right now. Please seek medical help if anyone is unwell."
        if _has(r"never (arrived|got|received)|didn'?t arrive|did not arrive|not (been )?(delivered|arrived)", text):
            return f"I've asked our fulfilment team to trace your order{o} and either locate it or send a replacement or refund."
        if _has(r"missing|without the|wrong item|wrong|instead of", text):
            return f"I've asked our fulfilment team to sort out the problem with your order{o}, with a replacement or a refund for what was affected."
        if _has(r"cancel", text):
            return f"I've asked our fulfilment team why your order{o} was cancelled. If you were charged, it will be refunded."
        if _has(r"late|delay|tracking|cold|soaked|damaged|rude", text):
            return f"I've shared this with our fulfilment team so they can review the delivery{o}."
        return f"I've passed this to our fulfilment team to look into{o}."
    if category == "Feature request":
        return "I've shared your suggestion with our product team. We read every request when planning what to build next."
    # Other
    if _has(r"thank|appreciate|love|great|wonderful", text):
        return "I've passed your message on to the team. It made our day."
    return "I've passed your message to the right person and they'll follow up with you."


def build_reply(category: str, priority: str, sentiment: str, text: str, gratitude_only: bool) -> str:
    if gratitude_only:
        return f"Hi,\n\n{OPENING['Positive']} {_body('Other', text)}\n\nBest,\nSupport team"
    opening = OPENING[sentiment]
    close = "" if category == "Feature request" else " " + CLOSING[priority]
    return f"Hi,\n\n{opening} {_body(category, text)}{close}\n\nBest,\nSupport team"


# --------------------------------------------------------------------------- main entry
def _normalise(subject: str, body: str) -> str:
    text = f"{subject}. {body}" if subject else body
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", text).strip()[: MAX_CHARS + 220]


def triage(subject: str, body: str) -> TriageResult:
    text = _normalise(subject or "", body or "")
    scores: dict[str, float] = {}
    hits: dict[str, list[str]] = {}
    for cat, rules in CATEGORY_RULES.items():
        scores[cat] = 0.0
        hits[cat] = []
        for pat, weight in rules:
            m = pat.search(text)
            if m:
                scores[cat] += weight
                hits[cat].append(m.group(0).strip().lower())

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best, best_score = ranked[0]
    second_score = ranked[1][1]

    gratitude_only = bool(GRATITUDE.search(text)) and not COMPLAINT.search(text) and best != "Feature request"
    if gratitude_only or best_score < 2.5:
        category = "Other"
        confidence = 0.55 if best_score < 2.5 else 0.8
        signals = ["gratitude"] if gratitude_only else []
    else:
        category = best
        confidence = best_score / (best_score + second_score + 1.5)
        signals = hits[best][:5]

    sentiment = _sentiment(text, category)
    priority = _priority(text, category, sentiment, gratitude_only)
    if P1.search(text):
        m = P1.search(text)
        signals.append(f"urgent: {m.group(0).strip().lower()}")
    team = _team(category, priority, text)
    reply = build_reply(category, priority, sentiment, text, gratitude_only)

    return TriageResult(
        category=category,
        priority=priority,
        sentiment=sentiment,
        team=team,
        reply=reply,
        confidence=round(min(confidence, 0.99), 2),
        signals=signals[:8],
    )
