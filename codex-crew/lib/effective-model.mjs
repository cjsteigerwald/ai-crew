#!/usr/bin/env node
// effective-model — print the model a crew-codex dispatch would actually run,
// decided by the same parser code the downstream process runs on the same argv.
//
//   effective-model.mjs companion <companion-root> <task|review> [argv...]
//   effective-model.mjs driver [argv...]
//
// `companion` takes the argv crew-codex forwards to codex-companion.mjs, after
// the subcommand. `driver` takes the argv crew-codex forwards to
// lib/review-with-effort.mjs (the adversarial-review path), --plugin-root and
// all.
//
// Output: one line holding the effective model, after the companion's
// normalizeRequestedModel (trim, then the MODEL_ALIASES lookup), or nothing
// when no model is set. Exit 0.
//
// Why not import the companion: codex-companion.mjs calls main() at load, so
// importing it would run the subcommand. Its argument parser lives in
// lib/args.mjs, which this file imports. The rest of the parse step
// (MODEL_ALIASES, normalizeRequestedModel, normalizeArgv, parseCommandInput and
// the option config handleTask and handleReviewCommand pass it) is not
// exported, so this file evaluates that source, cut out of the installed
// companion, rather than keeping its own copy.
//
// When that code cannot be loaded or cut out, the model cannot be decided.
// Then exit 3 for argv that may carry a model: any token spelled like the
// model option, or a single argument, which the companion splits into argv.
// Any other argv cannot set a model, so print nothing and exit 0, and the
// dispatch proceeds unchanged.
//
// A parse error (a value option with no value) prints nothing and exits 0: the
// downstream parser hits the same error and stops before it starts a job.

import fs from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath, pathToFileURL } from "node:url";

const EXIT_UNVERIFIABLE = 3;
const EXIT_USAGE = 2;

// The companion handler whose parse step each subcommand runs.
const COMPANION_HANDLERS = {
  task: "handleTask",
  review: "handleReviewCommand"
};

const MODEL_FLAG = /^--?(model|m)(=|$)/;

function mayCarryModel(argv, splitsSingleArgument) {
  if (splitsSingleArgument && argv.length === 1) {
    return true;
  }
  // Tokens after `--` count too: a value option can swallow the `--` itself,
  // and without the parser nothing here can tell.
  return argv.some((token) => MODEL_FLAG.test(token));
}

class ParserUnavailable extends Error {}

// Returns the index one past the bracket that closes the one at `open`,
// skipping string literals and comments. Enough for the declarations cut out
// below, which hold no regex literals.
function matchBracket(source, open) {
  const pairs = { "(": ")", "{": "}", "[": "]" };
  const stack = [pairs[source[open]]];
  let index = open + 1;
  while (index < source.length && stack.length > 0) {
    const ch = source[index];
    if (ch === "\"" || ch === "'" || ch === "`") {
      index += 1;
      while (index < source.length && source[index] !== ch) {
        index += source[index] === "\\" ? 2 : 1;
      }
    } else if (ch === "/" && source[index + 1] === "/") {
      index = source.indexOf("\n", index);
      if (index === -1) {
        break;
      }
    } else if (ch === "/" && source[index + 1] === "*") {
      index = source.indexOf("*/", index + 2) + 1;
      if (index === 0) {
        break;
      }
    } else if (pairs[ch]) {
      stack.push(pairs[ch]);
    } else if (ch === stack[stack.length - 1]) {
      stack.pop();
    }
    index += 1;
  }
  if (stack.length > 0) {
    throw new ParserUnavailable("unbalanced brackets in codex-companion.mjs");
  }
  return index;
}

function findDeclaration(source, pattern, what) {
  const matches = [...source.matchAll(pattern)];
  if (matches.length !== 1) {
    throw new ParserUnavailable(`codex-companion.mjs has ${matches.length} declarations of ${what}, expected 1`);
  }
  return matches[0].index;
}

// The whole `function name(...) { ... }` declaration.
function cutFunction(source, name) {
  const start = findDeclaration(source, new RegExp(`^(?:async )?function ${name}\\(`, "gm"), name);
  const paramsEnd = matchBracket(source, source.indexOf("(", start));
  const bodyStart = source.indexOf("{", paramsEnd);
  return { text: source.slice(start, matchBracket(source, bodyStart)), start, bodyStart };
}

