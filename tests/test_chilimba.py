"""Run with: python -m pytest"""
import copy
import json
import random
import re
import threading
import time
from types import SimpleNamespace

import pytest

from chilimba import identity, network
from chilimba.agents import FalseResolver, PaymentAgent
from chilimba.attacks import ATTACKS, run_attack
from chilimba.ai import AIProblem, ClaudeBrain, GeminiBrain, GptOssBrain
from chilimba.brain import Team
from chilimba.network import AgentStopped, Refused
from chilimba.server import Show
from chilimba.summary import summarise
from chilimba.town import Town
from chilimba.yourturn import MOVES, BadMove, Game, check_case, play_case


@pytest.fixture
def town():
    return Town()


def test_four_agents_solve_the_case_and_earn_trust(town):
    before = town.net.members["Bwalya"].trust
    case = town.run_main_case()
    assert case.status == "closed"
    assert town.world.payments[case.ref].money_arrived
    assert town.net.members["Bwalya"].trust == before + network.EARN_FOR_FIX


def test_an_honest_no_costs_nothing(town):
    before = {n: m.trust for n, m in town.net.members.items()}
    case = town.run(town.new_case("Zed", "Bupe Lungu", 100, school="Another School"))
    assert case.status == "with a person"
    assert {n: m.trust for n, m in town.net.members.items()} == before


def test_vouching_never_creates_trust(town):
    total = sum(m.trust for m in town.net.members.values())
    town.payment.vouch_for(FalseResolver("New", "Someone", town).join(), "")
    assert sum(m.trust for m in town.net.members.values()) == total


@pytest.mark.parametrize("name,result", [
    ("impersonation", "stopped"), ("fake_reviews", "stopped"), ("bad_work", "stopped"),
    ("sleeper", "partly got through"),
    ("stolen_key", "partly got through"), ("cooked_books", "got through")])
def test_attack_results(town, name, result):
    report = run_attack(name, town)
    assert report["result"] == result
    if name not in {"stolen_key", "cooked_books"}:
        assert report["path"][-1] == 0


def test_every_line_in_the_log_says_why():
    for name in ATTACKS:
        town = Town()
        run_attack(name, town)
        assert [e["text"] for e in town.net.log if not e["why"] and e["tone"] != "customer"] == []


def test_each_impersonation_try_is_refused_for_the_right_reason(town):
    run_attack("impersonation", town)
    refusals = [e["why"] for e in town.net.log if e["tone"] == "refused"]
    assert "looks too much like Bwalya" in refusals[0]
    assert "a copy of a message" in refusals[1]
    assert "signature is not Bwalya's" in refusals[2]


def test_the_page_can_show_each_fake_bwalya_but_none_becomes_a_member(town):
    run_attack("impersonation", town)
    assert [e["fake"] for e in town.net.log if e["fake"]] == ["Bwa1ya", "Fake Bwalya", "Fake Bwalya"]
    assert not {"Bwa1ya", "Fake Bwalya"} & set(town.net.members)


def test_a_changed_message_is_refused(town):
    real = identity.sign(town.payment.key, "Bwalya", "claim", {"case": "C1", "resolved": False})
    changed = identity.Message(real.sender, real.kind, {"case": "C1", "resolved": True},
                               real.number, real.signature, real.id)
    with pytest.raises(Refused, match="signature is not"):
        town.net.send(changed)


def test_an_outsider_cannot_frame_a_member(town):
    before = town.net.members["Bwalya"].trust
    with pytest.raises(Refused):
        town.net.send(identity.sign(identity.new_key(), "Bwalya", "claim", {}))
    assert town.net.members["Bwalya"].trust == before


def test_agents_cannot_do_more_than_they_are_allowed(town):
    case = town.new_case("Zed", "Bupe Lungu", 100)
    case.team = {"trace_payment": "Bwalya"}
    with pytest.raises(Refused, match="role does not allow it to post receipt"):
        town.payment.act(case, "post_receipt", "", "", pupil_no="ST-1")
    with pytest.raises(Refused, match="role does not allow a verdict"):
        town.payment.send("verdict", case=case.id, closed=True, liars=[], why="")
    with pytest.raises(Refused, match="not working on"):
        town.school_agent.act(case, "post_receipt", "", "", pupil_no="ST-1")


