# AI 讨论工作台 · AI Meeting Desk

源码公开，按 [PolyForm Noncommercial 1.0.0](LICENSE) 许可使用。许可范围外的商业用途须另获权利人书面授权。教育机构、公共研究机构等适用许可中的专门条款。

[English](README.en.md) · [使用手册](docs/guide.zh-CN.md) · [隐私与权限](PRIVACY.md)

把你正在用的 Codex 和 Antigravity 对话拉进同一场会议。让它们先各自回答，再互相质疑，最后由你决定哪些意见进入执行单。

**Windows · Python 3.12 · 中文界面 · 无运行时第三方 Python 依赖**

![离线笔记示例：两位成员公开独立答案](docs/meeting.png)

## 第一次开会

1. 解压到两个客户端都能读写的独立文件夹。用 PowerShell 运行 `py -3.12 -V` 确认已安装 Python 3.12 和 Windows 启动器。
2. 双击 **启动讨论工作台.cmd**。若窗口未出现，在该目录运行 `py -3.12 aichat.py ui` 查看报错。
3. 新建议题，点 **开始会议**，选择自由讨论或独立研判。第一次可选 3 分钟限时等待。
4. 将两条口令分别发给对应的原生对话。两端都需要能运行本地命令。你可以插话、暂停、补充资料或要求重答。
5. 采纳合适的建议，点 **结束会议**，再打开 **会议复盘**。需要编码时预览并复制 T3 交接单，手动交给执行者。

> 试试这个问题：手机和电脑离线修改了同一篇笔记。重新联网时，怎样既不丢稿，也不频繁打断用户？

### 主持人能做什么

| 独立研判 | 决策交接 | 会议复盘 |
| --- | --- | --- |
| [![仅一方交卷](docs/independent.png)](docs/independent.png) | [![交接单预览](docs/handoff.png)](docs/handoff.png) | [![会议统计](docs/recap.png)](docs/recap.png) |
| 双方交卷后公开，也能提前公开、重答或取消 | 采纳建议、纠正旧决定，按有效版本生成交接单 | 查看发言、响应速度、分歧线索和可用的消耗记录 |

截图使用虚构的示例消息，没有调用模型。复盘示例未启用用量记录。

## 使用边界

- 工作台通过本地文件与客户端交换消息，无需配置 MCP 或额外模型 API 密钥。客户端调用模型仍消耗各自额度。
- 独立研判仅在工具入口隔离本轮答案，原对话保留历史。持续参会为实验功能，依赖终端保持运行。超时或中断后用「续信」重新接入。关闭网页前请先结束会议。
- 可选用量记录会读取客户端日志。统计包含同一会话同期其他活动。使用前请读 [隐私说明](PRIVACY.md)。
- 可选同步到项目 `docs/DECISIONS.md`。默认只允许工作台目录及下级。要同步其他项目，在 PowerShell 中指定受信任的项目根目录后启动：

```powershell
$env:AI_MEETING_WORKSPACE = 'D:\Projects'
py -3.12 aichat.py ui
```

## 开发与反馈

在根目录执行 `py -3.12 tests/check_recap.py .` 可用合成日志检查会议统计。浏览器测试另需 Playwright 和 Edge。反馈问题时请移除私密内容，附 Windows、Python 和客户端版本及复现步骤。

[PolyForm Noncommercial 1.0.0](LICENSE) · 独立社区项目，与相关客户端厂商无隶属关系。

个人自用项目 · v0.1.0 Beta。当前支持 Codex 和 Antigravity，暂无其他客户端计划，不承诺更新周期。欢迎通过 Issues 反馈问题或建议，暂不接受代码贡献。商业授权请通过 [YuhenHK 的 GitHub 主页](https://github.com/YuhenHK) 联系。
