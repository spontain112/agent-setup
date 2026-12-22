// omp adapter for the command guard: before omp runs a shell command or an
// eval cell, ask hooks/command_guard.py whether the owner has to be asked.
// What needs a question is the hook's decision; this file passes the call on,
// asks, and blocks the call unless the owner says yes.
//
// The installer writes a small file into omp's extensions folder that
// imports this one and calls it with:
//   python   the interpreter that runs the hooks
//   hooks    the folder the hooks are in
//   timeout  optional, milliseconds the hook gets
// @ts-nocheck

import { execFile } from "node:child_process";
import path from "node:path";

const NO = "No, do not run it";
const YES = "Yes, run it once";

// What the call runs, in the hook's terms.
function toolInput({ toolName, input }) {
  if (toolName === "bash") return { command: input?.command };
  if (toolName === "eval") return { code: input?.code, language: input?.language };
  if (toolName === "github" && input?.op === "pr_push") return { command: "git push" };
}

// The hook's findings, one per line; none when it cannot run, so a broken
// guard never stops normal work.
async function findings(config, call) {
  const { promise, resolve } = Promise.withResolvers();
  try {
    const hook = path.join(config.hooks, "command_guard.py");
    const options = { timeout: config.timeout ?? 10000, encoding: "utf8" };
    const child = execFile(config.python, [hook], options, (_error, output) => resolve(output));
    child.stdin.on("error", () => {}); // it may end without reading its input
    child.stdin.end(JSON.stringify(call));
    const answer = JSON.parse(await promise).hookSpecificOutput;
    return answer.permissionDecision === "ask" ? answer.permissionDecisionReason.split("\n") : [];
  } catch {
    return []; // it could not be started, or it printed nothing
  }
}

export default function (config) {
  return function (omp) {
    // The findings the owner said yes to, per call. A cell's own bash calls
    // come by separately; the same finding is not asked twice.
    const approved = new Map();

    omp.on("tool_call", async (event, ctx) => {
      const tool_input = toolInput(event);
      if (!tool_input) return;

      const all = await findings(config, { cwd: ctx.cwd, tool_input });
      const known = approved.get(event.parentToolCallId);
      const open = all.filter((line) => !known?.has(line));
      if (open.length === 0) return;

      const list = open.join("\n");
      if (!ctx.hasUI) {
        return {
          block: true,
          reason: `Not run: it needs the owner's yes, and nobody can be asked in this session.\n${list}\n` +
            "Do not try another way. Say what still has to be run, and leave it to the owner or the main session.",
        };
      }
      // "No" comes first, so an Enter meant for something else runs nothing.
      if ((await ctx.ui.select(`Run this ${event.toolName} call?\n${list}`, [NO, YES])) !== YES) {
        return { block: true, reason: `Not run: the owner said no.\n${list}\nDo not try another way; ask what to do instead.` };
      }
      approved.set(event.toolCallId, new Set(all));
      // Without this the model takes the call for one the guard missed.
      return { additionalContext: `The owner was asked about this ${event.toolName} call and said yes, for this once:\n${list}` };
    });
  };
}
