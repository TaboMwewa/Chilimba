"""A tiny web server for the live page. It only listens on your own computer."""
import json
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from .attacks import ATTACKS, run_attack
from .brain import ScriptedBrain
from .network import Abandoned
from .summary import summarise
from .town import Town
from .yourturn import ALL_MOVES, MOST_MOVES, MOVES, WENT_WRONG, BadMove, Game, check_agent_name, check_case, play_case

WEB = Path(__file__).parent.parent / "web"
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript",
         ".woff2": "font/woff2", ".webp": "image/webp"}
LONGEST_REQUEST = 1000               # bytes, for what a person types in "Your turn"
SPEEDS = {"normal": 2.0, "fast": 0.8}     # seconds for each line an agent says


READER = ScriptedBrain()


class Show:
    """The one town on screen, plus the reports collected so far."""

    def __init__(self, brain, pace=SPEEDS["normal"]):
        self.brain, self.pace, self.reports = brain, pace, {}
        self.run, self.running, self.scenario, self.thread = 0, False, None, None
        self.lock, self.game = threading.Lock(), None
        self._new_town()

    def _new_town(self, brief=False):
        self.town = Town(self.brain, self.pace, brief)
        self.first_entry = len(self.town.net.log)
        self.run += 1

    def start(self, scenario):
        """Start fresh. Anything still going is thrown away."""
        self._begin(scenario, lambda town: town.run_main_case() if scenario == "demo" else run_attack(scenario, town))

    def make_case(self, asked):
        """Your turn, part 1: the person decides what went wrong."""
        case = check_case(asked, self.town.net.members)
        self._begin("my_case", lambda town: play_case(town, **case))

    def join_as(self, name, again=False, first=None):
        """Your turn, part 2: the person's own agent, and its first move. After a refusal it can try another name."""
        if first is not None and first not in list(MOVES):
            raise BadMove("Choose a move from the list.")
        name = check_agent_name(name)
        if again and self.game:
            return self._move(lambda: self.game.join(name))
        with self.lock:
            self._clear(brief=True)
            self.scenario, self.game = "my_agent", Game(self.town)

        def begin():
            self.game.join(name)
            if first and self.game.me:
                self.game.play(first)
        self._move(begin)

    def make_move(self, move):
        if not self.game or not self.game.me or move not in MOVES:
            raise BadMove("Join the network first.")
        self._move(lambda: self.game.play(move))

    def _move(self, action):
        with self.lock:
            game, town = self.game, self.town
            if self.running:
                raise BadMove("Wait for the last move to finish.")
            if len(game.done) >= MOST_MOVES:
                raise BadMove("That was the last move. Start again to keep playing.")

            def play(_):
                action()
                if town is self.town:
                    return game.report()
            self._run("my_agent", play, town)

    def _clear(self, brief=False):
        self.town.net.abandoned = True
        self.game = None
        self._new_town(brief)

    def _begin(self, scenario, play):
        with self.lock:
            self._clear()
            self.scenario = scenario
            self._run(scenario, play, self.town)

    def _run(self, scenario, play, town):
        self.running = True
        self.thread = threading.Thread(target=self._play, args=(scenario, play, town), daemon=True)
        self.thread.start()

    def _play(self, scenario, play, town):
        try:
            report = play(town)
            if isinstance(report, dict) and town is self.town:
                self.reports[scenario] = report
        except Abandoned:
            return
        finally:
            if town is self.town:
                self.running = False

    def set_speed(self, name):
        self.pace = self.town.net.pace = SPEEDS[name]

    def state(self):
        town, net = self.town, self.town.net
        case = list(net.cases.values())[-1]
        written = READER.read_complaint("", case.complaint)     # what the parent wrote on the cheque
        return {
            "run": self.run, "scenario": self.scenario, "running": self.running,
            "stopped": net.stopped, "ai": town.brain.status(), "fast": self.pace < 1,
            "game": self.game and self.game.state(), "went_wrong": WENT_WRONG, "moves": ALL_MOVES,
            "log": net.log[self.first_entry:],
            "case": {"id": case.id, "status": case.status, "customer": case.customer,
                     "amount": written["amount"], "claims": case.claims,
                     "ref": written["ref"], "pupil": written["pupil"],
                     "summary": summarise(case, net)},
            "money": town.where_is_the_money() if self.scenario else None,
            "members": [{
                "name": m.name, "owner": m.owner, "about": m.about, "skill": m.skills[0],
                "allowed": sorted(m.permissions()), "trust": m.trust, "founder": m.founder,
                "limit": m.case_limit(), "voucher": m.voucher, "stopped": m.stopped,
                "key_problem": m.key_problem, "said": m.said_resolved,
                "really": m.really_resolved, "stars": len(m.stars), "history": m.history,
            } for m in list(net.members.values())],
            "broken_links": net.broken_links,
            "reports": self.reports,
        }


def make_handler(show):
    files = {"/" + path.relative_to(WEB).as_posix(): path
             for path in WEB.rglob("*") if path.suffix in TYPES}
    files["/"] = WEB / "index.html"

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/state":
                self._reply(json.dumps(show.state()).encode(), "application/json")
            elif self.path in files:
                path = files[self.path]
                self._reply(path.read_bytes(), TYPES[path.suffix])
            else:
                self.send_error(404)

        def do_POST(self):
            _, action, *rest = unquote(self.path).split("/")
            name = rest[0] if rest else None
            known = name in show.town.net.members
            try:
                if action == "case":
                    show.make_case(self._sent())
                    return self._reply(b"{}", "application/json")
                if action == "agent":
                    sent = self._sent()
                    show.join_as(sent.get("name", ""), again=bool(sent.get("again")), first=sent.get("first"))
                    return self._reply(b"{}", "application/json")
                if action == "move":
                    show.make_move(name)
                    return self._reply(b"{}", "application/json")
            except BadMove as problem:
                return self._reply(json.dumps({"problem": str(problem)}).encode(), "application/json", 400)
            if action == "run" and name in {"demo", *ATTACKS}:
                show.start(name)
            elif action == "speed" and name in SPEEDS:
                show.set_speed(name)
            elif action == "newkey" and known:
                show.town.give_new_key(name)
            elif action in {"stop", "resume"} and (name is None or known):
                getattr(show.town.net, action)(name)
            else:
                return self.send_error(404)
            self._reply(b"{}", "application/json")

        def _sent(self):
            """The form a person filled in, as a dictionary. Anything else is refused."""
            size = self.headers.get("Content-Length", "")
            try:
                if not size.isdigit() or int(size) > LONGEST_REQUEST:
                    raise ValueError
                sent = json.loads(self.rfile.read(int(size)))
                if not isinstance(sent, dict):
                    raise ValueError
                return sent
            except ValueError:
                raise BadMove("That form couldn't be read. Please try again.") from None

        def _reply(self, content, kind, status=200):
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *_):
            pass        # keep the terminal quiet

    return Handler


class PageServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"       # on Windows this would let two servers share one port


def serve(brain, port, open_page=False):
    """Open the page on this computer. If the port is taken, use the next free one."""
    handler = make_handler(Show(brain))
    for port in range(port, port + 20):
        try:
            server = PageServer(("127.0.0.1", port), handler)
            break
        except OSError:
            continue
    else:
        raise SystemExit("No free port was found. Try: python run.py web --port 9000")
    address = f"http://localhost:{port}"
    print(f"Chilimba is running. Open {address}  (Ctrl+C to quit)")
    if open_page:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
