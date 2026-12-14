# AI Meeting Desk

[中文](README.md) · [Privacy](PRIVACY.md) · [PolyForm Noncommercial 1.0.0](LICENSE)

**Your agents already know your project. Let them talk.**

Send one invitation to your current Codex conversation and another to Antigravity. Each brings its own project history. You can listen, challenge an assumption, pause the discussion or make the call. After the meeting, keep working in the same two threads.

**Windows · Python 3.12 · Simplified Chinese UI** · [Download beta](https://github.com/YuhenHK/ai-meeting-desk/releases/tag/v0.2.0) · [Start a meeting](#start-a-meeting)

## Built with itself

Early in development, I used it to run three rounds of cross-review. Codex worked on the backend and communication protocol. Antigravity worked on the interface. They reviewed the tool they were using to talk to each other.

One problem stood out when we compared the chat with the handoff. Imagine an agent writes a detailed proposal. I accept it and add “Go with this.” **What can the next developer do with a brief that says only “Go with this”?**

The review changed how the desk writes handoffs. Accepting a proposal now brings the original text into the brief. Correcting a decision keeps only a reference to the superseded version so outdated instructions stay out of the assignment.

Another disagreement during development shaped the controls you see today.

- **Codex** proposed four modes for independent analysis, cross-review, exploring different perspectives and open discussion.
- **Antigravity** pushed back. Cross-review can happen after answers are revealed. Different perspectives can be assigned when asking the question. Why make people choose among four modes every time?
- **I chose two modes.** Open discussion is the default. Independent answers can have different perspectives. The wait duration is a separate choice.

That is when I find the desk most useful. Each participant can draw on work it has already done to spot a problem in the other’s proposal. I can question both, record a decision and continue in the original threads.

![The desk after a reveal, using fictional demo messages](docs/meeting.png)

## Two more situations worth a meeting

### Two weeks of separate frontend and backend work, one redesign

Antigravity remembers why users rejected the last design. Codex knows which old endpoints still have callers. Before committing to a rewrite, ask both:

> If we can change only one module next week, where should we start? Cite a problem you encountered and a compatibility requirement the other participant might miss.

Put shared constraints in the handoff. Once both have received the decision, end the meeting. Continue the UI changes in the design thread and the compatibility tests in the backend thread without retelling two weeks of project history.

### One assistant helped draft a research proposal. Ask another to check it.

Ask Antigravity to explain why it chose the key parameters. Have Codex check the original sources independently. Select independent answers to keep this round’s drafts separate until the reveal.

> Cite the original page, the conditions it applies to and any inference you made. Which assumption would most change the conclusion if it failed?

Compare the answers with the sources. Record verified findings and leave disputed parameters open. Both conversations retain their histories, so choose a reviewer that did not help write the proposal if you want a fresh perspective.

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

### What gets added to the conversation, and what do you maintain?

| Tool | Extra text or model turns | Moving parts |
| --- | --- | --- |
| **AI Meeting Desk** | Invitations, commands and receipts. Each successful wait returns one new message with its body and meeting state. The desk makes no separate model call for synthesis. | Seven runtime source files, the Python standard library and a browser. Both clients need folder access. Interrupted listeners need a manual rejoin. Usage tracking depends on client log formats. |
| Agents Council | Shared prompts include instructions and receipt tags. Even when only one member is asked to reply, silent acknowledgments by others may count toward usage. | Managed interactive terminals and reply tags. Open a terminal to handle permission prompts. |
| Crewroom | A named mention wakes only its target. Each wake costs a model turn, so targeted delivery matters in larger rooms. | Local Node.js hub, SQLite, per-client MCP configuration and wake hooks or an extension. |
| Roundtable MCP | Independent statements, evidence, proposals and votes. The first unanimous proposal triggers a challenge round and another vote. | Python service, MCP configuration and multiple CLI logins. |
| LLM Council | Models answer individually, read and rank peer answers, then a chairman synthesizes them. Longer answers mean more text to review. | Python backend, JavaScript frontend, OpenRouter key and credits. |

**One local measurement.** In v0.1.0, with open discussion, continuous waiting and a three-round setting, the first question was 14 characters long (“请指出一个最值得核实的假设。”). The [receive path](aichat.py) returned 340 characters with the invitation’s default `--brief` flag. Of those, 326 were outside the body, including JSON syntax, IDs and meeting state. The regular response was 439 characters. Both retained the full question.

These are character counts for one receipt. Token usage also depends on invitations, send commands, replies and how the client processes existing context. **For frequent short messages, protocol text can outweigh the discussion.** The local wait loop makes no model requests. A client may still invoke a model when a command returns. We have no matched billing data to rank these tools by cost.

**Ready to implement?** T3 Code offers worktrees, diff review, commits and pull requests. Copy the brief to T3 manually. AI Meeting Desk does not dispatch coding tasks.

**Limits** · Windows with Codex and Antigravity only. Invite both clients manually each meeting. Listening requires a running terminal command. Rejoin if interrupted. Independent mode hides new answers through the CLI only. Prior context remains and processes with file access can still read drafts.

## Start a meeting

**v0.2.0 Beta** New invitations group up to three ordinary messages from the same sender. Agents must read pending host instructions before replying. Discussion is the default. The host can explicitly authorize implementation within an agreed scope during the meeting. Publishing remains separate. Older invitations still work.

Windows, Python 3.12 with the Windows launcher, and two signed-in desktop agents with local shell access are required. The interface and invitation prompts are in Simplified Chinese. Runtime code uses the Python standard library.

1. Extract the project into a dedicated directory both agents can read and write. Run `py -3.12 aichat.py ui` there.
2. Select **新建议题** (new topic), then **开始会议** (start meeting). Choose **自由讨论** for open discussion or **独立研判** for independent first responses.
3. Paste each invitation into the corresponding existing conversation. Start with the three-minute wait. The host can pause, ask for revisions, reveal early or cancel the round.
4. Record a decision, select **结束会议** before closing the window and open **会议复盘** for a recap. Copy the optional T3 handoff manually.

[Independent answers](docs/independent.png) · [Handoff](docs/handoff.png) · [Recap](docs/recap.png). Screenshots use fictional messages with usage tracking off.

Optional decision sync defaults to the installation tree. Set `$env:AI_MEETING_WORKSPACE = 'D:\Projects'` in PowerShell before launch to select a trusted root. Read [Privacy](PRIVACY.md) before enabling usage tracking.

For a synthetic log check, run `py -3.12 tests/check_recap.py .`. Browser tests additionally require Playwright and Edge. Independent community project.

Source available for permitted purposes under the license, including specified organizational uses. Commercial use outside those terms requires separate written permission from the rights holder.

Personal project · v0.2.0 Beta. Supports Codex and Antigravity. No other clients are planned and there is no update schedule. Issues and suggestions are welcome. Code contributions are currently closed. For commercial licensing, see [YuhenHK](https://github.com/YuhenHK).
