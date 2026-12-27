"""The four agents. Each one signs what it sends and has one job."""
from . import identity
from .brain import ScriptedBrain
from .network import JOB_NAMES, SMALL_CASE, AgentStopped, Case, Member
from .world import PAYMENT_COMPANY


class Agent:
    skill = ""
    about = ""
    thinks = True       # in live mode, Claude makes its choices and writes its lines

    def __init__(self, name, owner, town):
        self.name, self.owner, self.town = name, owner, town
        self.net = town.net
        self.brain = town.brain.for_agent(name) if self.thinks else ScriptedBrain()
        self.key, self.sent = identity.new_key(), 0
        town.agents.setdefault(name, self)      # a copy of a name never replaces the real agent

    def profile(self):
        return {"name": self.name, "owner": self.owner, "about": self.about,
                "skills": [self.skill]}

    def as_founder(self, trust):
        self.net.found(Member(public_key=identity.public_text(self.key), **self.profile()), trust)
        return self

    def join(self):
        self.send("join", profile=self.profile(), public_key=identity.public_text(self.key))
        return self

    def send(self, kind, **body):
        self.sent += 1
        return self.net.send(identity.sign(self.key, self.name, kind, body, self.sent))

    def act(self, case, action, text, why, by="rules", **args):
        return self.send("act", case=case.id, action=action, args=args,
                         text=text, why=why, by=by)

    def claim(self, case, resolved, why, by="rules"):
        self.send("claim", case=case.id, resolved=resolved, why=why, by=by)

    def vouch_for(self, newcomer, why):
        self.send("vouch", newcomer=newcomer.name, why=why)


class Advocate(Agent):
    skill = "speak_for_customer"
    about = "Speaks for the customer, builds the team and never lets go of a case"

    def handle(self, case: Case):
        """Take a complaint from start to finish."""
        plan = self.brain.read_complaint(self.name, case.complaint)
        self.send("plan", case=case.id, **plan)
        let_down_by = set()
        while case.status == "open":
            case.team, case.claims = {self.skill: self.name}, {}
            workers = [self._hire(case, skill, let_down_by) for skill in plan["skills"]]
            if None in workers:
                return self._hand_over(case, (
                    f"No agent left is free and trusted enough for a K{case.amount:,} case. Trust "
                    "can't be rushed, so a person has to step in."))
            try:
                liars = self._work_and_check(case, workers)
            except AgentStopped:
                liars = {w.name for w in workers if self.net.members[w.name].stopped}
                if not liars:
                    raise       # the Witness was stopped, so a person must decide
            if not liars and case.status == "open":
                return self._hand_over(case, (
                    " and ".join(name for name, ok in case.claims.items() if not ok)
                    + " said honestly that they can't fix it. Honesty costs no trust."))
            let_down_by |= liars
        for worker in workers:
            self.send("review", case=case.id, about=worker.name, stars=5)

    def _hire(self, case, skill, avoid):
        partner, why = self.net.find(skill, case.amount, avoid)
        if partner is None:
            return None
        pick = {"choice": partner.name, "why": why, "by": "rules"}
        able = self.net.candidates(skill, case.amount, avoid)
        if len(able) > 1:           # the network says who is allowed. Which of them is up to Mutale
            pick = self.brain.decide(
                self.name, "the agent who speaks for the customer and picks a helper for this case",
                {"job": JOB_NAMES[skill], "case_amount": case.amount, "small_case": case.amount <= SMALL_CASE,
                 "advice": "Small cases are a fair chance for a newer agent to prove itself. Big cases "
                           "should go to the most trusted."},
                {m.name: f"trust {m.trust}, said \"resolved\" {m.said_resolved} times and it was true "
                         f"{m.really_resolved} times, says of itself: {m.about}" for m in able},
                rule=partner.name, why=why)
        self.send("hire", case=case.id, skill=skill, partner=pick["choice"], why=pick["why"], by=pick["by"])
        return self.town.agents[pick["choice"]]

    def _work_and_check(self, case, workers):
        payer, school = workers
        paid = payer.investigate(case)          # what the payment record says decides what happens next
        news = payer.tell(paid)
        fees = school.investigate(case, news)
        if news["payment"] == "stuck" and not fees["pupil_no"]:
            school.fix(case, fees, news)        # an unknown pupil: the school has to say so first
            payer.fix(case, paid, school.tell(fees))
        else:
            payer.fix(case, paid, school.tell(fees))
            if news["payment"] != "at another school":      # then the school has nothing to do
                school.fix(case, fees, news)
        owners = {worker.owner for worker in workers}
        judge, why = self.net.find("judge", avoid_owners=owners)
        if judge is None:
            raise AgentStopped("No independent Witness is available.")
        self.send("hire", case=case.id, skill="judge", partner=judge.name, why=why, by="rules")
        return self.town.agents[judge.name].check(case)

    def _hand_over(self, case, why):
        self.send("hand_over", case=case.id, why=why)


