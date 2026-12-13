#!/bin/bash
# Installs memguard for this user: command, Gradle hook, idle timeout, launchd watcher. Safe to run again.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p ~/bin ~/.gradle/init.d ~/Library/LaunchAgents
# A copy, not a symlink: launchd jobs may not read ~/Documents (macOS privacy), so run install.sh again after a change.
rm -f ~/bin/memguard; cp "$HERE/memguard.py" ~/bin/memguard; chmod +x ~/bin/memguard
ln -sfn "$HERE/memguard.init.gradle" ~/.gradle/init.d/memguard.init.gradle
P=~/.gradle/gradle.properties; touch "$P"
grep -q '^org.gradle.daemon.idletimeout=' "$P" || echo 'org.gradle.daemon.idletimeout=120000' >> "$P"
sed "s|__HOME__|$HOME|g" "$HERE/com.almir.memguard.plist" > ~/Library/LaunchAgents/com.almir.memguard.plist
launchctl bootout "gui/$UID/com.almir.memguard" 2>/dev/null || true
launchctl bootstrap "gui/$UID" ~/Library/LaunchAgents/com.almir.memguard.plist
sleep 1
launchctl print "gui/$UID/com.almir.memguard" | grep -E 'state =|pid ='
~/bin/memguard status