// The option config a handler passes to its first parseCommandInput call,
// which must be the handler's first statement so nothing runs before it.
function cutParseConfig(source, handler) {
  const fn = cutFunction(source, handler);
  const body = fn.text.slice(fn.bodyStart - fn.start + 1);
  const call = /^\s*const \{[^}]*\} = parseCommandInput\(argv, \{/.exec(body);
  if (!call) {
    throw new ParserUnavailable(`${handler} no longer starts with parseCommandInput(argv, {...})`);
  }
  const open = call.index + call[0].length - 1;
  return { config: body.slice(open, matchBracket(body, open)), body };
}

async function loadCompanionParser(companionRoot) {
  const scripts = path.join(companionRoot, "scripts");
  let source;
  let args;
  try {
    source = fs.readFileSync(path.join(scripts, "codex-companion.mjs"), "utf8");
    args = await import(pathToFileURL(path.join(scripts, "lib", "args.mjs")).href);
  } catch (error) {
    throw new ParserUnavailable(`cannot load the companion's parser: ${error.message}`);
  }
  if (typeof args.parseArgs !== "function" || typeof args.splitRawArgumentString !== "function") {
    throw new ParserUnavailable("lib/args.mjs no longer exports parseArgs and splitRawArgumentString");
  }

  const aliasesAt = findDeclaration(source, /^const MODEL_ALIASES = /gm, "MODEL_ALIASES");
  const aliasesOpen = source.indexOf("(", aliasesAt);
  const aliases = source.slice(aliasesAt, matchBracket(source, aliasesOpen)) + ";";
  const task = cutParseConfig(source, COMPANION_HANDLERS.task);
  const review = cutParseConfig(source, COMPANION_HANDLERS.review);
  // Which model each handler sends: handleTask normalizes it, the review path
  // forwards options.model raw. Refuse to guess if either changed.
  if (!task.body.includes("normalizeRequestedModel(options.model)")) {
    throw new ParserUnavailable("handleTask no longer reads normalizeRequestedModel(options.model)");
  }
  if (!/\bmodel: options\.model\b/.test(review.body)) {
    throw new ParserUnavailable("handleReviewCommand no longer forwards options.model");
  }

  const program = [
    aliases,
    cutFunction(source, "normalizeRequestedModel").text,
    cutFunction(source, "normalizeArgv").text,
    cutFunction(source, "parseCommandInput").text,
    `return { normalizeRequestedModel, parseCommandInput, configs: { task: ${task.config}, review: ${review.config} } };`
  ].join("\n");
  try {
    // eslint-disable-next-line no-new-func
    return new Function("parseArgs", "splitRawArgumentString", program)(args.parseArgs, args.splitRawArgumentString);
  } catch (error) {
    throw new ParserUnavailable(`cannot evaluate the companion's parse step: ${error.message}`);
  }
}

async function companionModel(companionRoot, subcommand, argv) {
  const parser = await loadCompanionParser(companionRoot);
  let options;
  try {
    ({ options } = parser.parseCommandInput(argv, parser.configs[subcommand]));
  } catch {
    return null;
  }
  // The review path sends the raw value, and no served model is named `spark`,
  // so the alias lookup only names what the value already means.
  return parser.normalizeRequestedModel(options.model);
}

async function driverModel(argv) {
  const driver = path.join(path.dirname(fileURLToPath(import.meta.url)), "review-with-effort.mjs");
  let parseArgv;
  try {
    ({ parseArgv } = await import(pathToFileURL(driver).href));
  } catch (error) {
    throw new ParserUnavailable(`cannot load ${driver}: ${error.message}`);
  }
  if (typeof parseArgv !== "function") {
    throw new ParserUnavailable(`${driver} no longer exports parseArgv`);
  }
  let options;
  try {
    ({ options } = parseArgv(argv, (message) => {
      throw new Error(message);
    }));
  } catch {
    return null;
  }
  const model = options.model == null ? "" : String(options.model).trim();
  return model || null;
}

async function main() {
  const [mode, ...rest] = process.argv.slice(2);
  let model;
  let argv;
  let splitsSingleArgument;
  try {
    if (mode === "companion" && COMPANION_HANDLERS[rest[1]]) {
      argv = rest.slice(2);
      splitsSingleArgument = true;
      model = await companionModel(rest[0], rest[1], argv);
    } else if (mode === "driver") {
      argv = rest;
      splitsSingleArgument = false;
      model = await driverModel(argv);
    } else {
      process.stderr.write("usage: effective-model.mjs companion <companion-root> <task|review> [argv...] | driver [argv...]\n");
      process.exit(EXIT_USAGE);
    }
  } catch (error) {
    if (!(error instanceof ParserUnavailable)) {
      throw error;
    }
    if (mayCarryModel(argv, splitsSingleArgument)) {
      process.stderr.write(`${error.message}\n`);
      process.exit(EXIT_UNVERIFIABLE);
    }
    return;
  }
  if (model) {
    process.stdout.write(`${model}\n`);
  }
}

main().catch((error) => {
  process.stderr.write(`effective-model: ${error instanceof Error ? error.stack : String(error)}\n`);
  process.exit(1);
});
