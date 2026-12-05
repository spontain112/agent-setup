// pi adapter for OKF validate: after pi writes or edits a file, run
// hooks/okf_validate.py and, when it reports an invalid OKF bundle, add its
// explanation to the tool result so the model sees it and fixes the bundle.
//
// The installer writes a small file into pi's extensions folder that
// imports this one and calls it with:
//   python   the interpreter that runs the hooks
//   hooks    the folder the hooks are in
//   timeout  optional, milliseconds the hook gets
// @ts-nocheck

import { spawnSync } from "node:child_process";
import path from "node:path";

export default function (config) {
  return function (pi) {
    pi.on("tool_result", async (event, ctx) => {
      try {
        if (event.toolName !== "write" && event.toolName !== "edit") return;
        if (event.isError) return;
        const filePath = event.input?.path;
        if (typeof filePath !== "string") return;

        const result = spawnSync(config.python, [path.join(config.hooks, "okf_validate.py")], {
          input: JSON.stringify({ cwd: ctx.cwd, tool_input: { path: filePath } }),
          encoding: "utf8",
          timeout: config.timeout ?? 30000,
        });
        // The hook exits 0 and prints {"decision": "block", "reason": ...}
        // only when a bundle fails validation. Anything else (a missing
        // interpreter or hook, another status, a timeout, other output)
        // leaves the result alone, so a broken check never stops normal work.
        if (result.status !== 0) return;
        const out = JSON.parse(result.stdout || "null");
        if (out?.decision !== "block" || typeof out.reason !== "string" || !out.reason) return;

        return {
          content: [...(event.content ?? []), { type: "text", text: out.reason }],
          isError: true,
        };
      } catch {
        // leave the result alone
      }
    });
  };
}
