// Stands in for omp in the tests: loads one extension the way omp does,
// fires events at it in order and prints, as JSON, what the handlers of
// each event returned, the statuses they set and the questions they asked.
// The context usage during an event is that event's `usage`. Its `answer` is
// the choice the owner makes; without one there is nobody to ask.
//
//   node omp_driver.mjs <extension file> <config JSON or -> <[[event name, event], ...] JSON> <cwd> [agent kind]
//
// With a config the file is an adapter from adapters/omp (its default
// export takes the config and returns the extension); with "-" it is a file
// as installed in omp's extensions folder.
import { pathToFileURL } from "node:url";

const [file, config, events, cwd, kind = "main"] = process.argv.slice(2);
const module = await import(pathToFileURL(file).href);
const extension = config === "-" ? module.default : module.default(JSON.parse(config));

const handlers = [];
await extension({ on: (name, handler) => handlers.push([name, handler]) });

const statuses = [];
const questions = [];
const ctx = {
  cwd,
  agent: { kind },
  sessionManager: { getSessionId: () => "s-1" },
  ui: {
    setStatus: (key, text) => statuses.push([key, text ?? null]),
    select: async (title, options) => {
      questions.push([title, options]);
      return options.find((option) => option.startsWith(ctx.answer));
    },
  },
};
const results = [];
for (const [eventName, event] of JSON.parse(events)) {
  const returned = [];
  ctx.getContextUsage = () => event.usage;
  ctx.answer = event.answer;
  ctx.hasUI = event.answer !== undefined;
  for (const [name, handler] of handlers) {
    if (name === eventName) returned.push((await handler(event, ctx)) ?? null);
  }
  results.push(returned);
}
console.log(JSON.stringify({ results, statuses, questions }));
