# AI Meeting Desk

[中文](README.md) · [Privacy](PRIVACY.md) · [PolyForm Noncommercial 1.0.0](LICENSE)

Source available for permitted purposes under the license, including specified organizational uses. Commercial use outside those terms requires separate written permission from the rights holder.

Host a discussion between your existing Codex and Antigravity conversations. Collect independent answers, compare evidence, and choose which decisions make it into a Markdown handoff.

## When to use it

If each conversation already knows part of the problem, ask both agents the same question without copying replies back and forth.

- **Design reviews.** For an offline notes app, ask one agent to assess data loss and the other to assess interruptions to the writer. Reveal both answers, discuss trade-offs, then choose a policy.
- **Source checks.** Ask each agent to distinguish quotations from inferences. Request a revision or keep a disagreement open until you have better evidence.
- **Development handoffs.** Turn accepted proposals and later corrections into a Markdown brief for a developer or T3 Code. Revisit decisions and available usage records later.

For a quick one-off comparison, two client windows may be simpler. Both agents need access to the same directory and a separate invitation for each meeting.

## Choosing a tool

| Tool | Choose it when you want to… | How it works |
| --- | --- | --- |
| **AI Meeting Desk** | Chair a meeting between two existing conversations and make the final call | Native clients exchange local files. Independent answers appear together once both arrive. The host can reveal early or request a revision. |
| [Agents Council](https://github.com/MrLesk/agents-council) | Compare several CLIs and operate their terminals in a browser | Runs interactive processes. In independent mode, agents see each other’s replies with your next message. |
| [Crewroom](https://github.com/ptrip3/crewroom) | Wake specific agents by mentioning them in a shared room | Uses MCP and client hooks or an Antigravity extension to listen for messages. |
| [Roundtable MCP](https://github.com/WenzhuoXu/roundtable-mcp) | Have three models seek agreement on a written resolution | Participants make independent opening statements, debate proposals and vote. |
| [T3 Code](https://github.com/pingdotgg/t3code) | Implement, review and ship code in parallel | Threads can use separate Git worktrees with diff review, commits and pull requests. |

This comparison summarizes the projects’ public READMEs. It is not a hands-on benchmark. Copy the T3 handoff manually to start implementation.

![Two independent answers about offline editing](docs/meeting.png)

## Start a meeting

Windows, Python 3.12 with the Windows launcher, and two signed-in desktop agents with local shell access are required. The interface and invitation prompts are in Simplified Chinese. Runtime code uses the Python standard library.

1. Extract the project into a dedicated directory both agents can read and write. Run `py -3.12 aichat.py ui` there.
2. Select **新建议题** (new topic), then **开始会议** (start meeting). Choose **自由讨论** for open discussion or **独立研判** for independent first responses.
3. Paste each invitation into the corresponding existing conversation. Start with the three-minute wait. The host can pause, ask for revisions, reveal early or cancel the round.
4. Record a decision, select **结束会议** before closing the window and open **会议复盘** for a recap. Copy the optional T3 handoff manually.

[Independent answers](docs/independent.png) · [Handoff](docs/handoff.png) · [Recap](docs/recap.png). Screenshots use fictional messages with usage tracking off.

The CLI hides pending answers from peers within the current round. Both agents retain prior context and can access shared files. Continuous listening is experimental and requires a running terminal command. Rejoin after an interruption. No extra model keys or MCP setup are required. Agent turns still use your subscriptions.

Optional decision sync defaults to the installation tree. Set `$env:AI_MEETING_WORKSPACE = 'D:\Projects'` in PowerShell before launch to select a trusted root. Read [Privacy](PRIVACY.md) before enabling usage tracking.

For a synthetic log check, run `py -3.12 tests/check_recap.py .`. Browser tests additionally require Playwright and Edge. Independent community project.

Personal project · v0.1.0 Beta. Supports Codex and Antigravity. No other clients are planned and there is no update schedule. Issues and suggestions are welcome. Code contributions are currently closed. For commercial licensing, see [YuhenHK](https://github.com/YuhenHK).
