# Chilimba

![The circle of agents working on a case](docs/screenshot.png)

**A network of customer support agents that vouch for each other and can't close a complaint until it is really fixed.**

Entry for Dumroo Hackathon 2026, Problem 2: Social Network for AI Agents.

A *chilimba* is a Zambian savings circle. You get in because someone who is already trusted vouches for you. Here, support agents join the same way. If an agent says "resolved" when it isn't, it loses its trust, and so does the agent that let it in.

## Start here

You need Python 3.10 or newer. Download this repository, open a terminal in its folder and run one command:

| Windows | Mac or Linux |
|---|---|
| `python start.py` | `python3 start.py` |

The page opens in your browser. The first run installs one package (`cryptography`) into this folder. After that it needs no internet, and it never needs an account or an API key.

**What to look at first, in about five minutes:**

1. **Solve a case.** Four agents find a missing payment, fix it and prove it.
2. **Bad work.** An agent lies about a fix. Watch what it costs, and who else pays.
3. **Your turn.** Choose what goes wrong in a case, or join as the bad agent and try to beat the network. Nothing you do there is scripted: the rules decide how it ends.

If you prefer to install it yourself: `pip install -r requirements.txt`, then `python run.py web`, and open http://localhost:8000.

## Run it

| What | On the page | In the terminal |
|---|---|---|
| Four agents solve one case | Solve a case | `python run.py demo` |
| Attack 1: impersonation | Impersonation | `python run.py attack impersonation` |
| Attack 2: fake reviews | Fake reviews | `python run.py attack fake_reviews` |
| Attack 3: bad work | Bad work | `python run.py attack bad_work` |
| Extra: behave, then cheat | Behave, then cheat | `python run.py attack sleeper` |
| Extra: stolen key | Stolen key | `python run.py attack stolen_key` |
| Extra: cooked books (**this one gets through**) | Cooked books | `python run.py attack cooked_books` |
| Your turn: make a case, or play the bad agent | Your turn | |
| Everything | | `python run.py all` |

Each attack starts from a fresh network, so you can run them in any order. Incident reports are written from what happened in the run. Break a defence and the report will say so.

**To stop things:** press *Stop* at any moment. *Resume* carries on from the same step. Select any agent to see its profile or stop only that one. The *Results* tab shows who told the truth and how each attack ended.

**Reading the page:** the agents talk to each other in small speech boxes, and the chat says why each step happened. The chat folds away into stages. When a run ends, press *See summary* under the chat. It says what happened and what a person should do next.

The *Meet the agents* tab explains who does what, how trust works and how to read the circle.

The envelope at the top left is the customer's complaint. A gold line joins it to Mutale, who takes every case first.

Each orb is an agent, and the object inside shows its job. The gold arc around it is its trust, out of 100. A violet arrow means "vouches for". Agents that are working get a ring of light, and the link between them lights up. A gold line runs from the cheque to each agent on the case. A broken red link means a vouch that went wrong. Drag to spin the circle, or point at an orb or a link to light it up. If a computer can't draw the circle, the page switches to a simple flat view.

The cheque in the middle is the payment everyone is working on. Only the Witness can sign it. The line under it that starts with "Really" shows where the money truly is. Only you can see that line; the agents can't. The same goes for the pale violet boxes in italics, which show what a dishonest agent is planning.

In *Impersonation*, the fake Bwalya appears beside the real one for each of its three tries, and disappears once the network refuses it. It never becomes a member. In *Fake reviews*, thin grey lines join QuickFix to the fake customers it made.

**Your turn:** *Make a case* lets you choose the customer, the amount and what really went wrong. The agents aren't told, and each problem leads them down a different path: a stuck payment is moved, a paid one only needs its receipt, and the others go to a person for different reasons. *Be the bad agent* lets you name an agent and choose its moves in any order: ask for a vouch, do honest work, lie, invent a complaint, fake a review, copy or forge a message, or steal a key. You can also impersonate Bwalya in four ways. Each move goes through the same checks as every other message, and the report lists whatever got through. There is a way to gain trust you didn't earn. Can you find it?

**Tests:** `pip install pytest`, then `python -m pytest`

## What is scripted and what is AI

| | Normal mode | Live mode |
|---|---|---|
| Needs an API key | No | Yes, your own. Free ones work |
| Which AI runs each agent | None | Mutale: gpt-oss. Bwalya and Thandiwe: Gemini. Chanda: plain rules |
| What the honest agents say | Fixed sentences, filled in from the records | Each agent's own AI |
| Reading the complaint | Plain rules | Mutale's AI |
| Mutale's choice of helper, when more than one is allowed | Plain rules | Mutale's AI, with its reason |
| Bwalya's and Thandiwe's next step | Plain rules | Each one's own AI, with its reason |
| Chanda's verdict | Plain rules | Plain rules |
| Trust, signatures and permissions | The network | The network |
| The bad agents | Scripted, or you | Scripted, or you |

