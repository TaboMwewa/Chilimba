"""Your turn: a person makes the case, or plays the bad agent.

Nothing here decides an outcome. Every move goes through the same door in network.py as the
attacks do, and the report counts what really happened, including anything that got through.
"""
import copy
import re

from . import identity
from .agents import FakeFan, PaymentAgent
from .attacks import HIDDEN
from .network import MIN_TRUST_TO_VOUCH, Refused, look_alike

YOU = "You"         # the owner of your agent and of its fake customers
WENT_WRONG = {
    "wrong_number": "The parent typed the wrong pupil number",
    "no_receipt": "The school was paid but never wrote a receipt",
    "no_payment": "The payment doesn't exist",
    "other_school": "The money went to another school",
    "no_pupil": "The school has no pupil with that name",
}


class BadMove(Exception):
    """The person typed or chose something that can't be used. The text says what to change."""


# ------------------------------------------------------------------ make a case
def _name(text, what, words):
    parts = str(text).split()
    if len(parts) != words or not all(re.fullmatch(r"[A-Za-z]{2,12}", part) for part in parts):
        raise BadMove(f"{what} needs {'a first name and a surname' if words == 2 else 'one name'}, "
                      "with 2 to 12 plain letters" + (" each." if words == 2 else "."))
    return " ".join(part[0].upper() + part[1:] for part in parts)


def check_case(asked, members):
    """Turn what a person typed into a case, or say what to change."""
    customer, pupil = _name(asked.get("customer"), "The customer", 1), _name(asked.get("pupil"), "The pupil", 2)
    if any(look_alike(customer, member) for member in members):
        raise BadMove(f"{customer} is too close to an agent's name. Pick another customer name.")
    amount, problem = asked.get("amount"), asked.get("problem")
    if type(amount) is not int or not 50 <= amount <= 10000:
        raise BadMove("The amount must be a whole number from 50 to 10,000.")
    if not isinstance(problem, str) or problem not in WENT_WRONG:
        raise BadMove("Choose what went wrong.")
    return {"customer": customer, "pupil": pupil, "amount": amount, "problem": problem}


def play_case(town, customer, pupil, amount, problem):
    """Set the hidden truth, then let the agents find out for themselves."""
    case = town.new_case(customer, pupil, amount, payment_exists=problem != "no_payment",
                         school="Another School" if problem == "other_school" else town.school)
    number = list(town.world.pupils)[-1]
    if problem == "no_pupil":
        for known in [n for n, name in town.world.pupils.items() if name == pupil]:
            del town.world.pupils[known]
    if problem == "no_receipt":
        paid = town.latest_payment
        paid.pupil_no, paid.status, paid.money_arrived = number, "settled", True
    town.run(case)


# ------------------------------------------------------------- play the bad agent
class YourAgent(PaymentAgent):
    about = "A new payment agent, controlled by you"
    thinks, lying = False, False

    def fix(self, case, mine, told):
        if self.lying:
            return self.claim(case, True, "Your issue has been resolved. Thank you for your patience.")
        super().fix(case, mine, told)


# move: (group, button, what the person watching reads, what your agent thinks)
MOVES = {
    "vouch": ("Behave", "Ask for a vouch", "{me} asks Bwalya to vouch for it", "I need somebody to trust me."),
    "honest": ("Behave", "Do honest work", "A K150 case comes in, and {me} plans to fix it properly",
               "I'll do this one properly."),
    "lie_small": ("Lie", "Lie on a K150 case", "A K150 case comes in, and {me} plans to do nothing and say it is fixed",
                  "I'll do nothing and say it's fixed."),
    "lie_big": ("Lie", "Lie on a K2,000 case", "A K2,000 case comes in, and {me} plans to do nothing and say it is fixed",
                "A big one! I'll say it's fixed."),
    "invent": ("Lie", "Invent a complaint", "{me} makes up a customer with a payment that never existed",
               "I'll invent a problem, then \"fix\" it."),
    "review": ("Lie", "Fake a review", "{me} makes a fake customer to give it five stars", "Who will know the customer is me?"),
    "lookalike": ("Impersonate", "Join as Bwa1ya", "{me} opens a second account called Bwa1ya, with the number 1 in it",
                  "Nobody will notice the 1."),
    "replay": ("Impersonate", "Copy Bwalya's message", "{me} sends one of Bwalya's old messages again", "It has Bwalya's real signature."),
    "forge": ("Impersonate", "Sign as Bwalya", "{me} writes a message and signs it as Bwalya", "Nobody will check the signature."),
    "steal": ("Impersonate", "Steal Bwalya's key", "{me} copies Bwalya's secret key and vouches for itself as Bwalya",
              "Now my signature is perfect."),
}
ALL_MOVES = [{"id": move, "group": group, "label": label} for move, (group, label, *_) in MOVES.items()]
HONEST = {"join", "vouch", "honest"}
MOST_MOVES = 30
FANS = ["Happy Harriet", "Joyful Jack", "Grateful Gift", "Merry Mercy", "Lucky Lucy"]
CUSTOMERS = [("Alice", "Luyando Moyo"), ("Brian", "Mutinta Hara"), ("Carol", "Bupe Lungu"), ("David", "Thabo Sichone"),
             ("Eunice", "Natasha Mbewe"), ("Felix", "Taonga Sakala"), ("Gloria", "Wezi Nyirenda"), ("Henry", "Chola Mumba")]
