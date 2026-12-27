"""The network: one door that every signed message goes through.

THE TRUST RULES
1. Vouching moves trust from the voucher to the newcomer. It never creates any.
2. New trust only comes from a fix the Witness has checked.
3. Saying "I couldn't fix it" is free. Saying "resolved" when it isn't costs
   everything, and the agents who vouched for the liar pay too.

Trust is a limit, not a badge. It decides what an agent may do right now:
  below 10    can't take any work, no matter who vouched for it
  10 or more  can take cases up to K100 for each point of trust
  30 or more  can also vouch for a newcomer
"""
import time
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from itertools import groupby

from . import talk
from .identity import Message, signed_by

# --- The numbers you are most likely to change ---
VOUCH_COST = 10          # trust the voucher hands to a newcomer
MIN_TRUST_TO_VOUCH = 30
MIN_TRUST_TO_WORK = 10
EARN_FOR_FIX = 5         # each worker, for a fix the Witness confirmed
EARN_FOR_VOUCHER = 1     # whoever vouched for that worker
VOUCHER_PENALTY = 10     # halves at each step up the chain
MAX_TRUST = 100          # nobody becomes too trusted to question
KWACHA_PER_TRUST = 100   # trust 10 can handle cases up to K1,000
LOOKALIKE = 0.85         # names this similar (1.0 = the same) are refused
SMALL_CASE = 200         # small cases go to the least proven agent, so it can earn

# What each skill lets an agent do. Anything not listed is refused.
PERMISSIONS = {
    "speak_for_customer": {"plan", "hire", "review", "hand_over"},
    "trace_payment": {"trace", "release", "claim"},
    "check_fees": {"find_pupil", "find_receipt", "see_arrival", "post_receipt", "claim"},
    "judge": {"verdict"},
}
JOB_NAMES = {"speak_for_customer": "speaking for the customer", "judge": "checking the fix",
             "trace_payment": "tracing the payment", "check_fees": "checking the fee book"}
LOOKING = {"trace", "find_pupil", "find_receipt"}         # these only read; the others change or confirm
WORLD_ACTIONS = {"trace", "release", "find_pupil", "find_receipt", "see_arrival", "post_receipt"}


class Refused(Exception):
    """The network said no."""


class Forged(Refused):
    """Signed in somebody else's name."""


class AgentStopped(Refused):
    """This one agent is stopped, by a person or because its key looks stolen."""


class Abandoned(Exception):
    """A person started something else, so this run is thrown away."""


@dataclass
class Member:
    name: str
    owner: str
    about: str
    skills: list
    public_key: str
    trust: int = 0
    founder: bool = False
    voucher: str | None = None
    stopped: bool = False
    key_problem: bool = False    # two senders seem to be using its key
    last_number: int = 0         # number on the last message it signed
    said_resolved: int = 0
    really_resolved: int = 0
    stars: list = field(default_factory=list)
    customers_helped: set = field(default_factory=set)
    history: list = field(default_factory=list)   # (change, trust after, reason)

    def permissions(self):
        return set().union(*(PERMISSIONS[skill] for skill in self.skills))

    def in_good_standing(self):
        return self.founder or self.voucher is not None

    def case_limit(self):
        """The biggest case it may take, in kwacha. 0 means no work at all."""
        if self.stopped or not self.in_good_standing() or self.trust < MIN_TRUST_TO_WORK:
            return 0
        return self.trust * KWACHA_PER_TRUST

    def trust_story(self):
        return ", ".join(f"{change:+} {reason}" for change, _, reason in self.history)


@dataclass
class Case:
    id: str
    customer: str
    complaint: str
    status: str = "open"     # open, closed, with a person
    ref: str = ""
    amount: int = 0
    pupil: str = ""
    typed: str = ""          # the pupil number on the payment
    moved: bool = False      # an agent sent the stuck money on
    team: dict = field(default_factory=dict)      # skill -> agent name
    claims: dict = field(default_factory=dict)    # agent name -> claim
    reviewed: set = field(default_factory=set)
    found: dict = field(default_factory=dict)     # record opened -> what it said
    tried: list = field(default_factory=list)     # (agent, said resolved, was it true)
    handed_over: str = ""                         # why a person is needed


