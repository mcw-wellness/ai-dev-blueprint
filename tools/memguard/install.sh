#!/bin/bash
# Installs memguard for this user: command, Gradle hook, idle timeout, launchd watcher. Safe to run again.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p ~/bin ~/.gradle/init.d ~/Library/LaunchAgents
# A copy, not a symlink: launchd jobs may not read ~/Documents (macOS privacy), so run install.sh again after a change.
rm -f ~/bin/memguard; cp "$HERE/memguard.py" ~/bin/memguard; chmod +x ~/bin/memguard
ln -sfn "$HERE/memguard.init.gradle" ~/.gradle/init.d/memguard.init.gradle
P=~/.gradle/gradle.properties; touch "$P"
[ -z "$(tail -c1 "$P")" ] || echo >> "$P"   # a last line without a newline would swallow the line we add
grep -q '^org.gradle.daemon.idletimeout=' "$P" || echo 'org.gradle.daemon.idletimeout=120000' >> "$P"
sed "s|__HOME__|$HOME|g" "$HERE/com.almir.memguard.plist" > ~/Library/LaunchAgents/com.almir.memguard.plist
launchctl bootout "gui/$UID/com.almir.memguard" 2>/dev/null || true
launchctl bootstrap "gui/$UID" ~/Library/LaunchAgents/com.almir.memguard.plist
sleep 1
launchctl print "gui/$UID/com.almir.memguard" | grep -qE '^\s+state = running' || { echo "memguard watcher is NOT running, see ~/Library/Logs/memguard.err" >&2; exit 1; }
echo "watcher: running"
~/bin/memguard status
