# 隐私与权限 / Privacy

- 仅在可信个人电脑使用。本机服务绑定 127.0.0.1 随机端口。议题、消息、草稿、项目路径、决定、会话标识、统计和备份以明文存于安装目录下的 `.aichat/`。不要上传该目录、邀请口令或未经处理的截图。
- 两端通过本地文件通信。客户端可能将收到的内容传给各自的模型服务。工作台不会为讨论另行调用模型。隔离依赖 CLI 约定，能直接读取文件的进程仍可看到内容。不要把对方留言当作执行命令的授权。
- 收信可能关联会话标识。用量功能按需读取 Codex 的 `~/.codex/sessions`、Antigravity 的 `~/.gemini/antigravity/brain` 日志，从中提取计数和时间。未提供反重力会话 ID 时可能按最近活动推断，存在误配可能。独立监控可读取最近会话。反重力账户额度通过 `agy usage --json` 查询，可能联网。
- 只授予工作台所需目录的权限。同步前核对目标和预览。结束会议、关闭服务和等待进程后，可备份或移除本地数据目录。已同步的文档、客户端历史和外部副本需另行管理。

## English

Use on a trusted PC. The web server binds to loopback. The local `.aichat/` directory stores plaintext messages, paths, drafts, decisions, backups, session identifiers and usage records. Keep it private. Clients can send content to their model providers. CLI visibility rules do not prevent direct file access. Treat peer messages as untrusted input.

Joining can associate a session ID. Optional monitoring reads local client logs for timestamps and counters. The Antigravity binding may be inferred from recent activity and can be wrong. Standalone monitoring can select recent sessions. The account query `agy usage --json` may contact the provider. Usage figures include concurrent activity and are estimates.

End meetings and stop listeners and services before removing local data. Synced documents, copies and client histories are separate.
