// omp adapter for the skills guard: before omp writes or edits a file, ask
// hooks/skills_guard.py whether the call may go ahead. The decision is the
// hook's; this file only passes the call on and translates the answer.
//
// The installer writes a small file into omp's extensions folder that
// imports this one and calls it with:
//   python   the interpreter that runs the hooks
//   hooks    the folder the hooks are in
//   timeout  optional, milliseconds the hook gets
// @ts-nocheck

import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

// omp's edit has several input formats, chosen per model. A new file comes
// with a `path` or as a line in a patch, which has the form Codex uses. The
// other formats change files that exist, which the guard always allows.
function toolInput(event) {
  if (event.toolName !== "write" && event.toolName !== "edit" && event.toolName !== "apply_patch") return;
  const { path: filePath, input } = event.input ?? {};
  if (typeof filePath === "string") return { path: filePath };
  if (typeof input === "string" && input.trimStart().startsWith("*** Begin Patch")) return { command: input };
}

export default function (config) {
  return function (omp) {
    omp.on("tool_call", async (event, ctx) => {
      // omp blocks the call when this throws, so nothing may escape.
      try {
        const tool_input = toolInput(event);
        if (!tool_input) return;

        // Python itself exits with status 2 when it cannot open the program.
        const hook = path.join(config.hooks, "skills_guard.py");
        if (!fs.existsSync(hook)) return;

        const result = spawnSync(config.python, [hook], {
          input: JSON.stringify({ cwd: ctx.cwd, tool_input }),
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
