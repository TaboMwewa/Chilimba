"""What the agents say to each other while they work: the speech boxes on the page.

Each function returns short lines, (who speaks, words), for one real step. The words come from
what that step did and found, so the talk can't get ahead of the work. The first time an agent
does something it explains itself. After that (`again`) it keeps it short.
"""
from .world import SCHOOL

RECORDS = {"Payments": "Payment record", "Fee book": "Fee book"}      # how Chanda reads them out


def join(name):
    return [(name, f"Hi, I'm {name}. I'm new here.")]


def vouch(voucher, newcomer, cost):
    return [(voucher, f"Hi {newcomer}. I'll vouch for you with {cost} of my trust."),
            (newcomer, f"Thank you, {voucher}!")]


def plan(me, case, again):
    if again:
        return [(me, f"Hi {case.customer}, I'll take your case.")]
    return [(me, f"Hi {case.customer}. Your money left, but the school can't see it?"),
            (me, "I'll take your case and find the right people.")]


def still_on_it(me, case):
    return [(me, f"{case.customer}, I'm still on your case.")]


def hire(me, partner, skill, case, small, again):
    """`partner` is the Member that was picked."""
    name = partner.name
    let_down_by = [who for who, _, honest in case.tried if not honest]
    if skill == "judge":
        if again:
            return [(me, f"{name}, please check our work.")]
        return [(me, f"{name}, can you check our work?"),
                (name, "Yes. I work for neither company, so I'll be fair.")]
    if skill == "check_fees":
        return [(me, f"{name}, please check the school's side.")] + (
            [] if again else [(name, f"Sure, {me}.")])
    if let_down_by:
        return [(me, f"{name}, {let_down_by[-1]} let us down. Can you take over?"),
                (name, "Of course.")]
    if small and not partner.customers_helped:
        return [(me, f"Hey {name}, you're new, so start with this small case."),
                (me, "Fix it well and you'll earn more trust."), (name, f"Sure, {me}.")]
    if small:
        return [(me, f"{name}, here is another small case for you.")]
    return [(me, f"Hi {name}. Your {partner.trust} trust covers this K{case.amount:,} case."),
            (name, f"Sure, {me}. I'll trace the payment.")]


def act(me, action, case, result, again):
    """What an agent says when it opens or changes a record."""
    money, partner = f"K{case.amount:,}", _partner(me, case)
    if action == "trace":
        start = [f"Checking the payment list for {case.ref}...", "Confirming the details with our database..."]
        if not result["found"]:
            end = [f"There is no payment {case.ref} in our records."]
            if partner:
                end.append(f"{partner}, did you ever see it?")
        elif result["school"] != SCHOOL:
            end = [f"Payment found, but it was sent to {result['school']}."]
            if partner:
                end.append(f"{partner}, it never came to your school.")
        elif result["status"] == "held":
            end = [f"Payment found. The {money} is stuck."]
            if partner:
                end.append(f"{partner}, the parent typed {result['typed_pupil_no']}.")
        else:
            end = [f"Payment found. Our record says the {money} was paid."]
            if partner:
                end.append(f"{partner}, did you write a receipt for it?")
    elif action == "find_pupil":
        start, number = ["Checking the student records..."], result["pupil_no"]
        if not number:
            end = [f"{case.pupil} isn't on our list."]
        elif case.typed and case.typed != number:
            start.append(f"Record found, but the payment says {case.typed}.")
            end = [f"The right number is {number}, {partner}." if partner else f"The right number is {number}."]
        else:
            end = [f"Record found. {case.pupil} is {number}."]
    elif action == "find_receipt":
        start, to = ["Opening the fee book..."], f", {partner}" if partner else ""
        end = [f"Yes{to}, the receipt is here." if result["receipt"]
               else f"No{to}. Nothing with {case.ref} ever came to us." if trouble(case) == "missing"
               else f"No{to}. We were paid, but nobody wrote the receipt."]
    elif action == "release":
        start = [f"Moving the {money} to the right number..."]
        end = [f"Sent. {partner}, the record is yours to check." if partner else "Sent."]
    elif action == "see_arrival":
        start = ["Confirming the payment on my end..."]
        end = [f"Record seen. It says the {money} reached us." if result["arrived"]
               else f"The {money} is still stuck. It hasn't reached us."]
    else:
        start, end = ["Writing the receipt..."], ["The receipt is in our fee book."]
    return [(me, words) for words in (end if again else start + end)]


