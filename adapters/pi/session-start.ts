// pi adapter for session start: when a pi session starts or is resumed,
// run hooks/session_start.py, the one program every agent runs then. What
// it does is decided there, not here.
//
// The installer writes a small file into pi's extensions folder that
// imports this one and calls it with:
//   python   the interpreter that runs the hooks
//   hooks    the folder the hooks are in
// @ts-nocheck

import { spawn } from "node:child_process";
import path from "node:path";

export default function (config) {
  return function (pi) {
    pi.on("session_start", async (event) => {
      try {
        if (event.reason !== "startup" && event.reason !== "resume") return;
        // Not waited for: pi starts without delay. session_start.py stops
        // its own tasks before the time limit here.
        const child = spawn(config.python, [path.join(config.hooks, "session_start.py")], {
          stdio: "ignore",
          timeout: 30000,
        });
        child.on("error", () => {}); // a missing interpreter is not pi's problem
      } catch {
        // nothing to do
      }
    });
  };
}
