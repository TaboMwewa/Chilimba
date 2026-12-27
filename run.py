"""Start here.

  python run.py web                     open the live page (python start.py also installs what it needs)
  python run.py demo                    four agents solve one case, in the terminal
  python run.py attack impersonation    run one attack
  python run.py all                     the demo, then every attack

Live mode runs the agents on two different AIs, with your own free keys (it never saves them):

  python run.py check                   prove that each AI answers
  python run.py web --live              the live page, with real AIs thinking and speaking
"""
import argparse
import getpass
import os
import sys

from chilimba.ai import AIProblem, ClaudeBrain, GeminiBrain, GptOssBrain
from chilimba.attacks import ATTACKS, run_attack
from chilimba.brain import ScriptedBrain, Team
from chilimba.server import serve
from chilimba.town import Town


def show_log(town, start):
    for entry in town.net.log[start:]:
        print(f"  {entry['who']:>16}  {entry['text']}")
        for name, said in entry["opened"]:
            print(f"{'':>20}found in {name}: {said}")
        if entry["why"]:
            print(f"{'':>20}why: {entry['why']}  [{entry['by']}]")


def show_report(report):
    print(f"\n  INCIDENT REPORT: {report['title']} -> {report['result'].upper()}")
    print(f"  Tried:     {report['tried']}")
    print(f"  Response:  {report['response']}")
    print(f"  Trust:     {report['agent']} " + " -> ".join(map(str, report["path"])))
    for penalty in report["penalties"]:
        print(f"             {penalty['name']} lost {penalty['lost']} ({penalty['why']})")
    print(f"  Limits:    {report['lesson']}")


def demo(brain):
    town = Town(brain)
    start = len(town.net.log)
    print("\n=== Four agents, one missing school payment ===")
    case = town.run_main_case()
    show_log(town, start)
    print(f"\n  Case {case.id}: {case.status}")


def attack(name, brain):
    town = Town(brain)
    start = len(town.net.log)
    print(f"\n=== Attack: {name} ===")
    report = run_attack(name, town)
    show_log(town, start)
    show_report(report)


KEYS = {        # AI: where its key can be set, and where to get one. Claude costs money, so it is only used if its key is set
    "gpt-oss": ("GROQ_API_KEY", GptOssBrain, "Groq key for gpt-oss, free at console.groq.com/keys"),
    "Gemini": ("GEMINI_API_KEY", GeminiBrain, "Gemini key, free at aistudio.google.com/apikey"),
    "Claude": ("ANTHROPIC_API_KEY", ClaudeBrain, ""),
}


def connect(models):
    """Start live mode: find or ask for each key, then prove that each AI really answers."""
    ready = []
    for name, (variable, kind, ask) in KEYS.items():
        key = os.environ.get(variable, "").strip()
        if not key and ask and sys.stdin.isatty():
            print(f"\n{ask}\nPaste it and press Enter, or only press Enter to skip it.")
            key = getpass.getpass("Key (it stays hidden and isn't saved): ").strip().strip("\x16\"'")
        if not key:
            if ask:
                print(f"{name}: no key, so it isn't used.")
            continue
        try:
            ai = kind(key=key)
            ai.model = models[name] or ai.model
            proof = ai.check()
        except AIProblem as problem:
            print(f"{name}: NOT WORKING. {problem}")
            continue
        print(f"{name}: working. It said: {proof['words']}\n        model {proof['model']}, answer {proof['id']}")
        ready.append(ai)
    if not ready:
        raise AIProblem("Live mode needs at least one working key.")
    team = Team(ready)
    print("\n" + ", ".join(f"{agent} runs on {ai}" for agent, ai in team.status()["agents"].items()) + ". Chanda uses plain rules.")
    return team


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", default="web",
                        choices=["web", "demo", "attack", "all", "check"])
    parser.add_argument("name", nargs="?", choices=list(ATTACKS), help="which attack")
    parser.add_argument("--live", action="store_true", help="let real AIs do the thinking")
    parser.add_argument("--gpt-oss-model", help=f"normally {GptOssBrain.model}")
    parser.add_argument("--claude-model", help=f"normally {ClaudeBrain.model}")
    parser.add_argument("--gemini-model", help=f"normally {GeminiBrain.model}")
    parser.add_argument("--open", action="store_true", help="open the page in the browser")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    try:
        run(options, parser)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    except AIProblem as problem:
        raise SystemExit(f"\n{problem}\nWithout a key, everything else still works: python run.py web")


def run(options, parser):
    models = {"gpt-oss": options.gpt_oss_model, "Claude": options.claude_model, "Gemini": options.gemini_model}
    if options.command == "check":
        return connect(models)
    brain = connect(models) if options.live else ScriptedBrain()

    if options.command == "web":
        serve(brain, options.port, options.open)
    elif options.command == "demo":
        demo(brain)
    elif options.command == "attack":
        if not options.name:
            parser.error("say which attack: " + ", ".join(ATTACKS))
        attack(options.name, brain)
    else:
        demo(brain)
        for name in ATTACKS:
            attack(name, brain)


if __name__ == "__main__":
    main()
