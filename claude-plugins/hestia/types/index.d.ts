// State contract of the «hestia» mod (docs/work/2026-10-30-hestia-in-claude).

export type HestiaMode = 'off' | 'tools' | 'hestia'

/** The band's four buttons: each asks for a confirmation first. */
export type HestiaAction = 'remember' | 'memory' | 'status' | 'development'

/** What a press may be waiting to do: a button, or handing a repair to Claude. */
export type HestiaAsk = HestiaAction | 'fix'

/** How the band speaks: the owner's language code and the name they gave the assistant. */
export type HestiaVoice = { language: string; name: string }

export type HestiaPane = 'memory' | 'status' | 'development' | 'help'

export type HestiaProfile = {
  revision: string
  text: string
  tokens: number
  memories: number
  at: number
}

export type HestiaStatus = {
  online: boolean
  /** Hestia answers, but the owner has not allowed Claude yet: not a fault. */
  needsLogin: boolean
  all: number
  /** Only the parts that do not work. */
  bad: { name: string; state: string; error: string }[]
  queue: number | null
  at: number
}

export type HestiaRow = { title: string; detail: string }

declare module 'claude-code' {
  interface PluginState {
    hestia: {
      mode: HestiaMode | null
      profile: HestiaProfile | null
      status: HestiaStatus | null
      notes: number
      pane: { kind: HestiaPane; rows: HestiaRow[]; error: string; loading?: boolean } | null
      busy: string
      voice: HestiaVoice | null
      asking: { id: HestiaAsk; at: number } | null
    }
  }
}