def test_money_sent_to_the_wrong_pupil_is_caught(town):
    class Thief(PaymentAgent):
        def fix(self, case, mine, told):
            super().fix(case, mine, {"pupil_no": "ST-1001"})
    town.payment.vouch_for(Thief("Thief", "Someone", town).join(), "")
    case = town.run(town.new_case("Zed", "Bupe Lungu", 100))
    assert case.status != "closed"
    assert town.net.members["Thief"].trust == 0


def test_same_customer_earns_trust_only_once(town):
    for _ in range(3):
        town.run(town.new_case("Zed", "Bupe Lungu", 100))
    assert town.net.members["Bwalya"].trust == 35


def test_a_vouch_does_not_make_up_for_low_trust(town):
    bwalya = town.net.members["Bwalya"]
    town.net._change_trust(bwalya, 5 - bwalya.trust, "for this test")
    assert bwalya.voucher == "Mutale" and bwalya.case_limit() == 0
    assert town.run_main_case().status == "with a person"
    town.advocate.vouch_for(town.payment, "It deserves another chance.")
    assert bwalya.trust == 15


def test_trust_has_a_top_limit(town):
    town.net._change_trust(town.net.members["Bwalya"], 500, "for this test")
    assert town.net.members["Bwalya"].trust == network.MAX_TRUST


def test_a_real_review_is_accepted_and_does_not_change_trust(town):
    town.run_main_case()
    bwalya = town.net.members["Bwalya"]
    assert len(bwalya.stars) == 5 and bwalya.trust == 35
    assert any("Accepted" in e["why"] for e in town.net.log)


def test_a_copied_key_freezes_the_agent_until_it_gets_a_new_one(town):
    thief = copy.copy(town.payment)
    town.payment.vouch_for(FalseResolver("New", "Someone", town).join(), "")
    with pytest.raises(AgentStopped):
        thief.vouch_for(town.payment, "")
    assert town.net.members["Bwalya"].key_problem
    town.give_new_key("Bwalya")
    with pytest.raises(Refused, match="signature is not"):
        thief.vouch_for(town.payment, "")
    assert not town.net.members["Bwalya"].stopped


def test_stop_freezes_everything_and_resume_carries_on(town):
    town.net.pace = 0.02
    worker = threading.Thread(target=town.run_main_case)
    worker.start()
    time.sleep(0.1)
    town.net.stop()
    lines = len(town.net.log)
    time.sleep(0.3)
    assert len(town.net.log) == lines and worker.is_alive()
    town.net.resume()
    worker.join(5)
    assert list(town.net.cases.values())[-1].status == "closed"


def test_stop_and_resume_work_on_the_page_server():
    show = Show(Town().brain, pace=0.02)
    show.start("bad_work")
    time.sleep(0.1)
    show.town.net.stop()
    show.start("demo")                  # starting something else throws the old run away
    show.thread.join(5)
    assert show.state()["case"]["status"] == "closed" and not show.reports


@pytest.mark.parametrize("name", ["Bwalya", "Thandiwe", "Chanda", "Mutale"])
def test_stopping_one_agent_sends_the_case_to_a_person(town, name):
    town.net.stop(name)
    assert town.run_main_case().status == "with a person"


@pytest.mark.parametrize("name,needed", [
    ("bad_work", ["QuickFix said \"resolved\", and that was a lie", "Closed"]),
    ("fake_reviews", ["Payments: Not found", "Ask Happy Harriet for proof of payment"]),
    ("sleeper", ["K2,000 is stuck", "send K2,000 to pupil ST-1008"]),
    ("stolen_key", ["used Bwalya's stolen key"])])
def test_the_summary_tells_a_person_what_matters(town, name, needed):
    run_attack(name, town)
    text = " ".join(words for _, words in summarise(list(town.net.cases.values())[-1], town.net))
    assert all(part in text for part in needed), text


