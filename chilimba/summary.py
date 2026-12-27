"""A short summary of a case, for a person who has to take over without reading the chat.

It is built from what the network wrote down, not by a model, so it can't make things up.
"""


def summarise(case, net):
    """Returns (heading, text) pairs, in the order a person would ask for them."""
    if not case.ref:
        return []
    money = f"K{case.amount:,}"
    rows = [("The problem", f"{case.customer} says they paid {money} for {case.pupil} (payment {case.ref}), "
                            "but the school never got it.")]
    if case.found:
        rows.append(("The records", ". ".join(f"{name}: {said}" for name, said in case.found.items()) + "."))
    if case.tried:
        rows.append(("What agents said", _what_they_said(case)))
    frozen = [e["to"] for e in net.log if e["text"].startswith("Froze")]
    if frozen:
        rows.append(("Watch out", f"Somebody used {frozen[0]}'s stolen key, so check anything it "
                                  "said before it was frozen."))
    if case.status == "closed":
        rows.append(("Where it stands", "Closed. " + (
            "The parent typed the wrong pupil number, so the money was stuck. It was moved to the right pupil"
            if case.moved else "The payment record already said paid, and only the receipt was missing")
            + ". The payment record and the fee book now match."))
    if case.status == "with a person":
        rows.append(("Why you are needed", case.handed_over or _who_is_stopped(net)))
        rows.append(("What to do", _next_step(case, net)))
    return rows


def _what_they_said(case):
    """One sentence for each kind of answer. A lie is never replaced by something said later."""
    said = {}
    for name, resolved, honest in case.tried:
        if name not in said or said[name][1]:
            said[name] = (resolved, honest)
    endings = {(True, False): "said \"resolved\", and that was a lie.",
               (True, True): "said \"resolved\", and the records agree.",
               (False, True): "said it can't fix this."}
    lines = []
    for answer, ending in endings.items():
        names = [name for name, given in said.items() if given == answer]
        if names:
            lines.append(f"{' and '.join(names)} {ending}")
    return " ".join(lines)


def _who_is_stopped(net):
    names = [m.name for m in net.members.values() if m.stopped]
    return f"{' and '.join(names) or 'An agent'} can't work right now, so the team is incomplete."


def _next_step(case, net):
    payment = case.found.get("Payments", "")
    frozen = [m.name for m in net.members.values() if m.key_problem]
    if frozen:
        return f"Give {frozen[0]} a new key, then run the case again."
    if payment == "Not found":
        return (f"Ask {case.customer} for proof of payment {case.ref}. If there is none, "
                "turn the complaint down.")
    if " went to " in payment:
        return f"Ask {payment.split(' went to ')[1]} to send the money back to {case.customer}."
    if payment.endswith("is stuck"):
        number = case.found.get("Pupil list", "").removeprefix("Number is ")
        return (f"Ask the payment company to send K{case.amount:,} to pupil {number}."
                if number.startswith("ST-") else "Ask the school for the right pupil number.")
    return "Look at both records yourself, because no agent had enough trust for this case."
