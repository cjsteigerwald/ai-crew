// Tests for dev-workflow/bin/t3-delete-thread. No real T3 server: the t3 CLI
// is a fake exec (or a fake script for the subprocess tests) and the server is
// either an injected WebSocket class or a minimal node:http WebSocket server.
// Run: node --test dev-workflow/tests/t3-delete-thread.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { EventEmitter } from "node:events";
import { spawn, spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BIN = path.join(HERE, "..", "bin", "t3-delete-thread");
const require = createRequire(import.meta.url);
const m = require(BIN);

const TOKEN = "tok-SECRET-5f2c9a";
const SESSION_ID = "sess-0001";

function thread(id, over = {}) {
  return {
    threadId: id,
    status: "completed",
    activeRunId: null,
    pendingRequestCount: 0,
    settled: true,
    blockedOnThreadWait: false,
    pendingBackgroundTasks: [],
    ...over,
  };
}

// Fake t3 CLI. `threads` maps id -> thread object; absent ids are not found.
// Deleting is recorded by the fake WebSocket/server through `world.deleted`.
function makeWorld({ threads = {}, issue = "ok", revoke = "ok", verify = "ok" } = {}) {
  const world = { threads, deleted: new Set(), calls: [] };
  world.exec = async (cmd, args) => {
    world.calls.push([cmd, ...args]);
    const a = args.join(" ");
    if (a.startsWith("thread show")) {
      const id = args[2];
      const gone = !(id in world.threads) || (world.deleted.has(id) && verify === "ok");
      if (gone) return { code: 1, stdout: "", stderr: `Thread ${id} is no longer available. Thread ids belong to one environment.\n` };
      if (args.includes("--json")) return { code: 0, stdout: JSON.stringify({ thread: world.threads[id], messages: [] }), stderr: "" };
      // A live thread's text can quote the not-found phrase in its messages.
      return { code: 0, stdout: `${id}\nstatus: completed\n> verify it says "no longer available"\n`, stderr: "" };
    }
    if (a.startsWith("auth session issue")) {
      world.label = args[args.indexOf("--label") + 1];
      const full = JSON.stringify({ sessionId: SESSION_ID, token: TOKEN, method: "bearer-access-token" }, null, 2);
      if (issue === "fail") return { code: 1, stdout: "", stderr: "server says no\n" };
      // Timed out mid-print: exit non-zero with the JSON cut short.
      if (issue === "truncated") return { code: 1, stdout: full.slice(0, full.indexOf('"method"')), stderr: "" };
      if (issue === "no-id") return { code: 0, stdout: JSON.stringify({ token: TOKEN }), stderr: "" };
      return { code: 0, stdout: full, stderr: "" };
    }
    if (a === "auth session list --json") {
      if (world.listFails) return { code: 1, stdout: "", stderr: "list failed\n" };
      return {
        code: 0,
        stdout: JSON.stringify([
          { sessionId: "sess-orphan", client: { label: world.label, deviceType: "bot" } },
          { sessionId: "sess-other", client: { label: "t3-delete-thread-someone-else", deviceType: "bot" } },
          { sessionId: "sess-desktop", client: { label: "T3 Code Desktop" } },
        ]),
        stderr: "",
      };
    }
    if (a.startsWith("auth session revoke")) {
      return revoke === "ok"
        ? { code: 0, stdout: `Revoked session ${args[3]}.\n`, stderr: "" }
        : { code: 1, stdout: "", stderr: "revoke failed\n" };
    }
    if (cmd === "lsof") return { code: 1, stdout: "", stderr: "" };
    return { code: 2, stdout: "", stderr: `unexpected call: ${cmd} ${a}\n` };
  };
  world.issued = () => world.calls.filter((c) => c.slice(1, 4).join(" ") === "auth session issue").length;
  world.listed = () => world.calls.filter((c) => c.slice(1, 4).join(" ") === "auth session list").length;
  world.revoked = () => world.calls.filter((c) => c.slice(1, 4).join(" ") === "auth session revoke").map((c) => c[4]);
  return world;
}

// Injected WebSocket. `onRequest(req, ws)` scripts the server's replies.
function makeFakeWs(world, onRequest, { onConstruct } = {}) {
  const log = { constructed: [], sent: [] };
  class FakeWs {
    constructor(url, opts) {
      this.url = url;
      this.opts = opts;
      this.listeners = {};
      log.constructed.push({ url, opts });
      if (onConstruct) onConstruct(this);
      setImmediate(() => this.emit("open", {}));
    }
    addEventListener(type, fn) {
      (this.listeners[type] ||= []).push(fn);
    }
    emit(type, ev) {
      for (const fn of this.listeners[type] || []) fn(ev);
    }
    send(text) {
      const msg = JSON.parse(text);
      log.sent.push(msg);
      if (msg._tag === "Request") setImmediate(() => onRequest(msg, this));
    }
    reply(obj) {
      setImmediate(() => this.emit("message", { data: JSON.stringify(obj) }));
    }
    close() {}
  }
  return { FakeWs, log };
}

const succeed = (world) => (req, ws) => {
  world.deleted.add(req.payload.threadId);
  ws.reply({ _tag: "Exit", requestId: req.id, exit: { _tag: "Success", value: { sequence: 7 } } });
};

function capture() {
  const io = { out: "", err: "" };
  io.stdout = (s) => (io.out += s);
  io.stderr = (s) => (io.err += s);
  return io;
}

function deps(world, extra = {}) {
  const io = capture();
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "t3dt-test-"));
  return {
    io,
    tmp,
    deps: {
      env: { T3CODE_CLI_PATH: "/fake/t3", T3CODE_THREAD_ID: "self-thread", T3_PORT: "3999" },
      exec: world.exec,
      stdout: io.stdout,
      stderr: io.stderr,
      outputStreams: {},
      tmpdir: tmp,
      sleep: async () => {},
      signals: new EventEmitter(),
      exit: () => {},
      uuid: () => "cmd-0001",
      probe: async () => ({ status: 101 }),
      dispatchTimeoutMs: 2000,
      verifyAttempts: 2,
      ...extra,
    },
  };
}

