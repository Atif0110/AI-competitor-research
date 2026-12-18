"""Offline concept matching and conservative, inspectable evidence checks."""
import math
import re
from urllib.parse import urlparse

# Deliberately small. Do not collapse measurements with related but different
# meanings (e.g. revenue and profit, customers and active users).
_GROUPS = (
    "price prices cost costs pricing fee fees charge charges",
    "competitor competitors rival rivals alternative alternatives",
    "employee employees staff workforce headcount",
    "churn attrition", "customer customers client clients",
    "refund refunds reimbursement reimbursements",
    "discount discounts rebate rebates",
    "yearly annual annually", "monthly month", "latency delay delays",
    "decline declined decrease decreased fell reduced reduction drop dropped",
    "increase increased growth rose grew rise", "heat temperature temperatures",
    "carbon co2", "efficacy effectiveness", "speed velocity",
)
_CONCEPT = {term: group.split()[0] for group in _GROUPS for term in group.split()}


def concepts(words):
    return {_CONCEPT[t] for t in words if t in _CONCEPT}


def similarity(left, right):
    return len(left & right) / math.sqrt(len(left) * len(right)) if left and right else 0.


_VALUE = re.compile(r"(?P<currency>[$€£₹])\s*\d+(?:[.,]\d+)*|\d+(?:\.\d+)?%")


def conflicts(passages):
    """Flag same wording with a different amount, keeping periods and entities."""
    seen = {}
    for p in passages:
        values = list(_VALUE.finditer(p.text))
        if len(values) != 1:
            continue
        match = values[0]
        frame = _VALUE.sub(match["currency"] or "%", p.text.casefold()).strip(" .")
        if len(frame.split()) < 4:
            continue
        amount = match[0].replace(" ", "")
        other, value = seen.setdefault(frame, (p.ref, amount))
        if other != p.ref and value != amount:
            yield f"{value} [{other}] and {amount} [{p.ref}] appear in similar claims. Check dates, units and scope."


def source_signals(citation, passages):
    """Provenance signals, not a probability that a source is correct."""
    url = urlparse(citation.url)
    host = (url.hostname or "").removeprefix("www.")
    signals = []
    if citation.title.strip() and citation.title != citation.url:
        signals.append("Named document")
    if host in {"doi.org", "arxiv.org"} and url.path.strip("/"):
        signals.append("Research identifier")
    elif host.endswith((".gov", ".edu", ".gov.in", ".ac.uk", ".ac.in")):
        signals.append("Institutional domain")
    if re.search(r"\b(?:19|20)\d{2}\b", citation.heading):
        signals.append("Dated record")
    if any(p.ref == citation.ref for p in passages):
        signals.append("Quoted in brief")
    return signals


def consistent_claim(body, evidence):
    """Reject unanchored amounts, obvious polarity flips and reversed changes."""
    def direction(text):
        return concepts(re.findall(r"\w+", text.lower())) & {"decline", "increase"}

    def negative(text):
        return bool(re.search(r"\b(?:no|never|not|without|cannot)\b|n['’]t\b", text, re.I))

    def amounts(text):
        return set(re.findall(r"[$£€₹]?\d+(?:[.,]\d+)*%?", re.sub(r"([$£€₹])\s+", r"\1", text)))

    required = amounts(body)
    for source in evidence:
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", source):
            if required - amounts(sentence) or negative(body) != negative(sentence):
                continue
            if direction(body) and direction(sentence) and direction(body) != direction(sentence):
                continue
            yield sentence