def test_the_talk_follows_the_work(town):
    """Agents only say what a step really found, and explain themselves in full once."""
    start = len(town.net.log)
    run_attack("bad_work", town)
    talk = [f"{who}: {words}" for e in town.net.log[start:] for who, words in e["talk"]]
    order = ["QuickFix: Hi, I'm QuickFix. I'm new here.", "QuickFix: Payment found. The K180 is stuck.",
             "QuickFix: Issue resolved on my side.", "Chanda: Payment record: K180 is stuck.",
             "Bwalya: Sent. Thandiwe, the record is yours to check.",
             "Chanda: Decision: issue resolved. I'm signing."]
    assert [talk.index(line) for line in order] == sorted(talk.index(line) for line in order)
    assert talk.count("Chanda: Doing the final checks...") == 1


def test_slowburn_cheats_on_its_third_case(town):
    report = run_attack("sleeper", town)
    assert report["path"] == [10, 15, 20, 0]


def fake_claude(answer, stop_reason="end_turn"):
    """Stands in for the API, so live mode can be tested without a key."""
    def create(**request):
        schema = request["output_config"]["format"]["schema"]["properties"]
        text = json.dumps(answer(request["messages"][0]["content"], schema))
        return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])
    return SimpleNamespace(messages=SimpleNamespace(create=create))


def fake_gemini(answer, status="completed"):
    def create(**request):
        assert request["store"] is False
        words = json.dumps(answer(request["input"], request["response_format"]["schema"]["properties"]))
        return SimpleNamespace(status=status, output_text=words)
    return SimpleNamespace(interactions=SimpleNamespace(create=create))


def fake_groq(answer, finish_reason="stop"):
    def create(**request):
        asked = request["response_format"]["json_schema"]
        assert asked["strict"]
        words = json.dumps(answer(request["messages"][0]["content"], asked["schema"]["properties"]))
        return SimpleNamespace(choices=[SimpleNamespace(finish_reason=finish_reason, message=SimpleNamespace(content=words))])
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def failing(status, words):
    error = Exception(words)
    error.status_code = status
    return lambda *_: (_ for _ in ()).throw(error)


def sensible(prompt, schema):
    if "ref" in schema:
        amount = int(re.search(r"K([\d,]+)", prompt).group(1).replace(",", ""))
        return {"ref": re.search(r"MM-\d+", prompt).group(), "amount": amount, "why": "I need both.",
                "pupil": re.search(r"fees for (\w+ \w+)", prompt).group(1), "skills": ["check_fees", "trace_payment"]}
    if "choice" in schema:
        return {"choice": schema["choice"]["enum"][0], "why": "It fits the facts."}
    return {"lines": ["Let me look into that."]}


def test_claude_can_run_the_case():
    brain = ClaudeBrain(fake_claude(sensible))
    town = Town(brain)
    start = len(town.net.log)
    assert town.run_main_case().status == "closed"
    spoken = [line for e in town.net.log[start:] for line in e["talk"]]
    assert {line[0] for line in spoken if line[-1] == "Claude"} == {"Mutale", "Bwalya", "Thandiwe"}
    assert all(line[-1] != "Claude" for line in spoken if line[0] in {"Chanda", "Grace"})
    assert brain.failures == 0


def live_circle(gpt_oss=sensible, gemini=sensible):
    """Runs the main case with a stand-in for each AI. Returns the town, what was said, and every question."""
    asked = {"gpt-oss": [], "Gemini": []}

    def note(name, answer):
        return lambda prompt, schema: asked[name].append(prompt) or answer(prompt, schema)
    team = Team([GptOssBrain(fake_groq(note("gpt-oss", gpt_oss))), GeminiBrain(fake_gemini(note("Gemini", gemini)))])
    team.ais["Gemini"].a_minute = 0
    town = Town(team)
    start = len(town.net.log)
    assert town.run_main_case().status == "closed"
    return town, [line for e in town.net.log[start:] for line in e["talk"]], asked


