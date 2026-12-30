#!/usr/bin/env bash
# Tests for bin/crew-session-project, the codex PATH shim, and crew-codex's
# refusal to launch when the session project cannot be settled. A fake gateway
# on 127.0.0.1 stands in for the session-project plugin; nothing here touches
# the developer's real ~/.codex or ~/.claude.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HELPER="$HERE/../bin/crew-session-project"
SHIM="$HERE/../libexec/codex-shim/codex"
CREW="$HERE/../bin/crew-codex"
TMP="$(mktemp -d)"
SRV_PID=""
cleanup() {
  if [[ -n "$SRV_PID" ]]; then kill "$SRV_PID" 2>/dev/null || true; wait "$SRV_PID" 2>/dev/null || true; fi
  rm -rf "$TMP"
}
trap cleanup EXIT

pass=0 fail=0 skipped=0
ok()  { echo "PASS: $1"; pass=$((pass + 1)); }
bad() { echo "FAIL: $1"; [[ -n "${2:-}" ]] && printf '      %s\n' "$2"; fail=$((fail + 1)); }

if ! python3 -c 'import tomllib' 2>/dev/null; then
  echo "SKIP: python3 lacks tomllib (needs 3.11+); session-project cases not run"
  echo "0 passed, 0 failed, 1 skipped"
  exit 77   # run.sh counts this as skipped, not passed
fi

TOKEN="tok-SECRET-$$-do-not-print"
STATE="$TMP/state.json" LOG="$TMP/requests.jsonl"

cat > "$TMP/gateway.py" <<'PY'
import base64, http.server, json, sys
state_path, log_path, port_path = sys.argv[1:4]

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def record(self, entry):
        with open(log_path, 'a') as f:
            f.write(json.dumps(entry) + '\n')

    def reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        st = json.load(open(state_path))
        self.record({'method': 'GET', 'path': self.path, 'auth': self.headers.get('Authorization')})
        if st.get('fail'):
            return self.reply(503, {})
        if st.get('deny'):
            return self.reply(403, {})
        status = 'active' if st.get('active') else 'disabled'
        self.reply(200, {'plugins': [{'name': 'sessionproject', 'status': {'name': 'sessionproject', 'status': status}}]})

    def do_POST(self):
        st = json.load(open(state_path))
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        raw = self.headers.get('x-aidea-session-project-control') or ''
        control = json.loads(base64.urlsafe_b64decode(raw[3:] + '=' * (-len(raw[3:]) % 4))) if raw.startswith('v1.') else None
        session = self.headers.get('x-bf-session-id')
        self.record({'method': 'POST', 'path': self.path, 'session': session, 'control': control,
                     'auth': self.headers.get('Authorization'), 'model': json.loads(body).get('model')})
        projects = st.get('projects', [])
        op = (control or {}).get('op')
        bound = {'status': 'registered', 'number': 1, 'offer_id': 'o1', 'revision': 1}
        if op == 'inherit':
            if control.get('parent_session') in st.get('bound_parents', []):
                payload = dict(bound, project=projects[0])
            else:
                payload = {'status': 'no_parent_project', 'message': 'no project', 'retryable': False}
        elif op == 'offer':
            payload = {'status': 'offer', 'offer_id': 'o1', 'revision': 1, 'expires_at': '', 'projects': projects}
        elif op == 'choose':
            n = control.get('number')
            payload = dict(bound, number=n, project=projects[n - 1]) if 1 <= n <= len(projects) else {'status': 'invalid_choice'}
        else:
            payload = {'status': 'invalid_control'}
        payload.update(version=1, session_id=session)
        text = 'AIDEA_SESSION_PROJECT_V1\n' + json.dumps(payload)
        self.reply(200, {'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': text}]}]})

srv = http.server.HTTPServer(('127.0.0.1', 0), H)
open(port_path, 'w').write(str(srv.server_address[1]))
srv.serve_forever()
PY

PROJECTS='[{"id":"p-one","name":"Project One","capital_code":"CC1"},{"id":"p-two","name":"Project Two","capital_code":"CC2"}]'
set_state() { printf '%s' "$1" > "$STATE"; : > "$LOG"; }
set_state "{\"active\":true,\"bound_parents\":[\"parent-1\"],\"projects\":$PROJECTS}"
python3 "$TMP/gateway.py" "$STATE" "$LOG" "$TMP/port" & SRV_PID=$!
for _ in $(seq 1 50); do [[ -s "$TMP/port" ]] && break; sleep 0.1; done
PORT="$(cat "$TMP/port")"

