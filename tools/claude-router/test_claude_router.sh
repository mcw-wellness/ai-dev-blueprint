#!/bin/bash
# Tests for the `claude` router. Run: bash test_claude_router.sh
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ROUTER="$HERE/claude"
fails=0

setup() {
  T=$(mktemp -d)
  mkdir -p "$T/home/.claude" "$T/home/.claude-eventus2" "$T/bin"
  # Fake real claude and caffeinate: print what they were called with.
  printf '#!/bin/bash\necho "dir=${CLAUDE_CONFIG_DIR:-unset} inst=${CLAUDE_INSTANCE:-unset} args=$* pwd=$PWD"\n' > "$T/real"
  printf '#!/bin/bash\necho "caffeinate $1"; shift; exec "$@"\n' > "$T/bin/caffeinate"
  printf '#!/bin/bash\necho "osascript" >> "%s/osa.log"\n' "$T" > "$T/bin/osascript"
  chmod +x "$T/real" "$T/bin/caffeinate" "$T/bin/osascript"
}

run() { env -u CLAUDE_CONFIG_DIR -u CLAUDE_INSTANCE HOME="$T/home" PATH="$T/bin:$PATH" \
          CLAUDE_ROUTER_REAL="$T/real" "$@"; }

check() {  # name, expected substring, actual
  if [[ "$3" == *"$2"* ]]; then echo "ok   $1"; else echo "FAIL $1: wanted '$2' in '$3'"; fails=$((fails+1)); fi
}

setup; echo eventus2 > "$T/home/.claude/active-profile"
out=$(run "$ROUTER" --resume s1 2>&1)
check "opens the active profile" "dir=$T/home/.claude-eventus2 inst=eventus2" "$out"
check "interactive gets the launcher flags" "caffeinate -i" "$out"
check "interactive gets the launcher flags (2)" "args=--dangerously-skip-permissions --verbose --resume s1" "$out"

setup; echo eventus2 > "$T/home/.claude/active-profile"
out=$(run "$ROUTER" mcp list 2>&1)
check "subcommand passes through on the active profile" "dir=$T/home/.claude-eventus2 inst=eventus2 args=mcp list" "$out"
[[ "$out" != *caffeinate* ]]; check "subcommand has no caffeinate" "0" "$?"

setup; echo eventus2 > "$T/home/.claude/active-profile"
out=$(run "$ROUTER" -p hello 2>&1)
check "print mode gets no extra flags" "inst=eventus2 args=-p hello" "$out"
[ ! -f "$T/osa.log" ]; check "print mode leaves the background alone" "0" "$?"

setup; echo default > "$T/home/.claude/active-profile"
out=$(run "$ROUTER" 2>&1)
check "default profile runs without a config dir" "dir=unset inst=unset" "$out"

setup
out=$(env -u CLAUDE_INSTANCE HOME="$T/home" PATH="$T/bin:$PATH" CLAUDE_ROUTER_REAL="$T/real" CLAUDE_CONFIG_DIR=/x/.claude-tcp "$ROUTER" -c 2>&1)
check "already inside a profile: untouched pass-through" "dir=/x/.claude-tcp inst=unset args=-c" "$out"

setup
out=$(run "$ROUTER" 2>&1); rc=$?
check "no active profile is an error" "1" "$rc"
check "no active profile says how to fix" "active-profile" "$out"

setup; echo nosuch > "$T/home/.claude/active-profile"
out=$(run "$ROUTER" 2>&1); rc=$?
check "unknown profile is an error" "1" "$rc"
check "unknown profile names it" "nosuch" "$out"


