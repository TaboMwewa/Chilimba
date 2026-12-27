"""How agents think, and which AI each one runs on.

In normal mode every agent uses plain rules (ScriptedBrain). In live mode (--live) the honest
agents run on different companies' AIs, as RUNS_ON says. The AIs themselves are in ai.py.

A brain only makes suggestions. The network checks permissions and the Witness checks the
records, so a wrong answer from an AI can't close a case.
"""
import re

# --- Which AI each agent runs on. Change a name here to move an agent ---
# The choices are "gpt-oss", "Gemini", "Claude" and "rules".
RUNS_ON = {"Mutale": "gpt-oss", "Bwalya": "Gemini", "Thandiwe": "Gemini"}

SKILLS = ["trace_payment", "check_fees"]     # in the order the work happens


class ScriptedBrain:
    name = "rules"

    def read_complaint(self, me, text):
        ref = re.search(r"\bMM-\d+\b", text)
        amount = re.search(r"\bK([\d,]+)", text)
        pupil = re.search(r"for ([A-Z]\w+ [A-Z]\w+)", text)
        return {
            "ref": ref.group() if ref else "",
            "amount": int(amount.group(1).replace(",", "")) if amount else 0,
            "pupil": pupil.group(1) if pupil else "",
            "skills": SKILLS,
            "why": "The money left the parent's phone but the school can't see it, so I must "
                   "check the payment company and the school.",
            "by": self.name,
        }

    def decide(self, me, role, facts, options, rule, why, mistakes=None):
        """Choose one of the options. `rule` is what plain rules would choose. `mistakes` says which
        options the records already show to be wrong, and why."""
        return {"choice": rule, "why": why, "by": self.name}

    def say(self, me, about, facts, lines):
        """What the agent says about a step. `lines` is what plain rules would say."""
        return lines, self.name

    def for_agent(self, name):
        return self

    def status(self):
        """What the page shows about the AIs. Nothing, when none is used."""
        return None


class Team:
    """Live mode: hands every agent its own AI. Agents never see each other's prompts."""

    def __init__(self, ais):
        self.ais = {ai.name: ai for ai in ais}       # only the ones that have a working key

    def for_agent(self, name):
        """The AI in RUNS_ON. If it isn't connected, another one covers, a spare one if there is one."""
        if RUNS_ON.get(name) == "rules":
            return ScriptedBrain()
        spare = [ai for ai in self.ais if ai not in RUNS_ON.values()]
        return self.ais.get(RUNS_ON.get(name)) or self.ais[(spare or list(self.ais))[0]]

    def status(self):
        agents = {name: self.for_agent(name).name for name in RUNS_ON}
        gone = dict.fromkeys(ai for ai in RUNS_ON.values() if ai not in {*self.ais, "rules"})
        covered = [(ai, [name for name in RUNS_ON if RUNS_ON[name] == ai]) for ai in gone]
        return {"agents": agents, "ais": [ai.status() for ai in self.ais.values() if ai.name in agents.values()],
                "covering": " ".join(f"{ai} isn't connected, so {agents[names[0]]} runs {' and '.join(names)}."
                                     for ai, names in covered)}