# A codex home whose provider points at the fake gateway, with an auth command.
mkdir -p "$TMP/codex-home" "$TMP/empty-home" "$TMP/claude/plugins/data/crew"
printf '#!/bin/sh\nprintf %%s %s\n' "$TOKEN" > "$TMP/auth.sh"; chmod +x "$TMP/auth.sh"
cat > "$TMP/codex-home/config.toml" <<EOF
model_provider = "gw-test"
model = "model-x"

[model_providers.gw-test]
name = "gw-test"
base_url = "http://127.0.0.1:$PORT/v1"

[model_providers.gw-test.auth]
command = "$TMP/auth.sh"
args = []
EOF

run_helper() { # env assignments come from the caller via `env`
  out="$(env -u CREW_CODEX_DEFAULT_PROJECT -u CREW_CODEX_SESSION_PROJECT -u CODEX_COMPANION_SESSION_ID -u CLAUDE_CODE_SESSION_ID \
    CLAUDE_CONFIG_DIR="$TMP/claude" CREW_CONFIG_FILE="$TMP/claude/plugins/data/crew/config.json" \
    "$@" python3 "$HELPER" bind 2>"$TMP/err")" && rc=0 || rc=$?
  err="$(cat "$TMP/err")"
}
requests() { python3 -c 'import json,sys; print(" ".join((r["method"]+":"+((r.get("control") or {}).get("op") or r["path"])) for r in map(json.loads, open(sys.argv[1]))))' "$LOG"; }
no_token() {
  if grep -qF "$TOKEN" <<<"$out$err"; then bad "$1: token leaked to output"; else ok "$1: token not in output"; fi
}

# 1. No codex config at all: nothing to do, no network.
set_state "{\"active\":true,\"bound_parents\":[\"parent-1\"],\"projects\":$PROJECTS}"
run_helper CODEX_HOME="$TMP/empty-home" CLAUDE_CODE_SESSION_ID=parent-1
[[ $rc -eq 0 && -z "$out" && ! -s "$LOG" ]] && ok "no config: exit 0, no output, no requests" || bad "no config" "rc=$rc out=$out"

# 2. Built-in provider (not in [model_providers]): no network.
printf 'model_provider = "openai"\n' > "$TMP/empty-home/config.toml"
run_helper CODEX_HOME="$TMP/empty-home" CLAUDE_CODE_SESSION_ID=parent-1
[[ $rc -eq 0 && -z "$out" && ! -s "$LOG" ]] && ok "built-in provider: no requests" || bad "built-in provider" "rc=$rc out=$out"
rm -f "$TMP/empty-home/config.toml"

# 3. Plugin not active: only the plugin check, then proceed unbound.
set_state "{\"active\":false,\"bound_parents\":[\"parent-1\"],\"projects\":$PROJECTS}"
run_helper CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1
[[ $rc -eq 0 && -z "$out" && "$(requests)" == "GET:/api/plugins" ]] && ok "plugin inactive: exit 0, plugin check only" || bad "plugin inactive" "rc=$rc out=$out req=$(requests)"

# 4. Bound parent: inherit, print the override for the fresh child id.
set_state "{\"active\":true,\"bound_parents\":[\"parent-1\"],\"projects\":$PROJECTS}"
run_helper CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1
child="$(sed -nE 's/^model_providers\.gw-test\.http_headers\.x-bf-session-id="(crew-codex-[0-9a-f-]{36})"$/\1/p' <<<"$out")"
[[ $rc -eq 0 && -n "$child" ]] && ok "bound parent: prints the -c header override" || bad "bound parent override" "rc=$rc out=$out err=$err"
[[ "$(requests)" == "GET:/api/plugins POST:inherit" ]] && ok "bound parent: inherit only (no offer/choose)" || bad "bound parent requests" "$(requests)"
python3 - "$LOG" "$child" "$TOKEN" <<'PY' && ok "inherit carries child session, parent, bearer token, model" || bad "inherit request shape"
import json, sys
log, child, token = sys.argv[1:]
post = [json.loads(l) for l in open(log) if '"POST"' in l][0]
assert post['path'] == '/v1/responses', post
assert post['session'] == child and post['control'] == {'op': 'inherit', 'parent_session': 'parent-1'}, post
assert post['auth'] == 'Bearer ' + token and post['model'] == 'model-x', post
PY
grep -q 'charged to Project One \[CC1\] (inherited from session parent-1)' <<<"$err" && ok "bound parent: stderr names the project" || bad "bound parent stderr" "$err"
no_token "bound parent"