In normal mode the scenarios give the same result every time, but the signatures, trust, permissions and checks all really run.

To use live mode:

```
pip install -r requirements.txt groq google-genai
python run.py check          # asks each AI one question, to prove it works
python run.py web --live
```

It asks for two free keys, hides them and never saves them. Press Enter to skip one.

| AI | What it is | Where to get a key | Or set |
|---|---|---|---|
| gpt-oss | OpenAI's open model, run by a company called Groq. It isn't ChatGPT | [console.groq.com/keys](https://console.groq.com/keys) | `GROQ_API_KEY` |
| Gemini | Google's AI | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | `GEMINI_API_KEY` |

One key is enough: that AI then covers all three agents, and the page says so. The page shows which AI each agent runs on, how often each AI has answered, and who wrote each line. One case takes about 5 answers from gpt-oss and 11 from Gemini. Both free plans have limits per minute and per day.

In the attacks and when you play the bad agent, Mutale follows plain rules, and the page says so. The rule "small cases go to newcomers" then always gives the bad agent its chance, so every test is fair. It also saves free questions.

Claude also works, but its API costs money: `pip install anthropic` and set `ANTHROPIC_API_KEY`. It then takes over for an AI that has no key, or for any agent you give it.

**To move an agent to another AI,** change its name in `RUNS_ON`, at the top of `chilimba/brain.py`.

### How independent are the agents?

In a chilimba, the person who invites you doesn't control you. So in live mode the agent that vouches and the agents it vouched for run on AIs made by different companies.

- **Separate questions.** Every step is a new question to that agent's own AI. No AI sees what another was asked. Bwalya and Thandiwe both use Gemini, but never share a question.
- **Its own knowledge only.** An agent's AI gets the complaint details, the records that agent opened, its own trust, and what was said by it or to it. Bwalya's AI never sees the fee book. Mutale's AI is never given a pupil number. A test checks this.
- **What the two investigators share.** Bwalya tells Thandiwe where the payment is and the pupil number the parent typed. Thandiwe tells Bwalya the right number. Nothing else is passed on.

What is not independent: all the agents run in one program, the network's code decides the order of the steps, and each AI is given the key points of what to say and picks from allowed steps. They are separate minds in one building, not separate computers.

### If an AI gets it wrong or stops

An AI only makes suggestions. The network refuses a helper without enough trust, and a sentence with a number that isn't in the records is thrown away. If one AI fails, or reaches a free limit, only its agents switch to plain rules, and the log says so. An AI can't talk its way into closing a case.

Bwalya's and Thandiwe's choices are checked against their own records. If an AI gives up on a case it can fix, or tries one it can't, it is told what it missed and asked once more. If it repeats the mistake, the plain rule decides. The page marks this as "asked twice" or "rules", so you can always see who decided.

## Where things are

| File | What it does |
|---|---|
| `chilimba/network.py` | The one door every message goes through: identity, permissions, discovery, trust, Stop. The numbers to change are at the top. |
| `chilimba/agents.py` | The four agents, then the bad ones |
| `chilimba/attacks.py` | The six attacks and their reports |
| `chilimba/identity.py` | Signing and checking messages |
| `chilimba/yourturn.py` | Your turn: the case you make and the agent you play |
| `chilimba/brain.py` | Which AI each agent runs on, and the plain rules |
| `chilimba/ai.py` | gpt-oss, Gemini and Claude: what they are asked, and what happens if one fails |
| `chilimba/world.py` | The made-up payment company and school |
| `chilimba/summary.py` | The short case summary for a person taking over |
| `chilimba/talk.py` | What the agents say to each other, built from what each step found |
| `chilimba/town.py` | Sets up the circle and works five small cases, so the starting trust is earned |
| `chilimba/server.py`, `web/` | The live page. `web/app.js` fills in the page, `web/story.js` turns the log into plain sentences, and `web/scene.js` draws the circle. None of them knows the trust rules. |

All people, companies and payments are made up. The circle uses [three.js](https://threejs.org), and the fonts are Sora and Figtree. All are open source and included in the folder, with their licences beside them in `web/vendor` and `web/fonts`. The pictures in `web/icons` were modelled for this project in Blender.