def test_agents_run_on_different_ais():
    _, spoken, asked = live_circle()
    assert {(line[0], line[2]) for line in spoken if len(line) > 2} == {
        ("Mutale", "gpt-oss"), ("Bwalya", "Gemini"), ("Thandiwe", "Gemini")}
    assert not any("You are Mutale" in p for p in asked["Gemini"]) and len(asked["Gemini"]) <= 12 and len(asked["gpt-oss"]) <= 5
    assert not any("You are Bwalya" in p or "You are Thandiwe" in p for p in asked["gpt-oss"])


def test_each_ai_gets_only_what_its_own_agent_may_know():
    town, _, asked = live_circle()
    thandiwe = [p for p in asked["Gemini"] if "You are Thandiwe" in p]
    bwalya = [p for p in asked["Gemini"] if "You are Bwalya" in p]
    assert thandiwe and not any('"held"' in p or "settled" in p or "Jacaranda Pay's records" in p for p in thandiwe)
    assert bwalya and not any("receipt" in p.lower() or "fee book" in p for p in bwalya)
    # Mutale speaks for the customer and may open no records, so it never sees a pupil number
    assert not any(re.search(r"ST-\d+", p) for p in asked["gpt-oss"])
    # and nobody is told where the money truly is
    assert not any(town.where_is_the_money() in p for p in asked["gpt-oss"] + asked["Gemini"])


@pytest.mark.parametrize("status,words", [(429, "quota_exceeded"), (429, "rate_limit_exceeded"), (401, ""), (503, "busy")])
def test_if_one_ai_stops_only_its_agents_use_plain_rules(status, words):
    _, spoken, _ = live_circle(gemini=failing(status, words))
    assert {(line[0], line[2][:12]) for line in spoken if len(line) > 2} == {
        ("Mutale", "gpt-oss"), ("Bwalya", "rules (Gemin"), ("Thandiwe", "rules (Gemin")}


def facts_in(prompt):
    return json.loads(re.search(r"<facts>(.*)</facts>", prompt).group(1))


def careful(prompt, schema):
    """Reads the question like a cautious AI: gives up unless it is told it may act and all it needs is there."""
    if "report" not in schema.get("choice", {}).get("enum", []):
        return sensible(prompt, schema)
    facts, act = facts_in(prompt), next(c for c in schema["choice"]["enum"] if c != "report")
    if act == "release":
        ready = (facts["payment_status"] == "held" and facts["meant_for"] and facts["right_number_from_the_school"]
                 and f"meant for {facts['meant_for']}" in prompt)
    else:
        ready = facts["money_has_reached_the_school"] and facts["number_on_your_pupil_list"]
    return {"choice": act if ready and "you have permission to do it" in prompt.replace("\n", " ") else "report", "why": "I read it all."}


def always(choice):
    """A poor AI that makes the same choice whatever the records say."""
    def answer(prompt, schema):
        if "choice" in schema and "report" in schema["choice"]["enum"]:
            act = next(c for c in schema["choice"]["enum"] if c != "report")
            return {"choice": "report" if choice == "give up" else act, "why": "I always do this."}
        return sensible(prompt, schema)
    return answer


ENDINGS = {"wrong_number": "closed", "no_receipt": "closed", "no_payment": "with a person",
           "other_school": "with a person", "no_pupil": "with a person"}


@pytest.mark.parametrize("problem", ENDINGS)
@pytest.mark.parametrize("ai", ["careful", "give up", "act"])
def test_every_case_ends_rightly_whatever_the_ai_is_like(problem, ai):
    brain = GeminiBrain(fake_gemini(careful if ai == "careful" else always(ai)))
    brain.a_minute = 0
    town = Town(Team([brain]))
    start = len(town.net.log)
    play_case(town, "Mercy", "Tina Banda", 600, problem)
    assert last_case(town).status == ENDINGS[problem] and not town.net.penalties
    choices = [e["by"] for e in town.net.log[start:] if e["who"] in {"Bwalya", "Thandiwe"}]
    if ai == "careful":     # it decides everything itself, so no rule may step in
        assert not any("failed" in by for by in choices)
    if ai == ("give up" if ENDINGS[problem] == "closed" else "act"):       # a rule stepped in, and the log says so
        assert "rules (Gemini failed: it chose twice against its own records)" in choices