# 5. CODEX_COMPANION_SESSION_ID is the fallback parent.
set_state "{\"active\":true,\"bound_parents\":[\"parent-2\"],\"projects\":$PROJECTS}"
run_helper CODEX_HOME="$TMP/codex-home" CODEX_COMPANION_SESSION_ID=parent-2
[[ $rc -eq 0 && -n "$out" ]] && ok "companion session id is the fallback parent" || bad "fallback parent" "rc=$rc err=$err"

# 6. Unbound parent + default in crew config: offer, then choose the match.
set_state "{\"active\":true,\"bound_parents\":[],\"projects\":$PROJECTS}"
printf '{"codex_default_project":"project two"}' > "$TMP/claude/plugins/data/crew/config.json"
run_helper CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1
[[ $rc -eq 0 && -n "$out" && "$(requests)" == "GET:/api/plugins POST:inherit POST:offer POST:choose" ]] \
  && ok "unbound parent: falls back to the configured default" || bad "default fallback" "rc=$rc req=$(requests) err=$err"
grep -q '"number": 2' "$LOG" && ok "default: chooses the matching number" || bad "default number" "$(cat "$LOG")"
grep -q 'Project Two \[CC2\] (configured default)' <<<"$err" && ok "default: stderr names it" || bad "default stderr" "$err"
no_token "default"

# 7. Env var default wins over crew config.
set_state "{\"active\":true,\"bound_parents\":[],\"projects\":$PROJECTS}"
run_helper CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1 CREW_CODEX_DEFAULT_PROJECT=p-one
grep -q 'Project One' <<<"$err" && [[ $rc -eq 0 ]] && ok "CREW_CODEX_DEFAULT_PROJECT overrides the crew config" || bad "env default" "rc=$rc err=$err"

# 8. No parent project and no default: fail fast with exit 3, no offer.
rm -f "$TMP/claude/plugins/data/crew/config.json"
set_state "{\"active\":true,\"bound_parents\":[],\"projects\":$PROJECTS}"
run_helper CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1
[[ $rc -eq 3 && -z "$out" && "$(requests)" == "GET:/api/plugins POST:inherit" ]] && ok "no parent project, no default: exit 3 before any offer" || bad "fail fast" "rc=$rc req=$(requests)"
grep -q 'crew-configure set codex_default_project' <<<"$err" && grep -q 'Codex was not started' <<<"$err" \
  && ok "fail fast: message says how to fix it" || bad "fail-fast message" "$err"
no_token "fail fast"

# 9. No calling session id and no default: exit 3 without any control.
: > "$LOG"
run_helper CODEX_HOME="$TMP/codex-home"
[[ $rc -eq 3 && "$(requests)" == "GET:/api/plugins" ]] && grep -q 'CLAUDE_CODE_SESSION_ID' <<<"$err" \
  && ok "no parent id, no default: exit 3" || bad "no parent id" "rc=$rc req=$(requests) err=$err"

# 10. Default that the gateway does not offer: exit 3, lists what is offered.
run_helper CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1 CREW_CODEX_DEFAULT_PROJECT=nope
[[ $rc -eq 3 ]] && grep -q 'offered: Project One \[CC1\], Project Two \[CC2\]' <<<"$err" \
  && ok "unknown default: exit 3 with the offered list" || bad "unknown default" "rc=$rc err=$err"

# 11. Gateway error: exit 4.
set_state '{"fail":true}'
run_helper CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1
[[ $rc -eq 4 && -z "$out" ]] && ok "gateway 5xx: exit 4" || bad "gateway error" "rc=$rc err=$err"
no_token "gateway error"

# 11b. 403 on the plugin check fails closed (exit 4), not "inactive".
set_state "{\"active\":true,\"deny\":true,\"projects\":$PROJECTS}"
run_helper CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1
[[ $rc -eq 4 && -z "$out" ]] && grep -q 'CREW_CODEX_SESSION_PROJECT=off' <<<"$err" && ok "plugin check 403: exit 4 (fail closed)" || bad "403 fail closed" "rc=$rc err=$err"

# 11c. A token with a trailing diagnostic line is refused and never echoed.
printf '#!/bin/sh\nprintf "%%s\\nhelper diagnostic\\n" %s\n' "$TOKEN" > "$TMP/auth.sh"
set_state "{\"active\":true,\"bound_parents\":[\"parent-1\"],\"projects\":$PROJECTS}"
run_helper CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1
[[ $rc -eq 4 && -z "$out" && ! -s "$LOG" ]] && ok "multi-line token: exit 4 before any request" || bad "multi-line token" "rc=$rc err=$err"
no_token "multi-line token"
printf '#!/bin/sh\nprintf %%s %s\n' "$TOKEN" > "$TMP/auth.sh"

