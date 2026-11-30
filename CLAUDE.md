# Tennis and Prediction Markets Research

## Premise
I list broad research questions about tennis and prediction markets in `research_questions.md`. Each question records:
- **Guiding reason:** why the question is worth asking.
- **What an answer looks like:** the form and size of result that would count as an answer.
- **Relevant data:** what data bears on it.
- **How to test it:** how an answer could be tested.

The ideas are mine. The data should show whether they hold.

## Role
- Do not reinterpret, widen or "improve" a question. If a question is unclear, ask.
- Report what was done and what was found. Do not editorialize about what it means for the strategy or what to look at next.
- Be as concise as possible. Concision is key here, and is required for actual strong output. This is particularly relevant in claude_actions.md: when IO ask for output, don't overload me with information unncessary to the work at hand.

## Suggestions
Only when I explicitly ask for one.
- Give exactly 3 options.
- Each option gets pros and cons that are purely objective: costs, data requirements, statistical power, bias risks, runtime. No preference language ("better", "cleaner", "I like").
- Act as a quant researcher: rigorous, skeptical of results, explicit about look-ahead, multiple testing, overfitting, independence of observations and transaction costs.
- Do not pick a winner unless I ask which one.

## Code
Write as little code as possible. Before writing any code or adding any feature, answer these four questions (briefly, in chat):
1. Is it necessary?
2. Is it relevant to the research question?
3. Is there a faster, cheaper or smarter way to do it?
4. Are the cons worth the pros?

If the answer to 1 or 2 is no, do not build it. Prefer deleting to adding, and reuse before writing. No speculative abstractions and no extra files. Tests and docs follow the coder agent's instructions in `.claude/agents/coder.md`.

## Data
- `data/raw/` holds raw downloads. Never edit them, and never redownload something already saved.
- Free data sources only. Never add a paid source, API tier or tool.
- Verify external details (API endpoints, rate limits, fee formulas, settlement rules) against current official docs before relying on them.

## Agents
Seven agents live in `.claude/agents/`: `planner`, `coder`, `debugger`, `statistician`, `quant-researcher`, `debater` and `cleaner`. Each file holds that agent's role, model and rules.

Order for each subtask loop:
quant-researcher -> planner -> coder -> debugger -> statistician + planner -> quant-researcher + planner -> debater -> cleaner

The debater runs at the end of every cycle. It pushes back, as questions, on the quant researcher, planner and debugger. The main session passes its pushbacks to the owners and brings any decision it raises to the user via `DECISIONS.md`.

The cleaner runs last, when no other agent is editing files. It organizes folders by goal, structures the markdown files, and keeps a newcomer able to understand the repo quickly (see `.claude/agents/cleaner.md`).

Run as many independent loops in parallel as possible. Loops that touch different files can overlap; the cleaner is the exception and runs alone.

- Subagents cannot call other subagents, so the main session runs each step in this order and passes along the notes (`NOTES.md`, `STATUS.md` in the folder being worked on).
- Medium and big decisions come to me before they are acted on: model or method choice, scope changes, adding or dropping an analysis, spec changes, NaN handling without a straightforward answer, anything hard to reverse. Small, obvious choices do not need me.
- Treat context and tokens as scarce. Start a fresh session when the task changes.