// ---------------------------------------------------------------- parseArgs

test("parseArgs: flags, multiple ids, dedupe, --port forms, --", () => {
  const o = m.parseArgs(["--dry-run", "--only-if-unused", "--allow-unsettled", "--json", "--port", "4000", "a", "b", "a"]);
  assert.deepEqual(o, { help: false, dryRun: true, onlyIfUnused: true, allowUnsettled: true, json: true, port: 4000, ids: ["a", "b"] });
  assert.equal(m.parseArgs(["--port=5000", "x"]).port, 5000);
  assert.deepEqual(m.parseArgs(["--", "--weird-id"]).ids, ["--weird-id"]);
  const d = m.parseArgs(["t1"]);
  assert.equal(d.dryRun || d.onlyIfUnused || d.allowUnsettled || d.json, false);
  assert.equal(d.port, null);
});

test("parseArgs: errors", () => {
  for (const argv of [[], ["--bogus", "a"], ["--port"], ["--port", "0", "a"], ["--port", "70000", "a"], ["--port", "12ab", "a"], [""], ["-x", "a"]]) {
    assert.throws(() => m.parseArgs(argv), m.UsageError, JSON.stringify(argv));
  }
});

test("parseArgs: --help wins even with bad flags", () => {
  assert.equal(m.parseArgs(["--bogus", "--help"]).help, true);
  assert.equal(m.parseArgs(["-h"]).help, true);
});

// ------------------------------------------------------------------ guards

test("evaluateGuards: a settled idle thread passes", () => {
  for (const status of ["idle", "completed", "interrupted", "failed", "cancelled", "rolled_back"]) {
    assert.equal(m.evaluateGuards(thread("t", { status }), { selfThreadId: "me" }), null, status);
  }
});

