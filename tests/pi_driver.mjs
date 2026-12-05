// Stands in for pi in the tests: loads one extension the way pi does,
// fires one event at it and prints what its handlers returned as JSON.
//
//   node pi_driver.mjs <extension file> <config JSON or -> <event name> <event JSON> <cwd>
//
// With a config the file is an adapter from adapters/pi (its default export
// takes the config and returns the extension); with "-" it is a file as
// installed in pi's extensions folder.
import { pathToFileURL } from "node:url";

const [file, config, eventName, eventJson, cwd] = process.argv.slice(2);
const module = await import(pathToFileURL(file).href);
const extension = config === "-" ? module.default : module.default(JSON.parse(config));

const handlers = [];
await extension({ on: (name, handler) => handlers.push([name, handler]) });

const results = [];
for (const [name, handler] of handlers) {
  if (name !== eventName) continue;
  results.push((await handler(JSON.parse(eventJson), { cwd })) ?? null);
}
console.log(JSON.stringify({ events: handlers.map(([name]) => name), results }));