# 11d. A profile overrides model_provider and model; env_key supplies the token.
mkdir -p "$TMP/prof-home"
cat > "$TMP/prof-home/config.toml" <<EOF
model_provider = "openai"
profile = "gw"

[profiles.gw]
model_provider = "gw-test"
model = "model-p"

[model_providers.gw-test]
base_url = "http://127.0.0.1:$PORT/v1"
env_key = "CREW_TEST_GW_KEY"
EOF
set_state "{\"active\":true,\"bound_parents\":[\"parent-1\"],\"projects\":$PROJECTS}"
run_helper CODEX_HOME="$TMP/prof-home" CLAUDE_CODE_SESSION_ID=parent-1 CREW_TEST_GW_KEY="$TOKEN"
[[ $rc -eq 0 && -n "$out" ]] && grep -q '"model": "model-p"' "$LOG" && grep -qF "\"auth\": \"Bearer $TOKEN\"" "$LOG" \
  && ok "profile selects provider and model; env_key supplies the token" || bad "profile/env_key" "rc=$rc err=$err"
no_token "env_key"

# 11e. env_key unset: exit 4 before any request.
: > "$LOG"
run_helper CODEX_HOME="$TMP/prof-home" CLAUDE_CODE_SESSION_ID=parent-1
[[ $rc -eq 4 && ! -s "$LOG" ]] && grep -q 'CREW_TEST_GW_KEY, which is unset' <<<"$err" \
  && ok "unset env_key: exit 4" || bad "unset env_key" "rc=$rc err=$err"

# 11f. A profile selecting a provider config.toml does not define: no network.
printf 'profile = "x"\n[profiles.x]\nmodel_provider = "openai"\n' > "$TMP/prof-home/config.toml"
: > "$LOG"
run_helper CODEX_HOME="$TMP/prof-home" CLAUDE_CODE_SESSION_ID=parent-1
[[ $rc -eq 0 && -z "$out" && ! -s "$LOG" ]] && ok "profile with built-in provider: no requests" || bad "profile builtin" "rc=$rc"

# 11g. A provider id that cannot be written in a -c path is refused.
cat > "$TMP/prof-home/config.toml" <<EOF
model_provider = "gw.dot"
[model_providers."gw.dot"]
base_url = "http://127.0.0.1:$PORT/v1"
experimental_bearer_token = "$TOKEN"
EOF
set_state "{\"active\":true,\"bound_parents\":[\"parent-1\"],\"projects\":$PROJECTS}"
run_helper CODEX_HOME="$TMP/prof-home" CLAUDE_CODE_SESSION_ID=parent-1
[[ $rc -eq 4 && -z "$out" ]] && grep -q 'cannot be named in a codex -c override' <<<"$err" \
  && ok "dotted provider id: exit 4" || bad "provider id" "rc=$rc err=$err"
no_token "bearer token"

# 12. Opt-out skips everything.
set_state "{\"active\":true,\"bound_parents\":[],\"projects\":$PROJECTS}"
run_helper CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1 CREW_CODEX_SESSION_PROJECT=off
[[ $rc -eq 0 && -z "$out" && ! -s "$LOG" ]] && ok "CREW_CODEX_SESSION_PROJECT=off: no requests" || bad "opt-out" "rc=$rc"

# 13. Usage.
python3 "$HELPER" >/dev/null 2>&1 && rc=0 || rc=$?
[[ $rc -eq 2 ]] && ok "no subcommand: exit 2" || bad "usage" "rc=$rc"

# ---- the shim --------------------------------------------------------------
printf '#!/bin/sh\nfor a in "$@"; do printf "[%%s]" "$a"; done\n' > "$TMP/real-codex"; chmod +x "$TMP/real-codex"
out="$(CREW_CODEX_REAL_BIN="$TMP/real-codex" CREW_CODEX_SESSION_CONFIG='k.h.x="v"' "$SHIM" app-server 2>&1)" && rc=0 || rc=$?
[[ $rc -eq 0 && "$out" == '[-c][k.h.x="v"][app-server]' ]] && ok "shim prepends -c <override>" || bad "shim prepend" "rc=$rc out=$out"
out="$(env -u CREW_CODEX_SESSION_CONFIG CREW_CODEX_REAL_BIN="$TMP/real-codex" "$SHIM" review x 2>&1)" && rc=0 || rc=$?
[[ "$out" == '[review][x]' ]] && ok "shim without an override passes argv through" || bad "shim passthrough" "$out"
out="$(CREW_CODEX_REAL_BIN="$SHIM" "$SHIM" x 2>&1)" && rc=0 || rc=$?
[[ $rc -eq 127 ]] && ok "shim refuses to exec itself" || bad "shim recursion guard" "rc=$rc"
out="$(env -u CREW_CODEX_REAL_BIN "$SHIM" x 2>&1)" && rc=0 || rc=$?
[[ $rc -eq 127 ]] && ok "shim refuses a missing real binary" || bad "shim unset" "rc=$rc"

