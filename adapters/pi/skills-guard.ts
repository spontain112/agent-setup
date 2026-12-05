// pi adapter for the skills guard: before pi writes or edits a file, ask
// hooks/skills_guard.py whether the call may go ahead. The decision is the
// hook's; this file only passes the call on and translates the answer.
//
// The installer writes a small file into pi's extensions folder that
// imports this one and calls it with:
//   python   the interpreter that runs the hooks
//   hooks    the folder the hooks are in
//   timeout  optional, milliseconds the hook gets
// @ts-nocheck

import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

export default function (config) {
  return function (pi) {
    pi.on("tool_call", async (event, ctx) => {
      try {
        if (event.toolName !== "write" && event.toolName !== "edit") return;
        const filePath = event.input?.path;
        if (typeof filePath !== "string") return;

        // Python itself exits with status 2 when it cannot open the program.
        const hook = path.join(config.hooks, "skills_guard.py");
        if (!fs.existsSync(hook)) return;

        const result = spawnSync(config.python, [hook], {
          input: JSON.stringify({ cwd: ctx.cwd, tool_input: { path: filePath } }),
          encoding: "utf8",
          timeout: config.timeout ?? 10000,
        });
        // Exit status 2 means "block". Anything else (a missing interpreter
        // or hook, another status, a timeout) lets the call through, so a
        // broken guard never stops normal work.
        if (result.status === 2) {
          return { block: true, reason: (result.stderr || "").trim() || "Blocked by the skills guard" };
        }
      } catch {
        // allow
      }
    });
  };
}
