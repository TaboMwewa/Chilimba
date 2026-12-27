"""Puts everything together: the world, the network, the agents and a real history."""
import re

from . import identity
from .agents import Advocate, PaymentAgent, SchoolAgent, Witness
from .brain import ScriptedBrain
from .network import Network, Refused
from .world import PAYMENT_COMPANY, SCHOOL, Payment, World

MAIN_CASE = ("Grace", "Natasha Banda", 2500)


class Town:
    def __init__(self, brain=None, pace=0.0, brief=False):
        self.world, self.school = World(), SCHOOL
        self.net = Network(self.world)
        self.testing = False
        self.brain = ScriptedBrain()        # the warm-up always uses plain rules
        self.agents = {}
        self._pupils, self.latest_payment = 0, None
        self._start_circle()
        self._warm_up()
        if not brief:
            self.net.heard.clear()          # nobody watched that, so explain things afresh
        self.brain, self.net.pace = brain or self.brain, pace
        for agent in self.agents.values():
            if agent.thinks:
                agent.brain = self.brain.for_agent(agent.name)
        self.net.voice = self._speak

    def _speak(self, who, entry, lines):
        """Let an honest agent put a step in its own words. Everyone else follows the plain rules.
        Passing on a review ("good") does too, to save free questions."""
        agent = self.agents.get(who)
        if not agent or not agent.thinks or entry["tone"] in {"refused", "truth", "good"}:
            return lines, "rules"
        case, me = self.net.cases.get(entry["case"]), self.net.members[who]
        facts = {"your_trust": me.trust, "what_just_happened": f"{entry['who']}: {entry['text']}",
                 "heard_so_far": self._heard_by(who, case)}
        if entry["who"] == who:         # its own reasons and the records it opened itself
            facts.update(your_reason=entry["why"], records_you_opened=dict(entry["opened"]))
        if case:
            facts["case"] = {"customer": case.customer, "pupil": case.pupil, "amount": f"K{case.amount}", "payment": case.ref}
        return agent.brain.say(who, agent.about + ".", facts, lines)

    def _heard_by(self, me, case):
        """What one agent has said, and what was said to it. Never what others say to each other."""
        lead = case and case.team.get("speak_for_customer") == me
        lines = []
        for e in self.net.log[-12:]:
            if e["tone"] in {"truth", "refused"} or (case and e["case"] != case.id):
                continue
            for_me = me in (e["who"], e["to"]) or (lead and e["tone"] in {"customer", "claim", "good", "bad"})
            lines += [f"{said[0]}: {said[1]}" for said in e["talk"] if for_me or me in (said[0], *re.findall(r"\w+", said[1]))]
        return lines[-5:]

    def _start_circle(self):
        self.advocate = Advocate("Mutale", "Customer Rights Desk", self).as_founder(60)
        self.witness = Witness("Chanda", "Independent Checkers", self).as_founder(60)
        self.payment = PaymentAgent("Bwalya", PAYMENT_COMPANY, self).join()
        self.school_agent = SchoolAgent("Thandiwe", SCHOOL, self).join()
        self.advocate.vouch_for(self.payment, f"I know its owner, {PAYMENT_COMPANY}, and we need its payment records.")
        self.advocate.vouch_for(self.school_agent, f"{SCHOOL} asked to join, and we need its fee book.")

    def _warm_up(self):
        """Five small cases, really worked, so the starting trust is earned."""
        for customer, pupil, amount in [
            ("Joseph", "Mwila Phiri", 150), ("Ruth", "Chipo Zulu", 120),
            ("Peter", "Lubuto Mwale", 200), ("Esther", "Mapalo Tembo", 180),
        ]:
            self.run(self.new_case(customer, pupil, amount))
        self.run(self.new_case("Daniel", "Kondwani Sakala", 100, school="Another School"))

    def new_case(self, customer, pupil, amount, school=SCHOOL, payment_exists=True):
        """A parent pays, mistypes the pupil number, and the money gets stuck."""
        self._pupils += 1
        number, ref = f"ST-{1000 + self._pupils}", f"MM-{7000 + self._pupils}"
        self.world.pupils[number] = pupil
        if payment_exists:
            typed = f"ST-{9000 + self._pupils}"
            self.world.payments[ref] = Payment(ref, amount, typed, school)
        self.latest_payment = self.world.payments.get(ref)
        return self.net.open_case(customer, (
            f"I paid K{amount:,} school fees for {pupil} by mobile money, reference {ref}. "
            "The money left my phone, but the school says it never came."))

    def run(self, case):
        """Work a case. If the agents can't finish it, it always ends with a person."""
        case.status = "open"
        try:
            self.advocate.handle(case)
        except Refused as reason:
            case.status = "with a person"
            self.net.note("Network", "A person needs to finish this case", why=str(reason),
                          tone="human")
        return case

    def make_it_a_test(self):
        """For attacks. Mutale follows the network's plain rules, such as "small cases go to newcomers",
        so the bad agent always gets its chance. It also saves free AI questions."""
        self.advocate.brain, self.testing = ScriptedBrain(), True

    def ai_status(self):
        """Which AI runs each agent right now, for the page."""
        status = self.brain.status()
        if status and self.testing:
            status["agents"]["Mutale"], status["covering"] = "rules", ""
        return status

    def give_new_key(self, name):
        """What a person does after a key is stolen."""
        agent = self.agents[name]
        agent.key, agent.sent = identity.new_key(), 0
        self.net.replace_key(name, identity.public_text(agent.key))

    def where_is_the_money(self):
        """The hidden truth. People watching can see it, but the agents never can."""
        payment = self.latest_payment
        if payment is None:
            return "never sent"
        if payment.money_arrived:
            return "at the school"
        if payment.school != self.school:
            return "at another school"
        return "stuck" if payment.status == "held" else "missing"

    def run_main_case(self):
        return self.run(self.new_case(*MAIN_CASE))
