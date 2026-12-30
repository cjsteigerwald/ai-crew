
// ---- parse step of codex@openai-codex v1.0.6 scripts/codex-companion.mjs ----
// Appended to the stub companions in tests/run.sh so lib/effective-model.mjs
// can cut it out the way it cuts it out of the real companion. Upstream text,
// unchanged, except that each handler stops after the lines the cut reads.
// Nothing here runs: the stub's own top-level code is what executes.
const MODEL_ALIASES = new Map([["spark", "gpt-5.3-codex-spark"]]);

function normalizeRequestedModel(model) {
  if (model == null) {
    return null;
  }
  const normalized = String(model).trim();
  if (!normalized) {
    return null;
  }
  return MODEL_ALIASES.get(normalized.toLowerCase()) ?? normalized;
}

function normalizeArgv(argv) {
  if (argv.length === 1) {
    const [raw] = argv;
    if (!raw || !raw.trim()) {
      return [];
    }
    return splitRawArgumentString(raw);
  }
  return argv;
}

function parseCommandInput(argv, config = {}) {
  return parseArgs(normalizeArgv(argv), {
    ...config,
    aliasMap: {
      C: "cwd",
      ...(config.aliasMap ?? {})
    }
  });
}

async function handleReviewCommand(argv, config) {
  const { options, positionals } = parseCommandInput(argv, {
    valueOptions: ["base", "scope", "model", "cwd"],
    booleanOptions: ["json", "background", "wait"],
    aliasMap: {
      m: "model"
    }
  });
  return {
    base: options.base,
    scope: options.scope,
    model: options.model,
    focusText: positionals.join(" ").trim()
  };
}

async function handleTask(argv) {
  const { options, positionals } = parseCommandInput(argv, {
    valueOptions: ["model", "effort", "cwd", "prompt-file"],
    booleanOptions: ["json", "write", "resume-last", "resume", "fresh", "background"],
    aliasMap: {
      m: "model"
    }
  });
  const model = normalizeRequestedModel(options.model);
  return { model, positionals };
}