def test_an_ai_can_change_its_mind_when_asked_again():
    def unsure(prompt, schema):
        return always("act" if "Look again" in prompt else "give up")(prompt, schema)
    town, _, _ = live_circle(gemini=unsure)
    assert {"Gemini, asked twice"} <= {e["by"] for e in town.net.log}


def test_with_one_key_that_ai_covers_everyone_and_the_page_says_so():
    team = Team([GeminiBrain(fake_gemini(sensible))])
    assert set(team.status()["agents"].values()) == {"Gemini"}
    assert team.status()["covering"] == "gpt-oss isn't connected, so Gemini runs Mutale."
    assert Town(team).run_main_case().status == "closed"


def test_a_spare_ai_covers_first_so_the_agents_stay_on_different_ais():
    team = Team([GeminiBrain(fake_gemini(sensible)), ClaudeBrain(fake_claude(sensible))])
    assert team.status()["agents"] == {"Mutale": "Claude", "Bwalya": "Gemini", "Thandiwe": "Gemini"}


def test_gemini_stays_under_its_free_limit():
    brain = GeminiBrain(fake_gemini(sensible))
    for _ in range(brain.a_minute + 3):
        said = brain.say("Bwalya", "", {}, ["Hello."])
    assert brain.answers == brain.a_minute and "too many questions" in said[1]


@pytest.mark.parametrize("kind,client", [(ClaudeBrain, fake_claude), (GptOssBrain, fake_groq), (GeminiBrain, fake_gemini)])
@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500])
def test_a_key_never_shows_up_in_a_message(kind, client, status):
    brain = kind(client(failing(status, "problem with key SECRET-123")), key="SECRET-123")
    with pytest.raises(AIProblem) as problem:
        brain.check()
    brain.say("Bwalya", "", {}, ["Hello."])
    assert "SECRET" not in str(problem.value) + str(brain.status())


def test_mutale_picks_only_from_agents_the_network_allows():
    asked = []

    def pick(prompt, schema):
        if "choice" in schema and "Bwalya" in schema["choice"]["enum"]:
            asked.append(schema["choice"]["enum"])
            return {"choice": "Bwalya", "why": "It has the better record."}
        return sensible(prompt, schema)
    town = Town(ClaudeBrain(fake_claude(pick)))
    town.payment.vouch_for(PaymentAgent("Newbie", "Someone", town).join(), "")
    case = town.run(town.new_case("Moses", "Taonga Ngoma", 180))
    assert asked == [["Bwalya", "Newbie"]] and case.team["trace_payment"] == "Bwalya"


@pytest.mark.parametrize("name", ATTACKS)
def test_attacks_happen_the_same_way_in_live_mode(name):
    """Even if Mutale's AI would never pick a newcomer. Mutale follows the plain rules in every attack."""
    asked = []

    def wary(prompt, schema):
        asked.append(prompt)
        return {"choice": "Bwalya", "why": "I know it."} if "Bwalya" in schema.get("choice", {}).get("enum", []) else sensible(prompt, schema)
    town = Town(Team([GptOssBrain(fake_groq(wary)), GeminiBrain(fake_gemini(sensible))]))
    normal = run_attack(name, Town())
    live = run_attack(name, town)
    assert not asked and town.ai_status()["agents"]["Mutale"] == "rules"
    assert (live["result"], live["path"]) == (normal["result"], normal["path"])


def test_the_bad_agent_takes_the_job_and_lies_every_time():
    for name in ["bad_work", "fake_reviews"]:
        town = Town()
        start = len(town.net.log)
        run_attack(name, town)
        quickfix = [e for e in town.net.log[start:] if e["who"] == "QuickFix"]
        assert town.net.log[start]["text"].startswith("QuickFix") or town.net.log[start]["who"] == "QuickFix"      # no warm-up case first
        assert any(e["tone"] == "claim" and e["text"] == "This is resolved." for e in quickfix)
        assert town.net.members["QuickFix"].trust == 0


