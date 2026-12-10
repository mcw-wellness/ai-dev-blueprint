import type { Register } from 'claude-code'

// /switch <profile> must work when this profile's usage limit is reached (Almir 2026-12-10):
// the command is answered here, so the switch skill's prompt never goes to the model.
// switch.py (skills/switch, shared by every profile) finds this Claude by walking up its
// parent processes and ends it; the claude-session wrapper resumes the chat on the target.
const run = (script: string, ...args: string[]) =>
  ['/bin/sh', '-c', `exec python3 "$HOME/.claude/skills/${script}" "$@"`, 'sh', ...args]

export const register: Register = (on) => {
  on('command.run', { command: 'switch' }, async ($, e) => {
    const target = e.args.trim()
    const argv = target ? run('switch/switch.py', target) : run('ai-usage/ai-usage.py', '--weekly-line')
    const r = await $.process.run(argv, { timeoutMs: 60_000 })
    const out = [r.stdout.trim(), r.stderr.trim()].filter(Boolean).join('\n')
    if (r.exitCode !== 0) return { text: `switch failed (exit ${r.exitCode}):\n${out}` }
    return { text: target ? out : `${out}\nType /switch <profile>.` }
  })
}
