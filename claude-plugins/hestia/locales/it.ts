// Italian texts of the «hestia» mod. The code holds English (the key); a missing entry shows the English text.
// `{n}`-style holes are filled by `tr`. `words` = what the owner may type after /hestia in this language.

export const messages: Record<string, string> = {
  'off': 'spenta',
  'tools': 'strumenti',
  'Remember': 'Ricorda',
  'Memory': 'Memoria',
  'Status': 'Stato',
  'Development': 'Sviluppo',
  'Refresh': 'Aggiorna',
  'Hestia · Memory': 'Hestia · Memoria',
  'Hestia · Status': 'Hestia · Stato',
  'Hestia · Development': 'Hestia · Sviluppo',
  'Hestia is not connected': 'Hestia non è collegata',
  'Hestia answered with an error': 'Hestia ha risposto con un errore',
  'Unavailable: {error}': 'Non disponibile: {error}',
  '{up}/{all} services running': '{up}/{all} servizi attivi',
  'all running': 'tutto attivo',
  'Hestia is off: Claude is just Claude again.': 'Hestia spenta: Claude è di nuovo solo Claude.',
  "Hestia's address is missing: set it in /config, section hestia.":
    "Manca l'indirizzo di Hestia: impostalo in /config, sezione hestia.",
  "Hestia's tools are on, Claude's voice.": 'Strumenti di Hestia attivi, voce di Claude.',
  "I'm Hestia. ({tokens} profile tokens, {memories} memories)": 'Sono Hestia. ({tokens} token di profilo, {memories} ricordi)',
  'Hestia does not answer: I stay Claude until she is back.': 'Hestia non risponde: resto Claude finché non torna.',
  'Asking Claude to save the facts of this conversation into Hestia.':
    'Chiedo a Claude di salvare in Hestia i fatti di questa conversazione.',
  'Remembered in Hestia ({n}).': 'Ricordato in Hestia ({n}).',
  'Hestia already knew it.': 'Hestia lo sapeva già.',
  'Not saved: {error}': 'Non salvato: {error}',
  'Hestia is off: switch her on with /hestia on or /hestia tools.':
    'Hestia è spenta: accendila con /hestia on o /hestia strumenti.',
  '{pane} pane open.': 'Pannello {pane} aperto.',
  'Preparing the preview of Claude’s memory: nothing is saved without your ok.':
    'Preparo l’anteprima della memoria di Claude: niente viene salvato senza il tuo ok.',
  'Profile refreshed ({revision}).': 'Profilo aggiornato ({revision}).',
  'Hestia does not answer.': 'Hestia non risponde.',
  'Hestia: {mode}. Commands: {commands}': 'Hestia: {mode}. Comandi: {commands}',
  'Hestia is off in this session: ask to switch her on with /hestia on.':
    'Hestia è spenta in questa sessione: chiedi di accenderla con /hestia on.',
  "Set Hestia's address in /config": "Imposta l'indirizzo di Hestia in /config",
  'Connecting Hestia…': 'Collego Hestia…',
  'Unavailable: Claude carries on alone': 'Non disponibile: Claude continua da solo',
  '{n} jobs queued': '{n} lavori in coda',
  '{n} memories saved here': '{n} ricordi salvati qui',
  'Nothing to show.': 'Niente da mostrare.',
  'Write a fact to remember and press Enter': 'Scrivi un fatto da ricordare e premi Invio',
  'Loading…': 'Carico…',
}

export const words: Record<string, string[]> = {
  tools: ['strumenti'],
  remember: ['ricorda'],
  memory: ['memoria'],
  status: ['stato'],
  development: ['sviluppo'],
  'import-memory': ['importa-memoria'],
  refresh: ['aggiorna'],
}