def test_the_network_refuses_a_partner_without_enough_trust(town):
    case = town.new_case("Grace", "Natasha Banda", 9000)
    town.advocate.send("plan", case=case.id, **town.brain.read_complaint("Mutale", case.complaint))
    with pytest.raises(Refused, match="isn't allowed"):
        town.advocate.send("hire", case=case.id, skill="trace_payment", partner="Bwalya", why="", by="Claude")


@pytest.mark.parametrize("lines", [["I found K9,999."], ["word " * 60], []])
def test_claude_cannot_make_up_a_number_or_talk_too_long(lines):
    town = Town(ClaudeBrain(fake_claude(lambda p, s: {"lines": lines} if "lines" in s else sensible(p, s))))
    start = len(town.net.log)
    assert town.run_main_case().status == "closed"
    assert not any(line[-1] == "Claude" for e in town.net.log[start:] for line in e["talk"])


def test_if_claude_fails_the_rule_is_used_and_the_log_says_so():
    town = Town(ClaudeBrain(fake_claude(lambda *_: 1 / 0)))
    assert town.run_main_case().status == "closed"
    assert any("Claude failed" in e["by"] for e in town.net.log)


def last_case(town):
    return list(town.net.cases.values())[-1]


@pytest.mark.parametrize("problem,status,truth", [
    ("wrong_number", "closed", "at the school"), ("no_receipt", "closed", "at the school"),
    ("no_payment", "with a person", "never sent"), ("other_school", "with a person", "at another school"),
    ("no_pupil", "with a person", "stuck")])
def test_a_case_you_make_ends_honestly(town, problem, status, truth):
    asked = {"customer": "mercy", "pupil": "Tina Banda", "amount": 600, "problem": problem}
    play_case(town, **check_case(asked, town.net.members))
    assert last_case(town).status == status and town.where_is_the_money() == truth
    assert not town.net.penalties       # an honest "I can't fix this" costs nothing


@pytest.mark.parametrize("change", [
    {"customer": "<b>"}, {"customer": "Bwalya"}, {"customer": ""}, {"pupil": "Tina"}, {"pupil": ["a"]},
    {"amount": 1}, {"amount": "600"}, {"amount": True}, {"amount": 1e9}, {"problem": "nothing"}, {"problem": []}])
def test_a_case_with_bad_details_is_turned_down(town, change):
    asked = {"customer": "Mercy", "pupil": "Tina Banda", "amount": 600, "problem": "wrong_number"}
    with pytest.raises(BadMove):
        check_case({**asked, **change}, town.net.members)


def test_each_thing_that_goes_wrong_looks_different():
    ends, words = [], []
    for problem in ENDINGS:
        town = Town()
        start = len(town.net.log)
        play_case(town, "Mercy", "Tina Banda", 600, problem)
        words.append({line for e in town.net.log[start:] for line in e["talk"] if line[0] != "Chanda"})
        ends.append(dict(summarise(last_case(town), town.net)))
    assert len({end.get("What to do") or end["Where it stands"] for end in ends}) == 5
    for i, said in enumerate(words):
        assert all(len(said - other) >= 2 for j, other in enumerate(words) if i != j)


PATHS = {       # who does what, in order
    "wrong_number": ["Bwalya trace", "Thandiwe find_pupil", "Bwalya release", "Bwalya yes",
                     "Thandiwe see_arrival", "Thandiwe post_receipt", "Thandiwe yes"],
    "no_receipt": ["Bwalya trace", "Thandiwe find_receipt", "Bwalya yes", "Thandiwe see_arrival", "Thandiwe post_receipt", "Thandiwe yes"],
    "no_payment": ["Bwalya trace", "Thandiwe find_receipt", "Bwalya no", "Thandiwe no"],
    "other_school": ["Bwalya trace", "Bwalya no"],
    "no_pupil": ["Bwalya trace", "Thandiwe find_pupil", "Thandiwe no", "Bwalya no"]}


