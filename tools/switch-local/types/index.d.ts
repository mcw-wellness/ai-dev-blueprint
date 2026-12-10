/** What --switch-hint (skills/ai-usage) reports: this profile's 5-hour % and the freshest profile to switch to. */
export type Hint = {
  profile: string
  session: number | null
  switch_to: string | null
  switch_session: number | null
}

declare module 'claude-code' {
  interface PluginState {
    'switch-local': {
      hint: Hint | null
    }
  }
}
