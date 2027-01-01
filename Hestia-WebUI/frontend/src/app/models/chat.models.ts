// ── Chat Message ──────────────────────────────────────────────────────────

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  timestamp: Date;
  thinkingSteps?: ThinkingStep[];
  isStreaming?: boolean;
  /** What the assistant is doing before the first word (Oracle `status` frame), cleared when the answer ends. */
  status?: string;
  domain?: string;
  sessionId?: string;
  /** System notices (memory saved, action done…) attached to this answer. */
  notices?: ChatNotice[];
  /** Oracle offline: id of the queued message this placeholder waits for (SPEC oracle-offline). */
  queuedId?: number;
  /** Files sent with this message: the pictures are shown in the bubble (only while this page is open). */
  files?: { name: string; url?: string }[];
  /** hx-icon drawn before a user bubble (paperclip = file, zap = command); never an emoji in the text. */
  icon?: string;
  /** The answer failed: drawn with an alert icon in the danger colour. */
  error?: boolean;
  /** A voice message (voice dossier §7.2): local recording, shown as an audio bubble with its transcript. */
  audio?: { url: string; seconds: number };
  /** The voice message is being transcribed (the text arrives, then it is sent like a typed one). */
  transcribing?: boolean;
  /** What this answer changed, each with its «Undo» (Oracle `changes` frame, Cindy 13). */
  changes?: ChatChange[];
  /** Who started this turn when it was not you typing (routine, module, external AI — Cindy 6). */
  origin?: { kind: string; level: string; label: string };
  /** Oracle's id of this turn: 👍/👎 send it so the vote lands on this answer (training dataset). */
  traceId?: string;
  /** Emoji reaction on this bubble, like any chat (docs/work/2026-11-06-living-hestia F4): on the owner's message it
   *  is Hestia's, on Hestia's message it is the owner's. */
  reaction?: string;
  /** The model that wrote this answer (the chat marks where it changes inside a conversation). */
  model?: string;
}

/** One write of an answer: `undo` runs a tool through Hestia-MCP («Undo»); `done` once undone. */
export interface ChatStep { tool: string; args?: Record<string, unknown>; label: string; done?: boolean; }

export interface ChatChange {
  tool: string;
  title: string;
  detail: string;
  undo: { tool: string; args: Record<string, unknown>; label: string } | null;
  /** One-tap next steps («Remind me on …») and, for a file put away, the other areas («Change place»). */
  more?: ChatStep[];
  places?: ChatStep[];
  done?: boolean;
}

/** Standard Oracle `notice` packet — see Hestia-Shared/hestia-shared.md § Response packets. */
export interface ChatNotice {
  id: string;
  kind: string;                       // memory.saved · action.done · subscription.added · info · error …
  level: 'info' | 'success' | 'warning' | 'error';
  icon: string;                       // hx-icon name
  emoji?: string;
  title: string;
  detail?: string;
  data?: any;
}

// ── Thinking / Chain of Thought — Mistral-style ───────────────────────────

export interface ThinkingStep {
  stepNumber: number;
  type: 'reasoning' | 'tool_call' | 'tool_result';
  content: string;
  tool?: string;
  /** The tool as people call it, in their language. */
  title?: string;
  turn: number;
  metadata?: ThinkingMetadata;
  isExpanded: boolean;
}

export interface ThinkingMetadata {
  ok?: boolean;
  result_count?: number;
  duration_ms?: number;
  /** What was asked to the tool, without the plumbing. */
  asked?: Record<string, string>;
  /** The answer as the model read it (cut): only at the most detailed level. */
  result?: string;
  /** It changed something. */
  writes?: boolean;
  /** What it found, in plain words, with where it lives on the site (Oracle `tool_steps`). */
  shows?: Shows;
}

/** A page of the site: `module` only when it is not the one of the service that answered. */
export interface Place { page: string; params?: Record<string, string>; module?: string; }
export interface Thing { title: string; meta?: string[]; url?: string; tone?: string; image?: string; open?: Place; }
export interface Shows {
  title: string; subtitle?: string; lines?: string[]; items?: Thing[]; count?: number; footer?: string;
  image?: string; images?: string[]; files?: { blob_id: string; name: string; mime: string }[]; open?: Place; service?: string;
}

// ── SignalR / Server Events ───────────────────────────────────────────────