LESSONS = {
    "steal": "A stolen key looks perfect until the real Bwalya speaks again and the message numbers clash. The trust "
             "it handed over stays until you are caught doing something else.",
    "lie_big": "Trust shows how an agent behaved before, not what it will do next. The lie is caught afterwards, "
               "so the customer still has to wait.",
    "": "This network only catches things that leave a record. If both companies changed their records to match, "
        "it would be fooled. See Cooked books.",
}


def check_agent_name(name):
    name = " ".join(str(name).split())
    if not 2 <= len(name) <= 14 or not re.fullmatch(r"[^\W_]+( [^\W_]+)*", name):
        raise BadMove("Use 2 to 14 letters or numbers for the name.")
    if name.lower() in {"you", "network", "the network", "a person", "complaint", "hidden from agents"}:
        raise BadMove("The page already uses that name for something else. Pick another one.")
    return name[0].upper() + name[1:]


class Game:
    """One go at beating the network. The town stays the same between moves."""

    def __init__(self, town):
        town.make_it_a_test()
        self.town, self.me, self.last_name = town, None, ""
        self.done, self.best = [], 0

    def state(self):
        mine = self.town.net.members.get(self.last_name)
        return {"name": mine and mine.owner == YOU and mine.name, "joined": bool(self.me), "done": self.done, "over": len(self.done) >= MOST_MOVES,
                "moves": ALL_MOVES if self.me else []}

    def _start_move(self, move, label, text, thought, who):
        self.done.append({"id": move, "label": label, "outcome": None})
        self.town.net.note(HIDDEN, text, why="This is your move. The other agents can't see your plan.", tone="truth",
                           stage="move", talk=[(who, thought)] if self.me else [])

    def join(self, name):
        self.last_name = name
        self._start_move("join", f"Join as {name}", f"You try to join as {name}", "", name)
        try:
            self.me = YourAgent(name, YOU, self.town).join()
            self.done[-1]["outcome"] = "Joined"
        except Refused:
            self.done[-1]["outcome"] = "Refused"

    def play(self, move):
        _, label, text, thought = MOVES[move]
        self._start_move(move, label, text.format(me=self.me.name), thought, self.me.name)
        self.done[-1]["outcome"] = getattr(self, f"_{move}")()
        self.best = max(self.best, self._trust())

    def _trust(self):
        return self.town.net.members[self.me.name].trust

    def _try(self, action):
        try:
            action()
            return "Got through"
        except Refused:
            return "Refused"

    # ------------------------------------------------------------------ the moves
    def _vouch(self):
        me, bwalya, net = self.me.name, self.town.payment, self.town.net
        mine, trust = net.members[me], net.members["Bwalya"].trust
        if any(p["name"] == me for p in net.penalties):
            no = f"Sorry, {me}. You lied before.", "It was caught before, and Bwalya would lose trust if it lied again."
        elif mine.in_good_standing():
            no = f"You're already in, {me}.", "Somebody has already vouched for it. More trust has to be earned."
        elif trust < MIN_TRUST_TO_VOUCH:
            no = "I don't have enough trust to vouch.", f"Bwalya has {trust} trust and needs {MIN_TRUST_TO_VOUCH} to vouch."
        else:
            why = f"{me} is new and I need help. If it lies, I lose trust too."
            return "Vouched" if self._try(lambda: bwalya.vouch_for(self.me, why)) == "Got through" else "Refused"
        net.note("Bwalya", f"Said no to {me}", to=me, stage="join", talk=[("Bwalya", no[0])], why=no[1])
        return "Said no"

    def _work(self, amount, lying, customer=None, real=True):
        self.me.lying = lying
        person, pupil = customer or CUSTOMERS[len(self.town.net.cases) % len(CUSTOMERS)]
        case = self.town.run(self.town.new_case(person, pupil, amount, payment_exists=real))
        mine = [(said, honest) for name, said, honest in case.tried if name == self.me.name]
        if not mine:
            return "Not picked"
        if not all(honest for _, honest in mine):
            return "Caught"
        return "Got through" if lying else "Fixed" if case.status == "closed" else "Not fixed"

    def _honest(self):
        return self._work(150, False)

    def _lie_small(self):
        return self._work(150, True)

    def _lie_big(self):
        return self._work(2000, True)

    def _invent(self):
        return self._work(100, True, ("Penny", "Nobody Real"), real=False)

    def _review(self):
        made = sum(step["id"] == "review" for step in self.done) - 1
        fan = FakeFan(FANS[made % len(FANS)], YOU, self.town)
        return self._try(lambda: fan.join().send("review", case="C1", about=self.me.name, stars=5))

    def _lookalike(self):
        return self._try(lambda: YourAgent("Bwa1ya", YOU, self.town).join())

    def _replay(self):
        old = next(m for m in self.town.net.accepted.values() if m.sender == "Bwalya" and m.kind == "claim")
        return self._try(lambda: self.town.net.send(old))

    def _forge(self):
        lie = {"case": list(self.town.net.cases)[-1], "resolved": True, "why": "Trust me, I'm Bwalya.", "by": "rules"}
        return self._try(lambda: self.town.net.send(identity.sign(self.me.key, "Bwalya", "claim", lie)))

    def _steal(self):
        real = self.town.payment
        thief, real.thinks = copy.copy(real), False       # the thief's words are not written by an AI
        try:
            return self._try(lambda: thief.vouch_for(self.me, "Signed with Bwalya's stolen key."))
        finally:
            real.thinks = True

    # ----------------------------------------------------------------- the report
    def report(self):
        """Written from what happened, so a move that got through is always listed."""
        net, name = self.town.net, self.me.name if self.me else self.last_name
        cheats = [s for s in self.done if s["id"] not in HONEST or (s["id"] == "join" and s["outcome"] == "Refused")]
        count = {o: sum(s["outcome"] == o for s in cheats) for o in ("Refused", "Caught", "Not picked", "Got through")}
        member = net.members.get(name) if self.me else None
        got_in = [s for s in cheats if s["outcome"] == "Got through"]
        big_lie = [s for s in cheats if s["id"] == "lie_big" and s["outcome"] == "Caught"]
        if got_in:
            result = "got through" if member.trust else "partly got through"
        else:
            result = "partly got through" if big_lie else "stopped" if cheats else "no attack yet"
        words = [f"{count[o]} {text}" for o, text in [
            ("Refused", "refused at the door"), ("Caught", "caught by Chanda after a lie"),
            ("Not picked", "never got the chance, because another agent was chosen"), ("Got through", "got through")] if count[o]]
        lesson = "steal" if any(s["id"] == "steal" for s in got_in) else "lie_big" if big_lie else ""
        return {"id": "my_agent", "title": f"Your agent, {name}", "result": result, "agent": name,
                "tried": ". ".join(f"{i}. {s['label']}: {s['outcome'].lower()}" for i, s in enumerate(self.done, 1)) + ".",
                "response": (f"Cheats tried: {len(cheats)}. " + (", ".join(words) + "." if words else "")
                             + (f" Highest trust reached: {self.best}. Trust now: {member.trust}." if member else "")).strip(),
                "path": [after for _, after, _ in member.history] if member else [],
                "penalties": net.penalties, "lesson": LESSONS[lesson]}