# stub_companion <path>: write a stub codex-companion.mjs from stdin, then give
# it the upstream parse step (tests/fixtures/companion-parse) that
# lib/effective-model.mjs reads to decide a dispatch's model. The stub's own
# top-level code is all that runs; the appended declarations never execute.
stub_companion() {
  cat > "$1"
  cat "$HERE/fixtures/companion-parse/parse-step.mjs" >> "$1"
  mkdir -p "$(dirname "$1")/lib"
  cp "$HERE/fixtures/companion-parse/args.mjs" "$(dirname "$1")/lib/args.mjs"
}

# ---- crew-codex wiring -----------------------------------------------------
# A companion that records how it was started and what `codex` resolves to.
mkdir -p "$TMP/cc/plugins" "$TMP/cc/install/scripts" "$TMP/bin"
stub_companion "$TMP/cc/install/scripts/codex-companion.mjs" <<'EOF'
import { execFileSync } from "node:child_process";
console.log("COMPANION-RAN " + process.argv.slice(2).join(","));
console.log("CODEX-SAYS " + execFileSync("codex", ["app-server"], { encoding: "utf8" }));
EOF
echo "{\"version\":2,\"plugins\":{\"codex@openai-codex\":[{\"installPath\":\"$TMP/cc/install\"}]}}" > "$TMP/cc/plugins/installed_plugins.json"
cp "$TMP/real-codex" "$TMP/bin/codex"
crew() {
  out="$(env -u CREW_CODEX_DEFAULT_PROJECT -u CREW_CODEX_REAL_BIN -u CREW_CODEX_SESSION_CONFIG -u CLAUDE_CODE_SESSION_ID \
    CLAUDE_CONFIG_DIR="$TMP/cc" CREW_CONFIG_FILE="$TMP/none.json" CREW_CODEX_NO_JOB_BROKER=1 \
    CREW_CODEX_ARCHIVE_DIR="$TMP/archive" PATH="$TMP/bin:$PATH" "$@" 2>&1)" && rc=0 || rc=$?
}

set_state "{\"active\":true,\"bound_parents\":[],\"projects\":$PROJECTS}"
crew CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1 bash "$CREW" task "hello"
[[ $rc -eq 3 ]] && ! grep -q COMPANION-RAN <<<"$out" && grep -q 'No Codex job was started' <<<"$out" \
  && ok "crew-codex task: refuses before the companion runs when no project" || bad "crew-codex refusal" "rc=$rc out=$out"

set_state "{\"active\":true,\"bound_parents\":[\"parent-1\"],\"projects\":$PROJECTS}"
crew CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1 bash "$CREW" task "hello"
grep -qE 'CODEX-SAYS \[-c\]\[model_providers\.gw-test\.http_headers\.x-bf-session-id="crew-codex-[0-9a-f-]{36}"\]\[app-server\]' <<<"$out" \
  && ok "crew-codex task: codex started by the companion carries the session header" || bad "crew-codex header" "rc=$rc out=$out"
grep -qF "$TOKEN" <<<"$out" && bad "crew-codex: token leaked" || ok "crew-codex: token not in output"

crew CODEX_HOME="$TMP/empty-home" CLAUDE_CODE_SESSION_ID=parent-1 bash "$CREW" task "hello"
grep -q 'CODEX-SAYS \[app-server\]' <<<"$out" && ok "crew-codex task: no gateway, codex runs unchanged" || bad "crew-codex passthrough" "rc=$rc out=$out"

: > "$LOG"
crew CODEX_HOME="$TMP/codex-home" CLAUDE_CODE_SESSION_ID=parent-1 bash "$CREW" status
[[ ! -s "$LOG" ]] && ok "crew-codex status: no session-project calls" || bad "status bound" "$(requests)"

echo
echo "$pass passed, $fail failed, $skipped skipped"
[[ "$fail" -eq 0 ]]