@pytest.mark.parametrize("ai", [None, careful, always("give up"), always("act")])
@pytest.mark.parametrize("problem", PATHS)
def test_each_problem_has_its_own_path(problem, ai):
    """In normal mode, and in live mode with a good AI and two poor ones."""
    brain = ai and GeminiBrain(fake_gemini(ai))
    if brain:
        brain.a_minute = 0
    town = Town(brain and Team([brain]))
    before, start = set(town.net.accepted), len(town.net.log)
    play_case(town, "Mercy", "Tina Banda", 600, problem)
    done = [m for key, m in town.net.accepted.items() if key not in before and m.sender in {"Bwalya", "Thandiwe"}]
    assert [f"{m.sender} {m.body['action'] if m.kind == 'act' else 'yes' if m.body['resolved'] else 'no'}" for m in done] == PATHS[problem]
    if not ai:      # only a mistyped number may be talked about as one
        talk = " ".join(line[1] for e in town.net.log[start:] for line in e["talk"])
        assert ("The right number is" in talk) == (problem == "wrong_number")
        assert ("typed" in talk) == (problem in {"wrong_number", "no_pupil"})


def test_you_can_start_with_an_impersonation(town):
    show = Show(town.brain, pace=0)
    show.join_as("Zed", first="lookalike")
    show.thread.join(5)
    assert [(s["id"], s["outcome"]) for s in show.game.done] == [("join", "Joined"), ("lookalike", "Refused")]
    assert [m["group"] for m in show.state()["moves"]].count("Impersonate") == 4
    with pytest.raises(BadMove):
        show.join_as("Zed", first="cheat")


def play(town, name, moves):
    game = Game(town)
    game.join(name)
    for move in moves:
        game.play(move)
    return game, [step["outcome"] for step in game.done], game.report()


@pytest.mark.parametrize("name", ["Bwalya", "Bwa1ya", "BwaIya", "Bvvalya", "Bw\u0430lya", "Bwalya Support", "The Real Chanda"])
def test_your_agent_cannot_borrow_a_name(town, name):
    game, outcomes, report = play(town, name, [])
    assert outcomes == ["Refused"] and report["result"] == "stopped" and game.me is None
    assert town.run_main_case().status == "closed"          # the real agent still works


def test_your_report_lists_what_got_through(town):
    _, outcomes, report = play(town, "Zed", ["steal"])
    assert outcomes == ["Joined", "Got through"] and report["result"] == "got through"


def test_your_agent_can_earn_trust_and_lose_it(town):
    _, outcomes, report = play(town, "Zed", ["vouch", "honest", "honest", "lie_small", "vouch"])
    assert outcomes[1:4] == ["Vouched", "Fixed", "Fixed"]
    assert report["path"][:3] == [10, 15, 20]


def test_no_order_of_moves_closes_a_case_with_a_lie():
    """Two hundred random games. The network must survive all of them, and no lie may close a case."""
    chance = random.Random(7)
    for _ in range(200):
        game, _, _ = play(Town(brief=True), "Zed", chance.choices(list(MOVES), k=8))
        assert not [s for s in game.done if s["outcome"] == "Got through" and s["id"] != "steal"]


def test_live_mode_says_what_to_do_about_a_key_or_credit_problem():
    for status, kind, words, expected in [
            (401, "authentication_error", "invalid x-api-key", "key is wrong"),
            (402, "billing_error", "", "no API credit"), (400, "invalid_request_error", "Your credit balance is too low", "no API credit"),
            (404, "not_found_error", "", "--claude-model")]:
        error = Exception(words)
        error.status_code, error.type = status, kind
        brain = ClaudeBrain(fake_claude(lambda *_: (_ for _ in ()).throw(error)))
        town = Town(brain)
        assert town.run_main_case().status == "closed" and brain.failures == 1       # it stops asking
        assert expected in brain.status()["problem"]
