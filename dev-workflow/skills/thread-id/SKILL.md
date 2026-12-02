---
name: thread-id
description: Reports the ID, link and title of the T3 thread this agent runs in, in T3 Code sessions. Trigger phrases — "what is this thread id", "thread id?", "which thread is this", "give me this thread's link", "current T3 thread".
---

# thread-id

Answers with the identity of the current T3 thread, read live from the T3 MCP
server.

## Procedure

1. **Load the tools.** The T3 MCP tools are deferred. Load them with
   ToolSearch, query `select:mcp__t3-code__t3_thread_list,mcp__t3-code__t3_thread_read`.
   Try the load once before deciding they are absent. If that select matches
   nothing, run ToolSearch once more with the keyword query `t3_thread_list`,
   since the server prefix can differ by host.

2. **Get the current thread ID.** Call `t3_thread_list` with `limit: 1`. Its
   top-level `currentThreadId` field is the ID of the thread this agent runs
   in. The `threads` array is paginated, newest first, and may not contain
   the current thread, so read `currentThreadId` alone.

3. **Read the thread.** Call `t3_thread_read` with
   `threadId: <currentThreadId>`, `limit: 1` and `maxCharsPerItem: 200`.
   `thread.link` is a markdown link, `[Title](t3-thread://v2/<env>/<threadId>)`.
   Take `thread.title`; add `thread.status`, `thread.worktreePath` and
   `thread.branch` when the user wants them. If `t3_thread_read` fails, report
   the ID from step 2 and say the link could not be read; never build the link
   by hand.

4. **Reply** with the thread ID, `thread.link` verbatim (copied, never rebuilt
   by hand) and the title. If this context already holds a Claude or Codex
   session ID (for example a SessionStart hook's `sessionId`), add it, labelled
   as the session ID, since it differs from the thread ID.

## Not a T3 thread

If the tools cannot be loaded, or `currentThreadId` is missing or null, say
this session is not running as a T3 thread (for example plain terminal
`claude`, or Codex without T3) and that it has no thread ID. Report only what
the tools returned: an ID comes from step 2 or not at all.