# claude-session: the wrapper every launcher runs Claude through.
SESSION="$HERE/claude-session"
setup
printf 'import sys\nprint("resume", *sys.argv[1:])\n' > "$T/switchpy"
srun() { env HOME="$T/home" PATH="$T/bin:$PATH" CLAUDE_SWITCH_TTY=/dev/ttys009 CLAUDE_SWITCH_PY="$T/switchpy" "$@"; }
out=$(srun "$SESSION" "$T/real" --resume s1 2>&1); rc=$?
check "session runs claude under caffeinate" "caffeinate -i" "$out"
check "session passes the args" "args=--resume s1" "$out"
check "no request: plain exit" "0" "$rc"
[[ "$out" != *resume\ /* ]]; check "no request: no resume" "0" "$?"

printf '#!/bin/bash\necho "CLAUDE_SESSION_WRAPPED=$CLAUDE_SESSION_WRAPPED"\n' > "$T/real2"; chmod +x "$T/real2"
out=$(srun "$SESSION" "$T/real2" 2>&1)
check "session marks claude as wrapped (switch.py checks it)" "CLAUDE_SESSION_WRAPPED=1" "$out"

mkdir -p "$T/home/.claude/switch-requests"; echo '{}' > "$T/home/.claude/switch-requests/ttys009"
out=$(srun "$SESSION" "$T/real" 2>&1)
check "request for this tab: hands over to switch.py resume" "resume resume $T/home/.claude/switch-requests/ttys009" "$out"

echo '{}' > "$T/home/.claude/switch-requests/ttys004"; rm -f "$T/home/.claude/switch-requests/ttys009"
out=$(srun "$SESSION" "$T/real" 2>&1)
[[ "$out" != *"resume resume"* ]]; check "request for another tab is ignored" "0" "$?"

printf '#!/bin/bash\nexit 3\n' > "$T/real3"; chmod +x "$T/real3"
srun "$SESSION" "$T/real3" >/dev/null 2>&1; rc=$?
check "claude's exit code is kept" "3" "$rc"

setup; echo eventus2 > "$T/home/.claude/active-profile"
printf '#!/bin/bash\necho "CLAUDE_SESSION_WRAPPED=$CLAUDE_SESSION_WRAPPED"\n' > "$T/real2"; chmod +x "$T/real2"
check "router starts claude through claude-session" "CLAUDE_SESSION_WRAPPED=1" "$(run env CLAUDE_ROUTER_REAL="$T/real2" "$ROUTER" 2>&1)"

# --resume <session id>: find the chat in any profile, open it on the default profile (Almir, 2026-12-08).
SID=0b9c1d2e-3f40-4a5b-8c6d-7e8f90a1b2c3
setup; echo eventus2 > "$T/home/.claude/active-profile"
mkdir -p "$T/home/.claude-eventus2/projects/-w/$SID/subagents" "$T/work"
printf '{"type":"x"}\n{"cwd":"%s","sessionId":"%s"}\n' "$T/work" "$SID" > "$T/home/.claude-eventus2/projects/-w/$SID.jsonl"
echo subagent-ok > "$T/home/.claude-eventus2/projects/-w/$SID/subagents/a.jsonl"
out=$(cd / && run "$ROUTER" --resume "$SID" 2>&1)
check "resume by id runs on the default profile" "dir=unset inst=unset" "$out"
check "resume by id keeps the args" "args=--dangerously-skip-permissions --verbose --resume $SID" "$out"
check "resume by id starts in the chat's folder" "pwd=$T/work" "$out"
check "resume by id copies the transcript" "1" "$([ -f "$T/home/.claude/projects/-w/$SID.jsonl" ] && echo 1)"
check "resume by id copies the session folder" "subagent-ok" "$(cat "$T/home/.claude/projects/-w/$SID/subagents/a.jsonl" 2>&1)"
check "resume by id leaves the active profile alone" "eventus2" "$(cat "$T/home/.claude/active-profile")"
out=$(cd / && run "$ROUTER" -r "$SID" 2>&1)
check "-r <id> works the same" "dir=unset inst=unset" "$out"
out=$(cd / && run "$ROUTER" "--resume=$SID" 2>&1)
check "--resume=<id> works the same" "pwd=$T/work" "$out"

setup; echo eventus2 > "$T/home/.claude/active-profile"
out=$(run "$ROUTER" --resume "$SID" 2>&1); rc=$?
check "unknown session id is an error" "1" "$rc"
check "unknown session id names it" "$SID" "$out"

[ "$fails" -eq 0 ] && echo "all passed" || { echo "$fails failed"; exit 1; }