export type ServerEventType =
  | 'steer'
  | 'reaction'
  | 'queued'
  | 'queued_answer'
  | 'token'
  | 'status'
  | 'thinking'
  | 'agent'
  | 'signal'
  | 'question'
  | 'final'
  | 'error'
  | 'needs_input'
  | 'notice'
  | 'resume'
  | 'changes'
  | 'live'
  | 'stream_done';

export interface ServerEvent {
  type: ServerEventType;
  /** steer frame: the browser's id of an «Add now» text and whether the running answer took it. */
  id?: string;
  accepted?: boolean;
  /** agent frame (Oracle operating mode «agents»): module agent at work. */
  agent_id?: string;
  module?: string;
  label?: string;
  task?: string;
  summary?: string;
  ok?: boolean;
  ms?: number;
  text?: string;
  content?: string;
  reply?: string;
  domain?: string;
  session_id?: string;
  action?: string;
  turn?: number;
  tool?: string;
  event?: string;
  question_id?: string;
  header?: string;
  prompt?: string;
  options?: Array<string | { label?: string; value?: string }>;
  /** question: free_text | single_choice | multi_choice | confirm · notice: memory.saved, action.done… */
  kind?: string;
  level?: 'info' | 'success' | 'warning' | 'error';
  icon?: string;
  emoji?: string;
  title?: string;
  detail?: string;
  required?: boolean;
  timeout_sec?: number;
  /** question: choice kinds that also take a free answer («Other…»). */
  allow_other?: boolean;
  missing_fields?: string[];
  data?: any;
  metadata?: ThinkingMetadata;
  /** queued / queued_answer (Oracle offline). */
  queue_id?: number;
  /** queued_answer: every queued message the one answer covers (answered together, v3 C). */
  queue_ids?: number[];
  position?: number;
  message?: string;
  /** changes frame: what the answer changed. */
  items?: ChatChange[];
  /** final: origin of a turn not typed by the owner. */
  origin?: { kind: string; level: string; label: string };
  /** final: Oracle's id of the turn (a vote sends it back: training dataset). */
  trace_id?: string;
  /** final: the answer is only Hestia's reaction (no text bubble). */
  reaction_only?: boolean;
  /** final: the model that answered. */
  model?: string;
  /** live (answer to attach): an answer of this conversation is still being written / was found at all. */
  running?: boolean;
  found?: boolean;
  user_message?: string;
  turn_id?: string;
}

/** Interactive question asked by Oracle mid-stream (answered via SignalR question_answer). */
export interface PendingQuestion {
  questionId: string;
  header: string;
  prompt: string;
  kind: 'free_text' | 'single_choice' | 'multi_choice' | 'confirm';
  options: { label: string; value: string }[];
  required: boolean;
  /** Choice kinds: also accept a free answer («Other…»). */
  allowOther?: boolean;
  expiresAt?: number;
}

// ── WebSocket messages (client → server) ──────────────────────────────────

export interface ClientMessage {
  /** cancel = «Stop» (the only thing that stops an answer) · detach = stop following it here (it goes on and is saved)
   *  · attach = follow again the answer still running in this conversation (reload, reconnect). */
  type: 'chat' | 'cancel' | 'detach' | 'attach' | 'retry' | 'question_answer' | 'steer';
  /** steer («Add now»): the browser's id of the text, given back when the assistant takes it. */
  id?: string;
  message?: string;
  session_id?: string;
  mode?: string;
  model?: string;
  question_id?: string;
  answer?: string;
  /** "Create with the assistant" drawer: page context packet, appended to this turn's client instructions. */
  context?: string;
  /** Live mode «Talk»: the turn is heard and answered aloud (short, speakable). */
  spoken?: boolean;
  /** Who is on screen and what is around: the assistant may give them orders (`mascot.stage` signals). */
  stage?: { who: string[]; places: string[] };
}

// ── Session ───────────────────────────────────────────────────────────────

export interface SessionInfo {
  sessionId: string;
}

// ── Settings ──────────────────────────────────────────────────────────────

export interface SessionSettings {
  tone: string;
  customPrompt: string;
  thinkingDisplay: string;
}

// ── Commands ──────────────────────────────────────────────────────────────

export interface CommandInfo {
  command: string;
  title: string;
  description: string;
  method: string;
  path: string;
  clients: string[];
  responseMode: string;
  group?: string;
}