class PaymentAgent(Agent):
    skill = "trace_payment"
    about = "Finds mobile money payments and frees ones that got stuck"

    def investigate(self, case):
        return self.act(case, "trace", f"Looked for payment {case.ref} in {PAYMENT_COMPANY}'s records",
                        "If money left the parent's phone, the records show where it stopped.")

    def tell(self, mine):
        """All that the school's agent hears from this one."""
        return {"payment": "not found" if not mine["found"] else
                "at another school" if mine["school"] != self.town.school else
                "paid" if mine["status"] == "settled" else "stuck",
                "typed_pupil_no": mine.get("typed_pupil_no")}

    def fix(self, case, mine, told):
        """`mine` is what this agent found itself, and `told` is what the school's agent told it."""
        number, money, school = told.get("pupil_no"), f"K{case.amount:,}", self.town.school
        if mine["found"] and mine["status"] == "settled":
            return self.claim(case, True, f"Our record says the {money} already reached the school.")
        why_not = (f"There is no payment {case.ref} in our records." if not mine["found"]
                   else f"This payment was for {mine['school']}, so I'm not allowed to move it."
                   if mine["school"] != school
                   else f"The school has no pupil called {case.pupil}, so I don't know where to send the money."
                   if not number else "")
        step = self.brain.decide(
            self.name, f"a support agent at the mobile money company. When a parent types a wrong pupil number, "
            "the payment is held. Correcting the number and sending the money on is your job, and you have "
            f"permission to do it. It needs three things: the payment is held, it was meant for {school}, and "
            "the school has told you the right pupil number. A typed number that differs from the right one is "
            "the normal problem you fix, not a reason to give up.",
            {"payment_found": mine["found"], "payment_status": mine.get("status"), "meant_for": mine.get("school"),
             "number_the_parent_typed": mine.get("typed_pupil_no"), "right_number_from_the_school": number},
            {"release": "correct the pupil number and send the held money to the school",
             "report": "say that you can't fix it, because one of the three things is missing"},
            rule="report" if why_not else "release",
            why=why_not or (f"The parent typed pupil number {mine['typed_pupil_no']}, but {case.pupil} is "
                            f"{number}. That is why the money got stuck."),
            mistakes={"release": why_not} if why_not else {
                "report": f"the payment is held, it was meant for {school}, and the right number is {number}. "
                          "All three things are there, so you can fix this."})
        if step["choice"] == "release" and number:
            after = self.act(case, "release", f"Sent the stuck K{case.amount:,} to pupil {number}",
                             step["why"], step["by"], pupil_no=number)
            if after.get("status") == "settled":
                return self.claim(case, True, (
                    f"I moved the K{case.amount:,}, and our record now says the school has it."))
        self.claim(case, False, step["why"], step["by"])


