// omp shows how full the context window is, as text: "32% 321k/1M". It
// stands in omp's status line and in the bar of Tern's message box, where
// Tern itself only draws a line without numbers. omp counts the tokens; this
// file only writes them down.
//
// The installer writes a small file into omp's extensions folder that
// imports this one and calls it. It needs no configuration.
// @ts-nocheck

// 950 -> "950", 84200 -> "84k", 1000000 -> "1M", 1250000 -> "1.3M"
function short(tokens) {
  if (tokens < 1000) return String(tokens);
  const thousands = Math.round(tokens / 1000);
  return thousands < 1000 ? thousands + "k" : Number((tokens / 1e6).toFixed(1)) + "M";
}

// The text for omp's context usage; undefined, which clears it, when omp
// does not know the usage or the size of the window.
function text(usage) {
  if (!usage?.contextWindow || typeof usage.tokens !== "number") return;
  const percent = Math.round((usage.tokens / usage.contextWindow) * 100);
  return `${percent}% ${short(usage.tokens)}/${short(usage.contextWindow)}`;
}

// Whenever the context can have grown, shrunk or been replaced.
const EVENTS = [
  "session_start", "session_switch", "session_clear", "session_branch", "session_tree", "session_compact",
  "turn_end", "agent_end",
];

export default function () {
  return function (omp) {
    for (const event of EVENTS) {
      omp.on(event, (_event, ctx) => {
        if (ctx.agent?.kind === "sub") return; // the line is the main session's
        ctx.ui.setStatus("context", text(ctx.getContextUsage()));
      });
    }
  };
}
