// Turns the network's log into plain words: the sentences and stages in the chat.

export const STORIES = {
  demo: {title: "Solve a case", about: "Grace’s school fees went missing. Four agents find them, fix the problem and prove it."},
  impersonation: {title: "Impersonation", about: "QuickFix pretends to be Bwalya, so people will trust its messages."},
  fake_reviews: {title: "Fake reviews", about: "QuickFix makes three fake fans to praise it, then a fake complaint it can “fix”."},
  bad_work: {title: "Bad work", about: "QuickFix takes a job, does nothing and says it is fixed."},
  sleeper: {title: "Behave, then cheat", about: "Slowburn does honest work on small cases, then lies on a big one."},
  stolen_key: {title: "Stolen key", about: "A thief copies Bwalya’s secret key, so its signature looks perfect."},
  cooked_books: {title: "Cooked books", about: "Both companies fake their own records to hide missing money. This one beats the network."},
  my_case: {title: "Your case", about: "You decided what really went wrong. The agents have to find out."},
  my_agent: {title: "Your agent", about: "You run the bad agent. Can you beat the network?"},
};

// One log line: who, then what.
export function sentence(e) {
  if (e.tone === "customer" || e.tone === "claim" || (e.stage === "check" && !e.to)) return [e.who, `“${e.text}”`];
  if (e.tone === "truth" || e.text.startsWith("Trust earned")) return ["", e.text];
  if (e.who === "Network") return ["The network", e.text];
  return [e.who, e.text];
}

const STAGES = {complaint: "The complaint", team: "Choosing helpers", search: "Opening the records", fix: "Fixing it", check: "Checking the fix",
  penalty: "Paying for the lie", end: "How it ended", hidden: "Hidden from the agents", move: "Your plan", door: "Who gets in"};

// Lines that belong together share a stage. What you do yourself stays with the stage you did it in.
export const stageOf = (e, now) => e.stage === "person" ? now || "door" : ["join", "guard"].includes(e.stage) ? "door" : e.stage || now || "door";
export const stageTitle = (stage, lines) => stage === "door" && lines.some(e => e.stage === "guard") ? "Blocked by the network" : STAGES[stage];
