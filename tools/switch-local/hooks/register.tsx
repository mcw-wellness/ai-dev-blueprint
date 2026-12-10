import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Hint } from '../types'

// /switch <profile> must work when this profile's usage limit is reached (Almir 2026-12-10):
// the command is answered here, so the switch skill's prompt never goes to the model.
// switch.py (skills/switch, shared by every profile) finds this Claude by walking up its
// parent processes and ends it; the claude-session wrapper resumes the chat on the target.
const run = (script: string, ...args: string[]) =>
  ['/bin/sh', '-c', `exec python3 "$HOME/.claude/skills/${script}" "$@"`, 'sh', ...args]

// The 5-hour use of this profile in the status line, and from 90% a red button above the prompt that switches to
// the freshest profile of the same company (Almir 2026-12-10: "at 90% it should be a red button with percentage in
// red and click should switch to the freshest one").
const RED_AT = 90
const EVERY_MS = 2 * 60_000
const hint = atom({ plugin: 'switch-local', key: 'hint' } as const, null)

async function refresh($: EngineInterface) {
  const r = await $.process.run(run('ai-usage/ai-usage.py', '--switch-hint'), { timeoutMs: 30_000 })
  if (r.exitCode !== 0) {
    $.ui.status(`5h ? (${r.stderr.trim().split('\n').pop() ?? 'ai-usage failed'})`)
    return
  }
  const h: Hint = JSON.parse(r.stdout)
  await update($, hint, () => h)
  $.ui.status(h.session === null ? '5h ?' : `5h ${Math.round(h.session)}%`)
}

async function switchTo($: EngineInterface, target: string) {
  const r = await $.process.run(run('switch/switch.py', target), { timeoutMs: 60_000 })
  const out = [r.stdout.trim(), r.stderr.trim()].filter(Boolean).join('\n')
  $.ui.toast(r.exitCode === 0 ? out : `switch failed (exit ${r.exitCode}): ${out}`)
}

export const register: Register = (on) => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    await refresh($)
    $.clock.every(EVERY_MS, () => refresh($))
    return result
  })

  on('turn.complete', async ($, e, next) => {
    const result = await next(e)
    await refresh($)
    return result
  })

  on('command.run', { command: 'switch' }, async ($, e) => {
    const target = e.args.trim()
    const argv = target ? run('switch/switch.py', target) : run('ai-usage/ai-usage.py', '--weekly-line')
    const r = await $.process.run(argv, { timeoutMs: 60_000 })
    const out = [r.stdout.trim(), r.stderr.trim()].filter(Boolean).join('\n')
    if (r.exitCode !== 0) return { text: `switch failed (exit ${r.exitCode}):\n${out}` }
    return { text: target ? out : `${out}\nType /switch <profile>.` }
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const h = await read($, hint)
    if (e.props.hasSurvey || !h || h.session === null || h.session < RED_AT) return next(e)
    const { Box, Button, Text } = $.ui.resolve(e)
    const pct = `${Math.round(h.session)}%`
    if (!h.switch_to) {
      return (
        <Box>
          <Text color="red" bold>5h {pct} used on {h.profile}</Text>
          <Text dimColor> · no fresher profile in this company</Text>
        </Box>
      )
    }
    const target = h.switch_to
    return (
      <Box>
        <Button key="switch-freshest" onPress={() => switchTo($, target)}>
          <Text color="red" bold>5h {pct}</Text>
          <Text color="red"> · switch to {target} ({Math.round(h.switch_session ?? 0)}%)</Text>
        </Button>
      </Box>
    )
  })
}
