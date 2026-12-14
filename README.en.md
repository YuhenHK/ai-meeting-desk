# AI Meeting Desk

[中文](README.md) · [Privacy](PRIVACY.md) · [PolyForm Noncommercial 1.0.0](LICENSE)

**Your agents already know your project. Let them talk.**

You and Codex have traced a bug that loses edits during sync. In another conversation, you and Antigravity have tried three conflict prompts and learned which one interrupts the writer most. Now you have a question for both of them.

> A phone and a laptop edited the same paragraph offline. When they reconnect, can we keep both versions and let the writer keep typing?

AI Meeting Desk lets you chair a meeting across **your existing Codex and Antigravity conversations**. Paste one invitation into each client. Both assistants can draw on the work you’ve already done together, without starting fresh sessions, setting up another model API key or relaying every reply by hand.

**Windows · Python 3.12 · Simplified Chinese UI** · [Download beta](https://github.com/YuhenHK/ai-meeting-desk/releases/tag/v0.1.0) · [Start a meeting](#start-a-meeting)

![Two independent answers about offline editing](docs/meeting.png)

## One meeting, two ongoing conversations

**Before the meeting**, Codex knows how edits are stored. Antigravity knows what the writer sees. The desk shares what participants post to the meeting and keeps the two chat histories separate. Include any constraints both agents need in your opening question.

**During the meeting**, choose independent answers so each participant commits to a proposal before seeing the other’s. After the reveal, ask “If the writer ignores the prompt and closes the app, will both versions survive?” You can settle the data requirement and leave the wording open, even if the agents disagree.

**After the meeting**, suppose you decide to keep both versions and put a quiet indicator beside the title. Check that both agents received the decision, then end the meeting. Ask Codex to add a reconnection test in the original debugging thread and Antigravity to revise the indicator in the original design thread. Or export the accepted requirements for someone else to implement.

## When is a meeting worth it?

Bring the agents together when they have different evidence and you want to understand why their recommendations differ. For two short answers, the original windows may be enough.

| Scenario | Give each participant a different question | Leave with |
| --- | --- | --- |
| Research | Where does the source say this? Do the original conditions apply here? | Page references, gaps in the evidence and narrower claims |
| Product design | Two devices edit one note offline. Where could text get lost? When would a prompt interrupt the writer? | A conflict policy and reconnection tests |
| Code review | Ask both to read the same diff. Can one reproduce a failure while the other looks for counterexamples and missing tests? | Reproduction steps, priorities and a handoff |
| Personal decisions | What fits the budget? What would change the recommendation? | A rationale, objections and conditions for revisiting the choice |

## Choosing a tool

**Considering [Crewroom](https://github.com/ptrip3/crewroom)?** Both tools connect existing sessions. Choose Crewroom if you want a mention to wake an agent across clients. Choose AI Meeting Desk if you want independent proposals, a pause for your decision and a record of which decisions still apply. The trade-off is a manual invitation each meeting and a manual rejoin if listening stops.

### Setup and usage costs

| Tool | Where conversations run | What you need |
| --- | --- | --- |
| **AI Meeting Desk** | Your two existing desktop conversations | Both clients must run commands in a shared folder. Python standard library only. No MCP or additional model keys. Client turns still consume account quota. |
| [Agents Council](https://github.com/MrLesk/agents-council) | Separate interactive CLI processes with browser terminal access | Signed-in agent CLIs and Bun when running from source |
| [Crewroom](https://github.com/ptrip3/crewroom) | Client sessions in a local MCP chatroom | A Node.js hub and client hooks or an Antigravity extension for targeted wake-ups |
| [Roundtable MCP](https://github.com/WenzhuoXu/roundtable-mcp) | Three CLI seats, with an option to use the convening Claude session | MCP setup and CLI logins without separate API keys |
| [LLM Council](https://github.com/karpathy/llm-council) | Multiple models queried through OpenRouter | Python backend, web frontend, OpenRouter key and credits |
| [T3 Code](https://github.com/pingdotgg/t3code) | Coding threads with optional Git worktrees | Signed-in coding tools |

### What happens after you ask a question?

| Capability | AI Meeting Desk | Agents Council | Crewroom | Roundtable MCP | LLM Council |
| --- | --- | --- | --- | --- | --- |
| Independent first answers | ✅ Optional perspectives | ✅ Optional | — | ✅ Parallel openings | ✅ Separate answers |
| When peers see answers | Both submit or host reveals early | Next user message in independent mode | Room delivery | After opening statements | Anonymous second-stage review |
| Host can request a new independent answer or reveal early | ✅ | — | — | — | — |
| Discussion limits | Pause for host after a chosen round count | One follow-up each by default | By default, wake-ups pause after 30 agent posts in 20 minutes without you | Turn and time limits | Three stages |
| Who decides | Host can record dissent | User compares replies | Participants can append decisions | Vote, challenge and vote again, possibly unresolved | Chairman model synthesizes |
| Takeaways | Current decisions, optional ADR and handoff | Transcript, Markdown and PDF | Optional shared notes | Proposals, votes and HTML record | Synthesis and rankings |
| Both account quotas and per-meeting token recap | ✅ Optional, includes cache usage | — | — | — | — |

✅ indicates documented support. A dash means the linked README does not clearly document that capability. This is a documentation comparison, not a hands-on benchmark or cost ranking.

**Ready to implement?** T3 Code offers worktrees, diff review, commits and pull requests. Copy the brief to T3 manually. AI Meeting Desk does not dispatch coding tasks.

**Limits** · Windows with Codex and Antigravity only. Invite both clients manually each meeting. Listening requires a running terminal command. Rejoin if interrupted. Independent mode hides new answers through the CLI only. Prior context remains and processes with file access can still read drafts.

## Start a meeting

Windows, Python 3.12 with the Windows launcher, and two signed-in desktop agents with local shell access are required. The interface and invitation prompts are in Simplified Chinese. Runtime code uses the Python standard library.

1. Extract the project into a dedicated directory both agents can read and write. Run `py -3.12 aichat.py ui` there.
2. Select **新建议题** (new topic), then **开始会议** (start meeting). Choose **自由讨论** for open discussion or **独立研判** for independent first responses.
3. Paste each invitation into the corresponding existing conversation. Start with the three-minute wait. The host can pause, ask for revisions, reveal early or cancel the round.
4. Record a decision, select **结束会议** before closing the window and open **会议复盘** for a recap. Copy the optional T3 handoff manually.

[Independent answers](docs/independent.png) · [Handoff](docs/handoff.png) · [Recap](docs/recap.png). Screenshots use fictional messages with usage tracking off.

Optional decision sync defaults to the installation tree. Set `$env:AI_MEETING_WORKSPACE = 'D:\Projects'` in PowerShell before launch to select a trusted root. Read [Privacy](PRIVACY.md) before enabling usage tracking.

For a synthetic log check, run `py -3.12 tests/check_recap.py .`. Browser tests additionally require Playwright and Edge. Independent community project.

Source available for permitted purposes under the license, including specified organizational uses. Commercial use outside those terms requires separate written permission from the rights holder.

Personal project · v0.1.0 Beta. Supports Codex and Antigravity. No other clients are planned and there is no update schedule. Issues and suggestions are welcome. Code contributions are currently closed. For commercial licensing, see [YuhenHK](https://github.com/YuhenHK).