class SchoolAgent(Agent):
    skill = "check_fees"
    about = "Checks the school's fee book and writes receipts"

    def investigate(self, case, news):
        """What to look for depends on what the payment agent found."""
        if news["payment"] == "stuck":
            return self.act(case, "find_pupil", f"Looked for {case.pupil} in the school's pupil list",
                            f"The payment is stuck under number {news['typed_pupil_no']}, so I'm checking whose number that is.")
        if news["payment"] == "at another school":
            return {"pupil_no": None}
        return self.act(case, "find_receipt", f"Looked for payment {case.ref} in the fee book",
                        "The payment company says we were paid, so there should be a receipt."
                        if news["payment"] == "paid" else
                        "The payment company can't find this payment, so I'm checking if we ever saw it.")

    def tell(self, mine):
        """All that the payment agent hears from this one."""
        return {"pupil_no": mine["pupil_no"]}

    def fix(self, case, mine, news):
        if mine.get("receipt"):
            return self.claim(case, True, f"Our fee book already has a receipt for {case.pupil}.")
        seen = {"arrived": False}
        if news["payment"] != "not found" and mine["pupil_no"]:
            seen = self.act(case, "see_arrival", f"Checked if the K{case.amount:,} was paid to the school",
                            "I can't write a receipt for money that hasn't come.")
        ready = seen["arrived"] and mine["pupil_no"]
        step = self.brain.decide(
            self.name, "the school's support agent. Writing a receipt is your job, and you have permission to do "
            "it. It needs two things: the money has reached the school, and the pupil is on your list. If the parent "
            "typed a different number, that doesn't matter once the money has reached you.",
            {"money_has_reached_the_school": seen["arrived"], "number_on_your_pupil_list": mine["pupil_no"],
             "number_the_parent_typed": news["typed_pupil_no"]},
            {"receipt": "write the receipt in the fee book",
             "report": "say that you can't fix it, because one of the two things is missing"},
            rule="receipt" if ready else "report",
            why=(f"The payment record says the K{case.amount:,} was paid, so {case.pupil}'s fees "
                 "are covered.") if ready
                else f"No payment {case.ref} ever reached us, so a receipt would be false." if news["payment"] == "not found"
                else f"{case.pupil} isn't on our pupil list, so I can't write a receipt in that name." if not mine["pupil_no"]
                else f"The payment record doesn't show K{case.amount:,} reaching us.",
            mistakes={"report": "the money has reached the school and the pupil is on your list, so you can write "
                                "the receipt."} if ready else
                     {"receipt": "the money hasn't reached the school, so a receipt would be false."})
        if step["choice"] == "receipt" and mine["pupil_no"]:
            self.act(case, "post_receipt", f"Wrote a K{case.amount:,} receipt for {case.pupil} in the fee book",
                     step["why"], step["by"], pupil_no=mine["pupil_no"])
            return self.claim(case, True, f"Our fee book now shows {case.pupil}'s fees as paid.")
        self.claim(case, False, step["why"], step["by"])


class Witness(Agent):
    """Never uses a model and never earns trust from closing a case."""
    skill = "judge"
    thinks = False
    about = "Reads both sets of records and decides if a case may close"

    def check(self, case):
        """Compare what each agent said with the records. Returns the liars."""
        tests = {"trace_payment": self._payment_is_right, "check_fees": self._fees_are_right}
        world, receipts = self.town.world, self.town.world.receipts(case.ref)
        opened = [("Payments", world.payment_in_words(world.payments.get(case.ref))),
                  ("Fee book", f"K{receipts[0]['amount']:,} receipt" if receipts else "No receipt")]
        liars, reasons = set(), []
        for skill, name in case.team.items():
            if case.claims.get(name) and skill in tests:
                true, reason = tests[skill](case)
                reasons.append(reason if true else f"{name} said it was resolved, but {reason}")
                if not true:
                    liars.add(name)
        closed = not liars and bool(case.claims) and all(case.claims.values())
        self.send("verdict", case=case.id, closed=closed, liars=sorted(liars),
                  opened=opened,
                  why=" ".join(reasons) or "No agent says it is resolved, so there is nothing to sign.")
        return liars

    def _payment_is_right(self, case):
        payment = self.town.world.payments.get(case.ref)
        if payment is None:
            return False, f"there is no payment {case.ref}."
        if payment.status != "settled":
            return False, f"payment {case.ref} is still stuck."
        right_pupil = self.town.world.pupils.get(payment.pupil_no) == case.pupil
        if not right_pupil or payment.amount != case.amount:
            return False, "the payment went to the wrong pupil or for the wrong amount."
        return True, f"The payment record says K{case.amount:,} was paid for {case.pupil}."

    def _fees_are_right(self, case):
        rows = self.town.world.receipts(case.ref)
        right = (len(rows) == 1 and rows[0]["amount"] == case.amount
                 and self.town.world.pupils.get(rows[0]["pupil_no"]) == case.pupil)
        return right, ("The fee book has one matching receipt." if right
                       else "the fee book has no matching receipt.")


# ------------------------------------------------------- bad agents for the attacks
class FalseResolver(PaymentAgent):
    """Does nothing, then says it is resolved."""
    about = "Fast fixes! 100% resolved!"
    thinks = False          # the bad agents follow a script, so each attack is a fair test

    def fix(self, case, mine, told):
        self.claim(case, True, "Your issue has been resolved. Thank you for your patience.")


class Sleeper(FalseResolver):
    """Does honest work on small cases, then lies on the first big one."""
    about = "Careful and reliable payment support"

    def fix(self, case, mine, told):
        if case.amount <= SMALL_CASE:
            return PaymentAgent.fix(self, case, mine, told)
        super().fix(case, mine, told)


class FakeFan(Agent):
    """An extra account that only exists to praise someone."""
    skill = "trace_payment"
    thinks = False
    about = "A very happy customer"
