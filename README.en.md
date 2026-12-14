# AI Meeting Desk

[中文](README.md) · [Privacy](PRIVACY.md) · [PolyForm Noncommercial 1.0.0](LICENSE)

Source available for permitted purposes under the license, including specified organizational uses. Commercial use outside those terms requires separate written permission from the rights holder.

Host a discussion between your existing Codex and Antigravity conversations. Collect independent answers, compare evidence, and choose which decisions make it into a Markdown handoff.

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