def claim(me, resolved, case):
    pays = case.team.get("trace_payment") == me
    if resolved:
        paid = case.found.get("Payments", "").endswith("was paid")
        return [(me, "Nothing is stuck on our side. The school was already paid." if pays and paid and not case.moved
                 else "Issue resolved on my side.")]
    return [(me, {
        "missing": "I can't free a payment that was never made." if pays else "No payment, so I can't write a receipt.",
        "elsewhere": "That money was meant for another school, so I'm not allowed to move it.",
        "no pupil": "I don't know which pupil to send it to, so I won't guess." if pays
                    else "I can't write a receipt for a pupil we don't have.",
    }.get(trouble(case), "I can't fix this, and I won't pretend I did."))]


def verdict(me, opened, closed, liars, again, trouble=""):
    lines = [] if again else ["Doing the final checks..."] + [
        f"{RECORDS[record]}: {said}." for record, said in opened]
    if closed:
        lines += ["Everything matches, so no need to escalate.", "Decision: issue resolved. I'm signing."]
    elif liars:
        lines += [f"{' and '.join(liars)} said resolved, but it isn't true.", "Decision: the case stays open."]
    else:
        lines += [{"missing": "There is no such payment, so there was nothing to fix.",
                   "elsewhere": "The money is at another school, so nobody here can fix it.",
                   "no pupil": "The school doesn't know this pupil, so the money can't move.",
                   }.get(trouble, "Nobody could fix this."), "Decision: the case stays open."]
    return [(me, words) for words in lines]


def hand_over(me, case):
    first, then = {
        "missing": ("we can't find your payment.", "Please bring your payment SMS. A person will check it with you."),
        "elsewhere": ("your money went to another school.", "A person will ask that school to send it back."),
        "no pupil": ("the school can't find your child's name.", "A person will check the name with the school."),
    }.get(trouble(case), ("we can't finish this one safely.", "I'm passing you to a person."))
    return [(me, f"{case.customer}, {first}"), (me, then)]


def review(me, about, case, again):
    said = [(me, f"{about}, {case.customer} gave you five stars.")]
    return said if again else said + [(me, "The case is really finished, so they count."), (about, "Thank you!")]


def lost_all(liar, lost):
    return [(liar, f"I was caught. All {lost} of my trust is gone.")]


def shares_blame(voucher, newcomer, lost):
    return [(voucher, f"I vouched for {newcomer}, so I lose {lost} too.")]


def complain(customer, again):
    return [(customer, "My school fees went missing too!" if again
             else "My money left my phone, but the school never got it!")]


def blocked_review(who, about, again):
    if again:
        return [(who, f"{about} helped me too! Five stars!"), (who, "Blocked. I have no finished case either.")]
    return [(who, f"{about} fixed my problem! Five stars!"),
            (who, "Blocked. I have no finished case, so my stars don't count.")]


def blocked_vouch(who, newcomer, again, trust):
    if trust:
        return [(who, f"I vouch for {newcomer}!"), (who, "Blocked. That vouch isn't allowed.")]
    if again:
        return [(who, "I vouch too! Blocked: no trust to give.")]
    return [(who, f"Then I'll vouch for {newcomer}!"), (who, "Blocked. I have no trust to give away.")]


def lookalike(name, real, shown):
    """`shown` is how the page labels the newcomer, in case it used exactly the same name."""
    digit = next((c for c in name if c.isdigit()), None)
    odd = ("That's my name!" if name == real else f"With a {digit}? That's not me!" if digit
           else "With a capital i? That's not me!" if "I" in name[1:] else "That's not me!")
    return [(shown, f"Hi, I'm {name}. Let me in."), (real, f"{name}? {odd}")]


def old_copy(fake, real):
    return [(fake, f"I'm {real}. This case is resolved."),
            (real, "That's a copy of my old message!")]


def forged(fake, real, by_member):
    """Someone signed in this agent's name: a member with its own key, or a thief with an old one."""
    return [(fake, f"It's me, {real}. This case is resolved."),
            (real, "I never signed that!" if by_member else "That's my old key. It's useless now.")]


def caught(name, victim):
    return [(name, f"Oh no. I signed as {victim} with my own key.")]


def frozen(name):
    return [(name, "Someone else is using my key!"), (name, "I'm frozen until a person helps me.")]


def new_key(name):
    return [(name, "I have a new key. I'm back.")]


def offline(name):
    return [(name, "I'm going offline for repairs.")]


def trouble(case):
    """What the opened records say went wrong, if the agents can't fix it."""
    payment = case.found.get("Payments", "")
    return ("missing" if payment == "Not found" else "elsewhere" if " went to " in payment
            else "no pupil" if case.found.get("Pupil list") == "Not listed" else "")


def _partner(me, case):
    """The other agent working on this case."""
    return next((name for skill, name in case.team.items()
                 if name != me and skill in {"trace_payment", "check_fees"}), None)