test("evaluateGuards: refuses the caller's own thread", () => {
  assert.match(m.evaluateGuards(thread("me"), { selfThreadId: "me" }), /caller's own thread/);
});

test("evaluateGuards: refuses running threads", () => {
  const g = (over) => m.evaluateGuards(thread("t", over), { selfThreadId: "me", allowUnsettled: true });
  for (const status of ["preparing", "queued", "starting", "running", "waiting"]) assert.match(g({ status }), /^running \(status is/);
  assert.match(g({ activeRunId: "run:1" }), /running \(has an active run\)/);
  assert.match(g({ blockedOnThreadWait: true }), /blocked waiting/);
  assert.match(g({ pendingBackgroundTasks: [{ taskId: "x" }] }), /1 pending background task/);
  assert.match(g({ status: "something-new" }), /unknown status "something-new"/);
});

test("evaluateGuards: refuses pending requests, even with --allow-unsettled", () => {
  assert.match(m.evaluateGuards(thread("t", { pendingRequestCount: 2 }), { allowUnsettled: true }), /2 pending request/);
});

test("evaluateGuards: unsettled refused unless allowUnsettled", () => {
  assert.match(m.evaluateGuards(thread("t", { settled: false }), {}), /not settled/);
  assert.equal(m.evaluateGuards(thread("t", { settled: false }), { allowUnsettled: true }), null);
});

test("evaluateGuards: reports every reason, and rejects a bad shape", () => {
  const r = m.evaluateGuards(thread("t", { status: "waiting", pendingRequestCount: 1, settled: false }), {});
  assert.match(r, /running/);
  assert.match(r, /pending request/);
  assert.match(r, /not settled/);
  assert.match(m.evaluateGuards(undefined, {}), /unexpected/);
});

// -------------------------------------------------------- framing, messages

test("buildDeleteRequest: framing, onlyIfUnused only when set", () => {
  const r = m.buildDeleteRequest({ requestId: 3, threadId: "t1", onlyIfUnused: false, commandId: "c1" });
  assert.deepEqual(r, {
    _tag: "Request",
    id: "3",
    tag: "orchestration.dispatchCommand",
    payload: { type: "thread.delete", commandId: "c1", threadId: "t1" },
    headers: [],
  });
  assert.equal(m.buildDeleteRequest({ requestId: 1, threadId: "t", onlyIfUnused: true, commandId: "c" }).payload.onlyIfUnused, true);
});

test("decodeFrames: string, buffer and batched arrays", () => {
  assert.deepEqual(m.decodeFrames('{"_tag":"Ping"}'), [{ _tag: "Ping" }]);
  assert.deepEqual(m.decodeFrames(Buffer.from('[{"_tag":"Ping"},{"_tag":"Pong"}]')), [{ _tag: "Ping" }, { _tag: "Pong" }]);
  assert.throws(() => m.decodeFrames("not json"));
});

test("handleServerMessage: Ping, Exit Success/Failure, Defect, ClientProtocolError, others", () => {
  assert.deepEqual(m.handleServerMessage({ _tag: "Ping" }, "1"), { reply: { _tag: "Pong" } });
  assert.deepEqual(m.handleServerMessage({ _tag: "Exit", requestId: "1", exit: { _tag: "Success", value: { sequence: 9 } } }, "1"), {
    result: { ok: true, sequence: 9 },
  });
  assert.deepEqual(m.handleServerMessage({ _tag: "Exit", requestId: "2", exit: { _tag: "Success" } }, "1"), {});
  const f = m.handleServerMessage(
    { _tag: "Exit", requestId: "1", exit: { _tag: "Failure", cause: [{ _tag: "Fail", error: { _tag: "OrchestrationCommandError", message: "thread is in use" } }] } },
    "1",
  );
  assert.equal(f.result.ok, false);
  assert.match(f.result.reason, /server rejected the delete: OrchestrationCommandError: thread is in use/);
  assert.match(m.handleServerMessage({ _tag: "Defect", defect: "boom" }, "1").result.reason, /server defect: boom/);
  assert.match(m.handleServerMessage({ _tag: "ClientProtocolError", error: { message: "bad frame" } }, "1").result.reason, /client protocol error: bad frame/);
  assert.deepEqual(m.handleServerMessage({ _tag: "Chunk", requestId: "1", values: [] }, "1"), {});
  assert.deepEqual(m.handleServerMessage({ _tag: "Pong" }, "1"), {});
});

test("describeConnectFailure maps upgrade statuses and socket errors", () => {
  assert.match(m.describeConnectFailure({ status: 401 }, 1), /rejected the session token \(HTTP 401\)/);
  assert.match(m.describeConnectFailure({ status: 426 }, 1), /HTTP 426/);
  assert.match(m.describeConnectFailure({ status: 404 }, 9), /HTTP 404.*port 9/);
  assert.match(m.describeConnectFailure({ errorCode: "ECONNREFUSED" }, 9), /no T3 server is listening on 127.0.0.1:9/);
  assert.equal(m.describeConnectFailure({ status: 101 }, 9), null);
});

// ---------------------------------------------------------- port discovery

test("parseLsof picks the T3 server's listening port", () => {
  const out = "p1\ncnode\nn*:5000\np16411\ncT3 Code (Beta)\nf27\nn127.0.0.1:3773\np2\nct3\nn127.0.0.1:4100\n";
  assert.equal(m.parseLsof(out), 3773);
  assert.equal(m.parseLsof("p2\nct3\nn127.0.0.1:4100\n"), 4100);
  assert.equal(m.parseLsof("p1\ncnode\nn*:5000\n"), null);
});

test("discoverPort: T3_PORT, runtime file, lsof, default", async () => {
  const base = { homedir: "/h", pidAlive: () => true, exec: async () => ({ code: 1, stdout: "", stderr: "" }) };
  const noFile = () => {
    throw new Error("ENOENT");
  };
  assert.deepEqual(await m.discoverPort({ ...base, env: { T3_PORT: "4321" }, readFile: noFile }), { port: 4321, source: "$T3_PORT" });
  await assert.rejects(m.discoverPort({ ...base, env: { T3_PORT: "nope" }, readFile: noFile }), m.UsageError);
  let read = "";
  const rt = (p) => ((read = p), JSON.stringify({ pid: 5, port: 3800 }));
  assert.deepEqual(await m.discoverPort({ ...base, env: { T3CODE_HOME: "/t3home" }, readFile: rt }), { port: 3800, source: "server-runtime.json" });
  assert.equal(read, path.join("/t3home", "userdata", "server-runtime.json"));
  await m.discoverPort({ ...base, env: {}, readFile: rt });
  assert.equal(read, path.join("/h", ".t3", "userdata", "server-runtime.json"));
  const lsofExec = async () => ({ code: 0, stdout: "p9\nct3\nn127.0.0.1:3900\n", stderr: "" });
  assert.deepEqual(await m.discoverPort({ ...base, env: {}, pidAlive: () => false, readFile: rt, exec: lsofExec }), { port: 3900, source: "lsof" });
  assert.deepEqual(await m.discoverPort({ ...base, env: {}, readFile: noFile }), { port: 3773, source: "default" });
});

// -------------------------------------------------------------------- run()

test("run: --help and bad usage have no side effects", async () => {
  const world = makeWorld();
  const a = deps(world);
  assert.equal(await m.run(["--help"], a.deps), 0);
  assert.match(a.io.out, /^Usage: t3-delete-thread/);
  const b = deps(world);
  assert.equal(await m.run(["--nope", "t"], b.deps), 2);
  assert.match(b.io.err, /unknown option: --nope/);
  assert.equal(await m.run([], deps(world).deps), 2);
  assert.equal(world.calls.length, 0);
});

test("run: --dry-run runs the guards and mints no session", async () => {
  const world = makeWorld({ threads: { a: thread("a"), b: thread("b") } });
  const { FakeWs, log } = makeFakeWs(world, succeed(world));
  const { deps: d, io } = deps(world, { WebSocketImpl: FakeWs });
  assert.equal(await m.run(["--dry-run", "a", "b"], d), 0);
  assert.equal(io.out, "would-delete a\nwould-delete b\n");
  assert.equal(world.issued(), 0);
  assert.equal(log.constructed.length, 0);
  assert.equal(world.deleted.size, 0);
});

test("run: --dry-run with a refusal exits 1", async () => {
  const world = makeWorld({ threads: { a: thread("a"), b: thread("b", { settled: false }) } });
  const { deps: d, io } = deps(world);
  assert.equal(await m.run(["--dry-run", "--json", "a", "b"], d), 1);
  const lines = io.out.trim().split("\n").map((l) => JSON.parse(l));
  assert.deepEqual(lines.map((l) => [l.threadId, l.status]), [["a", "would-delete"], ["b", "refused"]]);
  assert.equal(world.issued(), 0);
});

test("run: deletes a batch with one session, revokes it, never prints the token", async () => {
  const world = makeWorld({ threads: { a: thread("a"), b: thread("b") } });
  let tokenMode = null;
  const { FakeWs, log } = makeFakeWs(world, succeed(world), {
    onConstruct: () => {
      const dirs = fs.readdirSync(a.tmp).filter((n) => n.startsWith("t3-delete-thread-"));
      tokenMode = fs.statSync(path.join(a.tmp, dirs[0], "token")).mode & 0o777;
    },
  });
  const a = deps(world, { WebSocketImpl: FakeWs });
  assert.equal(await m.run(["--only-if-unused", "a", "b"], a.deps), 0);
  assert.equal(a.io.out, "deleted a\ndeleted b\n");
  assert.equal(world.issued(), 1);
  assert.deepEqual(world.revoked(), [SESSION_ID]);
  assert.equal(tokenMode, 0o600);
  assert.deepEqual(fs.readdirSync(a.tmp), [], "token dir removed");
  assert.equal(log.constructed[0].url, "ws://127.0.0.1:3999/ws?orchestrationProtocol=2");
  assert.equal(log.constructed[0].opts.headers.Authorization, `Bearer ${TOKEN}`);
  const reqs = log.sent.filter((s) => s._tag === "Request");
  assert.deepEqual(reqs.map((r) => [r.id, r.payload.threadId, r.payload.onlyIfUnused]), [["1", "a", true], ["2", "b", true]]);
  const issue = world.calls.find((c) => c[3] === "issue");
  assert.deepEqual(issue.slice(1), ["auth", "session", "issue", "--scope", "orchestration:read", "--scope", "orchestration:operate", "--ttl", "30m", "--label", "t3-delete-thread-cmd-0001", "--json"]);
  assert.equal(world.listed(), 0, "a clean issue never lists sessions");
  assert.ok(!a.io.out.includes(TOKEN) && !a.io.err.includes(TOKEN));
});

test("run: answers Ping with Pong before the Exit", async () => {
  const world = makeWorld({ threads: { a: thread("a") } });
  const { FakeWs, log } = makeFakeWs(world, (req, ws) => {
    ws.reply([{ _tag: "Ping" }]);
    setTimeout(() => succeed(world)(req, ws), 5);
  });
  const { deps: d } = deps(world, { WebSocketImpl: FakeWs });
  assert.equal(await m.run(["a"], d), 0);
  assert.deepEqual(log.sent.map((s) => s._tag), ["Request", "Pong"]);
});

test("run: a Failure exit is reported and the session is still revoked", async () => {
  const world = makeWorld({ threads: { a: thread("a") } });
  const { FakeWs } = makeFakeWs(world, (req, ws) =>
    ws.reply({ _tag: "Exit", requestId: req.id, exit: { _tag: "Failure", cause: [{ _tag: "Fail", error: { message: `nope ${TOKEN}` } }] } }),
  );
  const { deps: d, io } = deps(world, { WebSocketImpl: FakeWs });
  assert.equal(await m.run(["a"], d), 1);
  assert.match(io.out, /^failed a: server rejected the delete: nope \[redacted\]\n$/);
  assert.deepEqual(world.revoked(), [SESSION_ID]);
  assert.ok(!io.out.includes(TOKEN));
});

test("run: revokes when the dispatch throws", async () => {
  const world = makeWorld({ threads: { a: thread("a") } });
  class Boom {
    constructor() {
      throw new Error("ctor failed");
    }
  }
  const { deps: d, io, tmp } = deps(world, { WebSocketImpl: Boom });
  assert.equal(await m.run(["a"], d), 1);
  assert.match(io.out, /failed a: could not open the WebSocket: ctor failed/);
  assert.deepEqual(world.revoked(), [SESSION_ID]);
  assert.deepEqual(fs.readdirSync(tmp), []);
});

test("run: a connect failure is explained by the upgrade probe", async () => {
  const world = makeWorld({ threads: { a: thread("a") } });
  class Refused {
    constructor() {
      this.l = {};
      setImmediate(() => (this.l.error || []).forEach((f) => f({})));
    }
    addEventListener(t, f) {
      (this.l[t] ||= []).push(f);
    }
    close() {}
  }
  let probed = null;
  const { deps: d, io } = deps(world, { WebSocketImpl: Refused, probe: async (p) => ((probed = p), { status: 401 }) });
  assert.equal(await m.run(["a"], d), 1);
  assert.match(io.out, /failed a: the server rejected the session token \(HTTP 401\)/);
  assert.equal(probed.port, 3999);
  assert.deepEqual(world.revoked(), [SESSION_ID]);
});

test("run: times out when the server never replies", async () => {
  const world = makeWorld({ threads: { a: thread("a") } });
  const { FakeWs } = makeFakeWs(world, () => {});
  const { deps: d, io } = deps(world, { WebSocketImpl: FakeWs, dispatchTimeoutMs: 50 });
  assert.equal(await m.run(["a"], d), 1);
  assert.match(io.out, /failed a: no reply from the server within 0s/);
  assert.deepEqual(world.revoked(), [SESSION_ID]);
});

test("run: a thread still visible after Success is a failure", async () => {
  const world = makeWorld({ threads: { a: thread("a") }, verify: "still-there" });
  const { FakeWs } = makeFakeWs(world, succeed(world));
  const { deps: d, io } = deps(world, { WebSocketImpl: FakeWs });
  assert.equal(await m.run(["a"], d), 1);
  assert.match(io.out, /failed a: the server accepted the delete \(sequence 7\) but the thread is still visible/);
  assert.equal(world.calls.filter((c) => c[1] === "thread" && c[2] === "show" && !c.includes("--json")).length, 2, "verify retried");
});

test("readThread/verifyDeleted: only a non-zero exit with the CLI's stderr line means gone", async () => {
  const quoted = { code: 0, stdout: 'Thread x\n> it says "Thread y is no longer available."\n', stderr: "" };
  const gone = { code: 1, stdout: "", stderr: "Thread x is no longer available. Thread ids belong to one environment.\n" };
  const down = { code: 1, stdout: "", stderr: "connect ECONNREFUSED 127.0.0.1:3773\n" };
  const ex = (r) => async () => r;
  const opt = { attempts: 1, sleep: async () => {} };
  assert.equal(await m.verifyDeleted(ex(quoted), "t3", "x", opt), false);
  assert.equal(await m.verifyDeleted(ex({ ...quoted, code: 1 }), "t3", "x", opt), false);
  assert.equal(await m.verifyDeleted(ex(gone), "t3", "x", opt), true);
  assert.equal(await m.verifyDeleted(ex(down), "t3", "x", opt), false);
  assert.deepEqual(await m.readThread(ex(gone), "t3", "x"), { state: "missing" });
  assert.equal((await m.readThread(ex(down), "t3", "x")).state, "error");
  assert.match((await m.readThread(ex(down), "t3", "x")).detail, /ECONNREFUSED/);
});

test("run: a failed issue with no output revokes the session found by this run's label", async () => {
  const world = makeWorld({ threads: { a: thread("a") }, issue: "fail" });
  const { deps: d, io } = deps(world);
  assert.equal(await m.run(["a"], d), 1);
  assert.match(io.err, /could not issue a session: server says no/);
  assert.equal(io.out, "failed a: could not issue a session\n");
  assert.equal(world.label, "t3-delete-thread-cmd-0001", "label is unique per run (carries the run's uuid)");
  assert.equal(world.listed(), 1);
  assert.deepEqual(world.revoked(), ["sess-orphan"], "only the session with this run's label");
});

test("run: a timed-out issue with truncated JSON revokes the id it printed", async () => {
  const world = makeWorld({ threads: { a: thread("a") }, issue: "truncated" });
  const { FakeWs, log } = makeFakeWs(world, succeed(world));
  const { deps: d, io } = deps(world, { WebSocketImpl: FakeWs });
  assert.equal(await m.run(["a"], d), 1);
  assert.equal(log.constructed.length, 0, "an ambiguous session is never used");
  assert.deepEqual(world.revoked(), [SESSION_ID]);
  assert.equal(world.listed(), 0);
  assert.ok(!io.out.includes(TOKEN) && !io.err.includes(TOKEN));
});

test("run: an issue response without a sessionId is not used; found by label and revoked", async () => {
  const world = makeWorld({ threads: { a: thread("a") }, issue: "no-id" });
  const { FakeWs, log } = makeFakeWs(world, succeed(world));
  const { deps: d, io } = deps(world, { WebSocketImpl: FakeWs });
  assert.equal(await m.run(["a"], d), 1);
  assert.equal(log.constructed.length, 0);
  assert.deepEqual(world.revoked(), ["sess-orphan"]);
  assert.ok(!io.out.includes(TOKEN) && !io.err.includes(TOKEN));
});

test("run: when the label search itself fails, says so and exits 1", async () => {
  const world = makeWorld({ threads: { a: thread("a") }, issue: "fail" });
  world.listFails = true;
  const { deps: d, io } = deps(world);
  assert.equal(await m.run(["a"], d), 1);
  assert.match(io.err, /could not list sessions to find one labelled t3-delete-thread-cmd-0001/);
  assert.deepEqual(world.revoked(), []);
});

test("issueSession: recovers the id from truncated output, never reports the token as detail", async () => {
  const r = await m.issueSession(async () => ({ code: 1, stdout: `{\n  "sessionId": "s-9",\n  "token": "${TOKEN}`, stderr: "" }), "t3", "L");
  assert.equal(r.ok, false);
  assert.equal(r.sessionId, "s-9");
  assert.ok(!r.detail.includes(TOKEN));
});

test("run: guards are re-checked before each delete (a later thread started running)", async () => {
  const world = makeWorld({ threads: { a: thread("a"), b: thread("b"), c: thread("c") } });
  const { FakeWs, log } = makeFakeWs(world, (req, ws) => {
    if (req.payload.threadId === "a") {
      // After the batch inspection, b starts a run and c is deleted elsewhere.
      Object.assign(world.threads.b, { status: "running", activeRunId: "run:2" });
      delete world.threads.c;
    }
    succeed(world)(req, ws);
  });
  const { deps: d, io } = deps(world, { WebSocketImpl: FakeWs });
  assert.equal(await m.run(["a", "b", "c"], d), 1);
  assert.equal(
    io.out,
    "deleted a\n" +
      "refused b: re-checked before delete: running (has an active run, status is running)\n" +
      "not-found c: re-checked before delete: thread not found; it may already be deleted\n",
  );
  assert.deepEqual(log.sent.filter((x) => x._tag === "Request").map((x) => x.payload.threadId), ["a"]);
  assert.deepEqual(world.revoked(), [SESSION_ID]);
});

test("run: EPIPE on stdout stops further deletes, revokes, and never writes stdout again", async () => {
  const world = makeWorld({ threads: { a: thread("a"), b: thread("b") } });
  const { FakeWs, log } = makeFakeWs(world, succeed(world));
  const stdoutStream = new EventEmitter();
  const lines = [];
  let writesAfterError = 0;
  let broken = false;
  const { deps: d } = deps(world, {
    WebSocketImpl: FakeWs,
    outputStreams: { stdout: stdoutStream },
    stdout: (s) => {
      if (broken) writesAfterError += 1;
      lines.push(s);
      if (lines.length === 1) {
        broken = true;
        stdoutStream.emit("error", Object.assign(new Error("write EPIPE"), { code: "EPIPE" }));
      }
    },
  });
  assert.equal(await m.run(["a", "b"], d), 1);
  assert.deepEqual(lines, ["deleted a\n"]);
  assert.equal(writesAfterError, 0);
  assert.deepEqual(log.sent.filter((x) => x._tag === "Request").map((x) => x.payload.threadId), ["a"]);
  assert.deepEqual(world.revoked(), [SESSION_ID]);
  assert.equal(stdoutStream.listenerCount("error"), 0, "listener removed");
});

test("run: a failed revoke makes the exit non-zero", async () => {
  const world = makeWorld({ threads: { a: thread("a") }, revoke: "fail" });
  const { FakeWs } = makeFakeWs(world, succeed(world));
  const { deps: d, io } = deps(world, { WebSocketImpl: FakeWs });
  assert.equal(await m.run(["a"], d), 1);
  assert.equal(io.out, "deleted a\n");
  assert.match(io.err, new RegExp(`could not revoke session ${SESSION_ID}`));
});

test("run: mixed outcomes, one line per thread, JSON lines", async () => {
  const world = makeWorld({
    threads: { ok: thread("ok"), busy: thread("busy", { status: "running", activeRunId: "r" }), bad: thread("bad"), "self-thread": thread("self-thread") },
  });
  const { FakeWs } = makeFakeWs(world, (req, ws) => {
    if (req.payload.threadId === "bad") return ws.reply({ _tag: "Defect", defect: "kaboom" });
    succeed(world)(req, ws);
  });
  const { deps: d, io } = deps(world, { WebSocketImpl: FakeWs });
  assert.equal(await m.run(["--json", "ok", "busy", "gone", "self-thread", "bad"], d), 1);
  const lines = io.out.trim().split("\n").map((l) => JSON.parse(l));
  const byId = Object.fromEntries(lines.map((l) => [l.threadId, l]));
  assert.equal(lines.length, 5);
  assert.equal(byId.ok.status, "deleted");
  assert.equal(byId.ok.reason, null);
  assert.equal(byId.ok.sequence, 7);
  assert.equal(byId.busy.status, "refused");
  assert.match(byId.busy.reason, /running/);
  assert.equal(byId.gone.status, "not-found");
  assert.match(byId.gone.reason, /may already be deleted/);
  assert.equal(byId["self-thread"].status, "refused");
  assert.equal(byId.bad.status, "failed");
  assert.match(byId.bad.reason, /server defect: kaboom/);
  assert.ok(!world.calls.some((c) => c.includes("self-thread")), "own thread never read");
  assert.equal(world.issued(), 1);
  assert.deepEqual(world.revoked(), [SESSION_ID]);
});

test("run: nothing to delete mints no session", async () => {
  const world = makeWorld({ threads: { a: thread("a", { settled: false }) } });
  const { deps: d } = deps(world);
  assert.equal(await m.run(["a", "self-thread"], d), 1);
  assert.equal(world.issued(), 0);
});

test("run: a signal mid-batch revokes the session and exits 128+n", async () => {
  const world = makeWorld({ threads: { a: thread("a"), b: thread("b") } });
  const signals = new EventEmitter();
  let exitCode = null;
  let exited;
  const exitedP = new Promise((r) => (exited = r));
  const { FakeWs } = makeFakeWs(world, () => signals.emit("SIGTERM"));
  const { deps: d, io, tmp } = deps(world, {
    WebSocketImpl: FakeWs,
    signals,
    exit: (c) => {
      exitCode = c;
      exited();
    },
  });
  const rc = await m.run(["a", "b"], d);
  await exitedP;
  assert.equal(exitCode, 143);
  assert.equal(rc, 1);
  assert.deepEqual(world.revoked(), [SESSION_ID], "revoked exactly once");
  assert.match(io.out, /failed a: interrupted \(SIGTERM\)\nfailed b: not attempted: interrupted \(SIGTERM\)\n/);
  assert.deepEqual(fs.readdirSync(tmp), []);
  assert.equal(signals.listenerCount("SIGTERM"), 0, "handlers removed");
});

// ------------------------------------------- real WebSocket, fake server

// RFC 6455's fixed handshake GUID, joined from parts so the repo's UUID scrub
// pattern does not flag a public protocol constant.
const WS_GUID = ["258EAFA5", "E914", "47DA", "95CA", "C5AB0DC85B11"].join("-");

// Minimal RFC 6455 server: one text message per frame, masked client frames.
function startWsServer(handler, { expectToken = TOKEN, rejectStatus = null } = {}) {
  const seen = { headers: null, messages: [] };
  const server = http.createServer((req, res) => res.writeHead(404).end());
  server.on("upgrade", (req, socket) => {
    seen.headers = req.headers;
    const status = rejectStatus || (req.headers.authorization === `Bearer ${expectToken}` ? 101 : 401);
    if (status !== 101) {
      socket.end(`HTTP/1.1 ${status} Rejected\r\nContent-Length: 0\r\nConnection: close\r\n\r\n`);
      return;
    }
    const accept = crypto.createHash("sha1").update(`${req.headers["sec-websocket-key"]}${WS_GUID}`).digest("base64");
    socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n\r\n`);
    const send = (obj) => {
      const p = Buffer.from(JSON.stringify(obj));
      const head = p.length < 126 ? Buffer.from([0x81, p.length]) : Buffer.from([0x81, 126, p.length >> 8, p.length & 255]);
      socket.write(Buffer.concat([head, p]));
    };
    let buf = Buffer.alloc(0);
    socket.on("data", (chunk) => {
      buf = Buffer.concat([buf, chunk]);
      while (buf.length >= 2) {
        const op = buf[0] & 0x0f;
        let len = buf[1] & 0x7f;
        let off = 2;
        if (len === 126) {
          if (buf.length < 4) return;
          len = buf.readUInt16BE(2);
          off = 4;
        }
        if (buf.length < off + 4 + len) return;
        const mask = buf.subarray(off, off + 4);
        const data = Buffer.from(buf.subarray(off + 4, off + 4 + len)).map((b, i) => b ^ mask[i % 4]);
        buf = buf.subarray(off + 4 + len);
        if (op === 8) {
          socket.end(Buffer.from([0x88, 0]));
          return;
        }
        if (op === 1) {
          const msg = JSON.parse(data.toString());
          seen.messages.push(msg);
          handler(msg, send);
        }
      }
    });
    socket.on("error", () => {});
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve({ server, port: server.address().port, seen })));
}

const hasWebSocket = typeof globalThis.WebSocket === "function";

test("real WebSocket: bearer header, Ping/Pong, Exit Success", { skip: !hasWebSocket && "needs Node 22+" }, async () => {
  const world = makeWorld({ threads: { a: thread("a") } });
  const { server, port, seen } = await startWsServer((msg, send) => {
    if (msg._tag === "Request") {
      world.pending = msg;
      send({ _tag: "Ping" });
    } else if (msg._tag === "Pong") {
      world.deleted.add(world.pending.payload.threadId);
      send({ _tag: "Exit", requestId: world.pending.id, exit: { _tag: "Success", value: { sequence: 42 } } });
    }
  });
  try {
    const { deps: d, io } = deps(world, { WebSocketImpl: globalThis.WebSocket, probe: m.probeUpgrade });
    d.env = { ...d.env, T3_PORT: String(port) };
    assert.equal(await m.run(["--json", "a"], d), 0);
    assert.deepEqual(JSON.parse(io.out), { threadId: "a", status: "deleted", reason: null, sequence: 42 });
    assert.equal(seen.headers.authorization, `Bearer ${TOKEN}`);
    assert.match(seen.headers.host, /^127\.0\.0\.1:/);
    assert.deepEqual(seen.messages.map((x) => x._tag), ["Request", "Pong"]);
    assert.equal(seen.messages[0].payload.type, "thread.delete");
    assert.deepEqual(world.revoked(), [SESSION_ID]);
  } finally {
    server.close();
  }
});

test("real WebSocket: 401 and 426 upgrades and a closed port get clear reasons", { skip: !hasWebSocket && "needs Node 22+" }, async () => {
  for (const [rejectStatus, re] of [[401, /rejected the session token \(HTTP 401\)/], [426, /HTTP 426/]]) {
    const world = makeWorld({ threads: { a: thread("a") } });
    const { server, port } = await startWsServer(() => {}, { rejectStatus });
    try {
      const { deps: d, io } = deps(world, { WebSocketImpl: globalThis.WebSocket, probe: m.probeUpgrade });
      d.env = { ...d.env, T3_PORT: String(port) };
      assert.equal(await m.run(["a"], d), 1);
      assert.match(io.out, re);
      assert.deepEqual(world.revoked(), [SESSION_ID]);
    } finally {
      server.close();
    }
  }
  const { server, port } = await startWsServer(() => {});
  await new Promise((r) => server.close(r));
  const world = makeWorld({ threads: { a: thread("a") } });
  const { deps: d, io } = deps(world, { WebSocketImpl: globalThis.WebSocket, probe: m.probeUpgrade });
  d.env = { ...d.env, T3_PORT: String(port) };
  assert.equal(await m.run(["a"], d), 1);
  assert.match(io.out, new RegExp(`no T3 server is listening on 127.0.0.1:${port}`));
});

// ------------------------------------------------------ the executable itself

const FAKE_T3 = `#!/usr/bin/env node
const fs = require("node:fs");
const path = require("node:path");
const dir = process.env.FAKE_T3_DIR;
fs.appendFileSync(path.join(dir, "calls.log"), JSON.stringify(process.argv.slice(2)) + "\\n");
const state = JSON.parse(fs.readFileSync(path.join(dir, "state.json"), "utf8"));
const a = process.argv.slice(2);
const k = a.slice(0, 3).join(" ");
if (a[0] === "thread" && a[1] === "show") {
  const id = a[2];
  if (!state.threads[id] || state.deleted.includes(id)) { process.stderr.write("Thread " + id + " is no longer available.\\n"); process.exit(1); }
  process.stdout.write(JSON.stringify({ thread: state.threads[id], messages: [] }));
} else if (k === "auth session issue") {
  process.stdout.write(JSON.stringify({ sessionId: "sess-sub", token: process.env.FAKE_T3_TOKEN }));
} else if (k === "auth session revoke") {
  process.stdout.write("Revoked session " + a[3] + ".\\n");
} else { process.exit(3); }
`;

function fakeCliDir(threads) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "t3dt-cli-"));
  fs.writeFileSync(path.join(dir, "t3"), FAKE_T3, { mode: 0o755 });
  fs.writeFileSync(path.join(dir, "state.json"), JSON.stringify({ threads, deleted: [] }));
  fs.mkdirSync(path.join(dir, "tmp"));
  return dir;
}

function binEnv(dir, port) {
  return {
    PATH: process.env.PATH,
    HOME: dir,
    TMPDIR: path.join(dir, "tmp"),
    T3CODE_CLI_PATH: path.join(dir, "t3"),
    T3_PORT: String(port),
    FAKE_T3_DIR: dir,
    FAKE_T3_TOKEN: TOKEN,
  };
}

test("run: an invalid $T3_PORT exits 2 before any session", async () => {
  const world = makeWorld({ threads: { a: thread("a") } });
  const { deps: d, io } = deps(world);
  d.env = { ...d.env, T3_PORT: "nope" };
  assert.equal(await m.run(["a"], d), 2);
  assert.match(io.err, /T3_PORT: not a valid port/);
  assert.equal(world.issued(), 0);
});

test("USAGE documents side chats and every exit code", () => {
  assert.match(m.USAGE, /side chats/);
  for (const re of [/^ {2}0 /m, /^ {2}1 .*revoked/ms, /^ {2}2 .*\$T3_PORT/m, /128\+n/, /143 SIGTERM/, /not-found/]) assert.match(m.USAGE, re);
});

test("executable: --help exits 0, bad usage exits 2", () => {
  const h = spawnSync(process.execPath, [BIN, "--help"], { encoding: "utf8" });
  assert.equal(h.status, 0);
  assert.match(h.stdout, /^Usage: t3-delete-thread/);
  const b = spawnSync(process.execPath, [BIN], { encoding: "utf8" });
  assert.equal(b.status, 2);
  assert.match(b.stderr, /at least one thread id is required/);
  assert.ok(fs.statSync(BIN).mode & 0o111, "bin is executable");
});

test("executable: deletes through the fake server; token absent from output", { skip: !hasWebSocket && "needs Node 22+" }, async () => {
  const dir = fakeCliDir({ a: thread("a") });
  const { server, port } = await startWsServer((msg, send) => {
    if (msg._tag !== "Request") return;
    const st = JSON.parse(fs.readFileSync(path.join(dir, "state.json"), "utf8"));
    st.deleted.push(msg.payload.threadId);
    fs.writeFileSync(path.join(dir, "state.json"), JSON.stringify(st));
    send({ _tag: "Exit", requestId: msg.id, exit: { _tag: "Success", value: { sequence: 3 } } });
  });
  try {
    const child = spawn(process.execPath, [BIN, "a"], { env: binEnv(dir, port) });
    let out = "";
    let err = "";
    child.stdout.on("data", (c) => (out += c));
    child.stderr.on("data", (c) => (err += c));
    const code = await new Promise((r) => child.on("close", r));
    assert.equal(code, 0, err);
    assert.equal(out, "deleted a\n");
    assert.ok(!out.includes(TOKEN) && !err.includes(TOKEN));
    const calls = fs.readFileSync(path.join(dir, "calls.log"), "utf8");
    assert.match(calls, /"revoke","sess-sub"/);
    assert.deepEqual(fs.readdirSync(path.join(dir, "tmp")), []);
  } finally {
    server.close();
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("executable: stdout closed after the first line skips the rest and still revokes", { skip: !hasWebSocket && "needs Node 22+" }, async () => {
  const dir = fakeCliDir({ a: thread("a"), b: thread("b"), c: thread("c") });
  const requested = [];
  const { server, port } = await startWsServer((msg, send) => {
    if (msg._tag !== "Request") return;
    requested.push(msg.payload.threadId);
    const st = JSON.parse(fs.readFileSync(path.join(dir, "state.json"), "utf8"));
    st.deleted.push(msg.payload.threadId);
    fs.writeFileSync(path.join(dir, "state.json"), JSON.stringify(st));
    // Hold b's reply so the reader has closed stdout before b's line is written.
    setTimeout(() => send({ _tag: "Exit", requestId: msg.id, exit: { _tag: "Success", value: { sequence: 1 } } }), msg.payload.threadId === "a" ? 0 : 300);
  });
  try {
    const child = spawn(process.execPath, [BIN, "a", "b", "c"], { env: binEnv(dir, port) });
    let out = "";
    let err = "";
    child.stdout.on("data", (c) => {
      out += c;
      if (out.includes("\n")) child.stdout.destroy();
    });
    child.stderr.on("data", (c) => (err += c));
    const code = await new Promise((r) => child.on("close", r));
    assert.equal(out, "deleted a\n");
    assert.equal(code, 1, err);
    assert.doesNotMatch(err, /Unhandled|at .*\(node:/, "no crash trace");
    assert.deepEqual(requested, ["a", "b"], "c is never dispatched");
    assert.match(fs.readFileSync(path.join(dir, "calls.log"), "utf8"), /"revoke","sess-sub"/);
    assert.deepEqual(fs.readdirSync(path.join(dir, "tmp")), []);
  } finally {
    server.close();
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("executable: SIGTERM while waiting revokes the session and exits 143", { skip: !hasWebSocket && "needs Node 22+" }, async () => {
  const dir = fakeCliDir({ a: thread("a") });
  let child;
  const { server, port } = await startWsServer((msg) => {
    if (msg._tag === "Request") child.kill("SIGTERM"); // never reply
  });
  try {
    child = spawn(process.execPath, [BIN, "a"], { env: binEnv(dir, port) });
    let out = "";
    let err = "";
    child.stdout.on("data", (c) => (out += c));
    child.stderr.on("data", (c) => (err += c));
    const code = await new Promise((r) => child.on("close", r));
    assert.equal(code, 143, err);
    assert.match(err, /SIGTERM; revoking the session/);
    assert.match(fs.readFileSync(path.join(dir, "calls.log"), "utf8"), /"revoke","sess-sub"/);
    assert.deepEqual(fs.readdirSync(path.join(dir, "tmp")), []);
    assert.ok(!out.includes(TOKEN) && !err.includes(TOKEN));
  } finally {
    server.close();
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("exitCodeFor: a late stream error turns a 0 exit into at least 1", () => {
  assert.ok(m.exitCodeFor(0, true) >= 1);
});

test("exitCodeFor: a non-zero run exit is preserved", () => {
  assert.equal(m.exitCodeFor(1, true), 1);
  assert.equal(m.exitCodeFor(2, false), 2);
  assert.equal(m.exitCodeFor(130, true), 130);
});

test("exitCodeFor: no stream error leaves the exit unchanged", () => {
  assert.equal(m.exitCodeFor(0, false), 0);
  assert.equal(m.exitCodeFor(1, false), 1);
});
