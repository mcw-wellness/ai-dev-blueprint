/** What --switch-hint (skills/ai-usage) reports: this profile's 5-hour % and the freshest profile to switch to. */
export type Hint = {
  profile: string
  session: number | null
  /** Set when the account's last ask was refused and `session` is its last known value: e.g. '429, from 10:08'. */
  stale: string | null
  switch_to: string | null
  switch_session: number | null
}

declare module 'claude-code' {
  interface PluginState {
    'switch-local': {
      hint: Hint | null
      /** Why the last --switch-hint run gave no answer (its last error line); null after a good run. */
      problem: string | null
    }
  }
}
