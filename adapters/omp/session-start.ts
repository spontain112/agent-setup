// omp adapter for session start: when an omp session starts, is switched to
// or is cleared, run hooks/session_start.py, the one program every agent
// runs then. What it does is decided there, not here. When it prints session
// context (the owner's opt-in), the context goes to the model with the next
// prompt, hidden in the transcript.
//
// The installer writes a small file into omp's extensions folder that
// imports this one and calls it with:
//   python   the interpreter that runs the hooks
//   hooks    the folder the hooks are in
//   timeout  optional, milliseconds the program gets
// @ts-nocheck

import { spawn } from "node:child_process";
import path from "node:path";

// The context session_start.py prints for this session, or "". Never rejects.
function sessionContext(config, session) {
  return new Promise((resolve) => {
    // session_start.py stops its own tasks after 20 seconds, and omp gives
    // the handler that waits for this 30.
    const child = spawn(config.python, [path.join(config.hooks, "session_start.py")], {
      stdio: ["pipe", "pipe", "ignore"],
      timeout: config.timeout ?? 25000,
    });
    let output = "";
    child.stdout.setEncoding("utf8").on("data", (chunk) => (output += chunk));
    child.on("error", () => resolve("")); // a missing interpreter is not omp's problem
    child.on("close", () => {
      try {
        const text = JSON.parse(output).hookSpecificOutput.additionalContext;
        resolve(typeof text === "string" ? text : "");
      } catch {
        resolve(""); // no context: it printed nothing
      }
    });
    child.stdin.on("error", () => {}); // it may end without reading its input
    child.stdin.end(JSON.stringify(session));
  }).catch(() => ""); // it could not even be started
}

export default function (config) {
  return function (omp) {
    let pending; // the context the model has not been given yet

    // Not waited for: omp starts without delay.
    const start = (_event, ctx) => {
      pending = undefined;
      if (ctx.agent?.kind === "sub") return; // a subagent has its task from its parent
      pending = sessionContext(config, { session_id: ctx.sessionManager.getSessionId(), cwd: ctx.cwd });
    };
    for (const event of ["session_start", "session_switch", "session_clear"]) omp.on(event, start);

    omp.on("before_agent_start", async () => {
      const content = await pending;
      if (content) return { message: { customType: "agent-setup-session-context", content, display: false } };
    });
    // omp may ask again before it accepts a prompt; only then is it given.
    omp.on("agent_start", () => {
      pending = undefined;
    });
  };
}