def plain_name(name: str) -> str:
    """'Bwa1ya' and 'BwaIya' (capital i) look like Bwalya to a customer, so treat them as the same."""
    letters = "".join(c for c in name.lower() if c.isalnum())
    return letters.translate(str.maketrans("01345i", "oleasl")).replace("vv", "w").replace("rn", "m")


def look_alike(one: str, other: str) -> bool:
    """True for near copies, and for names like "Bwalya Support" that borrow a member's name."""
    one, other = plain_name(one), plain_name(other)
    borrowed = len(other) >= 4 and other in one
    return borrowed or SequenceMatcher(None, one, other).ratio() >= LOOKALIKE


class Network:
    def __init__(self, world, pace=0.0):
        self.world = world
        self.pace = pace                 # seconds between steps, so people can follow
        self.members: dict[str, Member] = {}
        self.cases: dict[str, Case] = {}
        self.log: list[dict] = []
        self.accepted: dict[str, Message] = {}   # message id -> message
        self.broken_links: list[tuple] = []      # (voucher, liar)
        self.penalties: list[dict] = []
        self.heard = set()               # (agent, topic) already explained, so later talk is short
        self.voice = lambda who, entry, lines: (lines, "rules")     # town.py lets Claude speak here
        self.stopped = False
        self.abandoned = False

    # ------------------------------------------------------------ the one door
    def send(self, message: Message):
        """Check a message, act on it, and write it down. Every action uses this."""
        self._wait_while_stopped()
        try:
            member = self._check(message)
            result = getattr(self, f"_on_{message.kind}")(member, message.body)
        except Refused as reason:
            self._note_refusal(message, str(reason))
            if isinstance(reason, Forged):
                self._punish_impostor(message)
            raise
        self.accepted[message.id] = message
        return result

    def _note_refusal(self, message, why):
        """Say what was refused, and who it was meant to help."""
        who, body = message.sender, message.body
        aim = body.get("about") or body.get("newcomer")
        text = {"join": f"Refused to let in {who}",
                "review": f"Refused {who}'s 5-star review of {aim}",
                "vouch": f"Refused {who}'s vouch for {aim}",
                "claim": f"Refused a \"resolved\" message sent in {who}'s name",
                }.get(message.kind, f"Refused a message sent in {who}'s name")
        fake, real, lines = self._who_was_refused(message)
        self.note("Network", text, why=why, to=who if aim else None, aim=aim,
                  tone="refused", stage="guard", talk=lines, fake=fake, real=real)

    def _who_was_refused(self, message):
        """(the name to show for an impostor, who it copies, what is said). The page draws both."""
        who = message.sender
        if message.kind == "join":
            real = next((name for name in self.members if look_alike(who, name)), None)
            shown = f"Fake {who}" if who in self.members else who
            return (shown, real, talk.lookalike(who, real, shown)) if real else (None, None, [])
        if message.id in self.accepted:
            return f"Fake {who}", who, talk.old_copy(f"Fake {who}", who)
        if message.kind == "review":
            return None, None, talk.blocked_review(who, message.body["about"], self._again("anyone", "bad review"))
        if message.kind == "vouch":
            return None, None, talk.blocked_vouch(who, message.body["newcomer"], self._again("anyone", "bad vouch"),
                                                 self.members[who].trust if who in self.members else 0)
        if who not in self.members or signed_by(message, self.members[who].public_key):
            return None, None, []       # really its own message, so there is nothing to deny
        return f"Fake {who}", who, talk.forged(f"Fake {who}", who, any(
            signed_by(message, m.public_key) for m in self.members.values()))

    def _check(self, message: Message) -> Member | None:
        if message.id in self.accepted:
            raise Refused(f"This is a copy of a message {message.sender} already sent. "
                          "Each message works only once.")
        if message.kind == "join":
            if not signed_by(message, message.body["public_key"]):
                raise Refused("A newcomer must prove it holds its own key.")
            return None
        member = self.members.get(message.sender)
        if member is None:
            raise Refused(f"Nobody called {message.sender} is in this network.")
        if not signed_by(message, member.public_key):
            raise Forged(f"The signature is not {member.name}'s, so {member.name} did not "
                          "send this. Only the real agent has the key to sign.")
        self._check_number(member, message)
        if member.stopped:
            raise AgentStopped(f"{member.name} is stopped, so it can't do anything.")
        if message.kind not in {"vouch", "review", "act"} | member.permissions():
            raise Refused(f"{member.name}'s role does not allow a {message.kind} message.")
        return member

    def _check_number(self, member: Member, message: Message):
        """Catch a stolen key, the way a phone company spots a copied SIM card.

        Every agent numbers its messages. If a thief uses the same key, the thief's count
        and the real agent's count clash, so the network freezes that agent.
        """
        expected, member.last_number = member.last_number + 1, message.number
        if message.number != expected and not member.stopped:
            member.stopped = member.key_problem = True
            self.note("Network", f"Froze {member.name}: its key may be stolen", tone="bad",
                      to=member.name, stage="guard",
                      why=f"{member.name} numbers its messages. Number {expected} was next, but "
                          f"{message.number} came, so two senders share one key, like a copied "
                          "SIM card. A person must give it a new key.",
                      talk=talk.frozen(member.name))

    def _punish_impostor(self, message: Message):
        """A signature can't be made without the key, so it also proves guilt."""
        for member in self.members.values():
            if signed_by(message, member.public_key):
                self.note(member.name, f"Was caught pretending to be {message.sender}",
                          why=f"It signed {message.sender}'s name with its own key, so the signature "
                              "gave it away.", tone="bad", stage="guard",
                          talk=talk.caught(member.name, message.sender))
                self._lose_trust(member, f"It pretended to be {message.sender}.")
                return

    # ------------------------------------------------------- joining and vouching
    def found(self, member: Member, trust: int):
        """Founders are the people who start the circle. A person picks them."""
        member.founder = True
        self.members[member.name] = member
        self._change_trust(member, trust, "as a founder")
        self.note(member.name, f"Started the circle with {trust} trust",
                  why="A person chose the founders.", stage="join")

    def _on_join(self, _, body):
        member = Member(public_key=body["public_key"], **body["profile"])
        if not member.name.isascii():
            raise Refused(f"The name {member.name} uses letters that can be mistaken for others. Only "
                          "plain letters and numbers are allowed.")
        for name in self.members:
            if look_alike(member.name, name):
                raise Refused(f"The name {member.name} looks too much like {name}, "
                              "who is already here.")
        if "judge" in member.skills:
            raise Refused("Only a person can appoint a Witness.")
        member.last_number = 1      # joining was its first message
        self.members[member.name] = member
        self.note(member.name, "Joined with 0 trust, so it can't take work yet",
                  why=f"Anyone may join, but nobody has vouched for {member.name} yet. An agent "
                      f"needs {MIN_TRUST_TO_WORK} trust to work.", stage="join",
                  talk=talk.join(member.name))

    def _on_vouch(self, voucher, body):
        newcomer = self.members[body["newcomer"]]
        if voucher.trust < MIN_TRUST_TO_VOUCH:
            raise Refused(f"{voucher.name} has {voucher.trust} trust and needs "
                          f"{MIN_TRUST_TO_VOUCH} to vouch for anyone.")
        if newcomer.in_good_standing() and newcomer.trust >= MIN_TRUST_TO_WORK:
            raise Refused(f"{newcomer.name} is already in the circle.")
        self._change_trust(voucher, -VOUCH_COST, f"given to {newcomer.name}")
        self._change_trust(newcomer, VOUCH_COST, f"from {voucher.name}'s vouch")
        newcomer.voucher = voucher.name
        self.note(voucher.name, f"Vouched for {newcomer.name} and gave it {VOUCH_COST} "
                  "of its own trust", to=newcomer.name, why=body.get("why", ""), stage="join",
                  talk=talk.vouch(voucher.name, newcomer.name, VOUCH_COST))

    # ----------------------------------------------------------------- discovery
    def candidates(self, skill, amount=0, avoid=(), avoid_owners=()):
        """Everyone who has the skill and enough trust for this case."""
        return [m for m in self.members.values()
                if skill in m.skills and m.name not in avoid and m.owner not in avoid_owners
                and m.case_limit() >= max(amount, 1)]

    def find(self, skill, amount=0, avoid=(), avoid_owners=()):
        """Pick the best partner for a job. Returns (member, reason)."""
        able = self.candidates(skill, amount, avoid, avoid_owners)
        if not able:
            return None, f"Nobody free is trusted enough for {JOB_NAMES[skill]}."
        if skill == "judge":
            best = max(able, key=lambda m: m.trust)
            return best, f"{best.name} works for neither company, so it can judge fairly."
        if len(able) == 1:
            only = able[0]
            return only, (f"{only.name}'s job is {JOB_NAMES[skill]}. Its trust of {only.trust} "
                          f"covers cases up to K{only.case_limit():,}, and this one is K{amount:,}.")
        names = " and ".join(f"{m.name} (trust {m.trust})" for m in able)
        if amount <= SMALL_CASE:
            return min(able, key=lambda m: m.trust), (
                f"{names} can both do it. K{amount:,} is a small case, so the newer agent gets "
                "a chance to prove itself.")
        return max(able, key=lambda m: m.trust), (
            f"{names} can both do it. K{amount:,} is a big case, so it goes to the most trusted.")

    # --------------------------------------------------------------- doing a case
    def open_case(self, customer, complaint) -> Case:
        case = Case(f"C{len(self.cases) + 1}", customer, complaint)
        self.cases[case.id] = case
        self.note(customer, complaint, tone="customer", stage="complaint", case=case,
                  talk=talk.complain(customer, self._again("any customer", "complain")))
        return case

    def _on_plan(self, member, body):
        case = self.cases[body["case"]]
        back_again = bool(case.ref)
        case.ref, case.amount, case.pupil = body["ref"], body["amount"], body["pupil"]
        self.note(member.name, f"Took {case.customer}'s case and needs help with "
                  + " and ".join(JOB_NAMES[skill] for skill in body["skills"]),
                  why=body["why"], by=body["by"], stage="team", case=case,
                  talk=talk.still_on_it(member.name, case) if back_again
                  else talk.plan(member.name, case, self._again(member.name, "plan")))

    def _on_hire(self, member, body):
        case, partner = self.cases[body["case"]], body["partner"]
        needed = 0 if body["skill"] == "judge" else case.amount
        if partner not in {m.name for m in self.candidates(body["skill"], needed)}:
            raise Refused(f"{partner} isn't allowed to do this job on case {case.id}.")
        case.team[body["skill"]] = partner
        said = talk.hire(member.name, self.members[partner], body["skill"], case,
                         case.amount <= SMALL_CASE, self._again(member.name, f"hire {partner}"))
        self.note(member.name, f"Asked {partner} to help with {JOB_NAMES[body['skill']]}",
                  to=partner, why=body["why"], by=body["by"], case=case, talk=said,
                  stage="check" if body["skill"] == "judge" else "team")

    def _on_act(self, member, body):
        """Touch the outside world. Only on your own case, only what you may do."""
        case, action = self.cases[body["case"]], body["action"]
        if action not in WORLD_ACTIONS & member.permissions():
            raise Refused(f"{member.name}'s role does not allow it to {action.replace('_', ' ')}.")
        if member.name not in case.team.values():
            raise Refused(f"{member.name} is not working on case {case.id}.")
        result = getattr(self.world, action)(case, **body.get("args", {}))
        found = self.world.in_words(action, case, result)
        case.found[found[0]] = found[1]
        case.typed = result.get("typed_pupil_no", case.typed)
        case.moved = case.moved or (action == "release" and result.get("status") == "settled")
        self.note(member.name, body["text"], why=body["why"], by=body["by"], case=case,
                  opened=[found], stage="search" if action in LOOKING else "fix",
                  talk=talk.act(member.name, action, case, result, self._again(member.name, action)))
        return result

    def _on_claim(self, member, body):
        case = self.cases[body["case"]]
        if member.name not in case.team.values():
            raise Refused(f"{member.name} is not working on case {case.id}.")
        case.claims[member.name] = body["resolved"]
        said = "This is resolved." if body["resolved"] else "I could not fix this."
        self.note(member.name, said, why=body["why"], by=body["by"], tone="claim", stage="fix", case=case,
                  talk=talk.claim(member.name, body["resolved"], case))

    def _on_verdict(self, member, body):
        """The only place where trust is earned."""
        case = self.cases[body["case"]]
        if case.status == "closed":
            raise Refused(f"Case {case.id} is already closed.")
        if member.name in case.claims:
            raise Refused("Nobody can judge their own work.")
        closed = body["closed"]
        self.note(member.name, "The records match. Case closed." if closed else
                  "The case stays open.", why=body["why"], opened=body.get("opened", []),
                  tone="good" if closed else "bad", stage="check", case=case,
                  talk=talk.verdict(member.name, body.get("opened", []), closed, body["liars"],
                                    self._again(member.name, "verdict"), talk.trouble(case)))
        for name, resolved in case.claims.items():
            worker, honest = self.members[name], name not in body["liars"]
            worker.said_resolved += resolved
            worker.really_resolved += resolved and honest
            case.tried.append((name, resolved, honest))
            if not honest:
                self._lose_trust(worker, f"It said \"resolved\", but {case.customer}'s problem "
                                         "was not fixed.")
        if closed:
            case.status = "closed"
            self._reward([case.team["speak_for_customer"], *case.claims], case)

    def _on_hand_over(self, member, body):
        case = self.cases[body["case"]]
        case.status, case.handed_over = "with a person", body["why"]
        self.note(member.name, "Handed the case to a person", why=body["why"], tone="human",
                  stage="end", case=case, talk=talk.hand_over(member.name, case))

    def _on_review(self, member, body):
        """Stars are shown on profiles but never change trust."""
        case = self.cases.get(body["case"])
        if case is None or case.status != "closed" or member.name not in case.team.values():
            raise Refused(f"{member.name} never worked on a finished case with {body['about']}, "
                          "so its opinion doesn't count.")
        if body["about"] not in case.claims or body["about"] in case.reviewed:
            raise Refused(f"{body['about']} can't be reviewed for this case.")
        case.reviewed.add(body["about"])
        self.members[body["about"]].stars.append(body["stars"])
        self.note(member.name, f"Passed on {case.customer}'s {body['stars']}-star review of "
                  f"{body['about']}", to=body["about"], tone="good",
                  stage="end", case=case,
                  talk=talk.review(member.name, body["about"], case, self._again(member.name, "review")),
                  why=f"Accepted, because {body['about']} really fixed {case.customer}'s problem. "
                      "Stars show on its profile but never change its trust.")

    # --------------------------------------------------------------------- trust
    def _change_trust(self, member, change, reason):
        """The only line of code that changes a score. Keeps it between 0 and MAX_TRUST."""
        before = member.trust
        member.trust = max(0, min(MAX_TRUST, before + change))
        if member.trust != before:
            member.history.append((member.trust - before, member.trust, reason))
        return member.trust - before

    def _reward(self, names, case):
        """Everyone who helped earns trust, once per customer, and so do their vouchers."""
        earned = []
        for name in names:
            member = self.members[name]
            if case.customer in member.customers_helped:
                continue    # stops an agent farming trust from one friendly customer
            member.customers_helped.add(case.customer)
            gain = self._change_trust(member, EARN_FOR_FIX, f"for fixing {case.id}")
            earned.append(f"{name} +{gain}")
            if member.voucher:
                gain = self._change_trust(self.members[member.voucher], EARN_FOR_VOUCHER,
                                          f"because {name} fixed {case.id}")
                earned.append(f"{member.voucher} +{gain} for vouching for {name}")
        if earned:
            self.note("Network", "Trust earned: " + ", ".join(earned), tone="good",
                      stage="end", case=case,
                      why=f"They fixed {case.customer}'s problem and the Witness checked it. That is "
                          "the only way to earn new trust.")

    def _lose_trust(self, liar, cause):
        """The liar loses everything, then a separate penalty climbs the vouching chain."""
        if not liar.trust and not liar.voucher:
            return self.note(liar.name, "Has no trust left to lose", why=cause, tone="bad", stage="penalty")
        story, lost = liar.trust_story(), -self._change_trust(liar, -liar.trust, "caught lying")
        self.penalties.append({"name": liar.name, "lost": lost, "why": "caught lying"})
        self.note(liar.name, f"Lost all {lost} of its trust ({lost} to 0)", tone="bad",
                  stage="penalty", talk=talk.lost_all(liar.name, lost),
                  why=f"{cause} One lie costs everything, so nobody can save up trust and spend "
                      f"it on a big lie. Its {lost} was: {story}.")
        voucher_name, liar.voucher = liar.voucher, None
        if voucher_name:
            self.broken_links.append((voucher_name, liar.name))
        penalty, newcomer, story_total = VOUCHER_PENALTY, liar.name, lost
        while voucher_name and penalty:
            voucher = self.members[voucher_name]
            before = voucher.trust
            lost = -self._change_trust(voucher, -penalty, f"for vouching for {newcomer}")
            self.penalties.append(
                {"name": voucher_name, "lost": lost, "why": f"vouched for {newcomer}"})
            self.note(voucher_name, f"Lost {lost} of its own trust ({before} to {voucher.trust})",
                      to=liar.name, tone="bad", stage="penalty",
                      talk=talk.shares_blame(voucher_name, newcomer, lost),
                      why=f"{voucher_name} vouched for {newcomer}, so it shares the blame. This "
                          f"comes out of its own trust, on top of the {story_total} {liar.name} lost.")
            voucher_name, newcomer, penalty = voucher.voucher, voucher_name, penalty // 2

    # ------------------------------------------------------------- human control
    def stop(self, name=None):
        """Stop one agent, or everything. Nothing more happens until a person resumes."""
        if name:
            self.members[name].stopped = True
        else:
            self.stopped = True
        self._note_from_person(f"Stopped {name or 'the whole network'}", (
            f"{name} can't do anything until you let it." if name
            else "Nothing moves until you press Resume."))

    def resume(self, name=None):
        if name:
            self.members[name].stopped = False
        else:
            self.stopped = False
        self._note_from_person(f"Let {name or 'the network'} carry on",
                               "It picks up from exactly where it stopped.")

    def replace_key(self, name, public_key):
        """After a theft, only a person can do this. The old key stops working at once."""
        member = self.members[name]
        member.public_key, member.last_number = public_key, 0
        member.stopped = member.key_problem = False
        self._note_from_person(f"Gave {name} a new key",
                               "The stolen key is now useless. Its trust stays the same.", "A person", talk.new_key(name))

    def take_offline(self, name, why):
        """A person switches one agent off for a while, for a reason that isn't its fault."""
        self.members[name].stopped = True
        self.note("A person", f"Took {name} offline", why=why, tone="human", stage="person",
                  talk=talk.offline(name))

    def _wait_while_stopped(self):
        while self.stopped and not self.abandoned:
            time.sleep(0.05)
        if self.abandoned:
            raise Abandoned()

    # ------------------------------------------------------------------- the log
    def note(self, who, text, why="", to=None, tone="plain", by="rules", talk=(), **more):
        """The log people read: who did what, and why. `more` helps the page draw it.

        `talk` is what the agents say meanwhile, one line at a time, so people can read it.
        """
        self._wait_while_stopped()
        entry = self._write(who, text, why, to, tone, by, **more)
        for speaker, lines in groupby(talk, key=lambda line: line[0]):
            lines, by = self.voice(speaker, entry, [words for _, words in lines])
            for words in lines:
                self._wait_while_stopped()
                entry["talk"].append((speaker, words) if by == "rules" else (speaker, words, by))
                time.sleep(self.pace)
        if not talk:
            time.sleep(self.pace)

    def _again(self, name, topic):
        """True if this agent has explained this before."""
        known = (name, topic) in self.heard
        self.heard.add((name, topic))
        return known

    def _note_from_person(self, text, why, who="You", talk=()):
        self._write(who, text, why, None, "human", "you", stage="person")["talk"].extend(talk)

    def _write(self, who, text, why, to, tone, by, stage="", case=None, opened=(), aim=None, fake=None, real=None):
        """`stage` is the part of the story, `opened` the records read and what they said."""
        entry = {"n": len(self.log), "who": who, "to": to, "text": text,
                 "why": why, "tone": tone, "by": by, "stage": stage, "aim": aim, "fake": fake, "real": real,
                 "case": case and case.id, "opened": list(opened), "talk": []}
        self.log.append(entry)
        return entry
