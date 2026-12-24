# SPEC — Three review rounds before 1.1.0

| | |
|---|---|
| **Version** | 1.6 |
| **Source** | user via external chat |
| **Status** | In progress |

## 1. Today (verified in code)
The review of the same day (`docs/work/2026-12-23-full-review`) fixed more than fifty faults, but it did not keep a list of
what was read, so nobody could say what was left out.

## 2. Goal
Three rounds, each starting from the code as the previous one left it, with a list of what was covered and what was not.

## 3. Scope and design
1. **Reading**: every module, file by file (`COVERAGE.md`).
2. **Contracts and limits**: what a module calls and what the other answers, times and time zones, data, two things at once,
   errors, empty and very long values.
3. **Running**: the whole system switched on, site and Telegram used, installation and update from 1.0.3, things that break.

Every fault gets a regression test where a test can catch it. Changes of design are not made here: they are asked.

## 4. Faults found
Numbered by round in the table; the final report counts them.

| # | Where | Fault | Fix |
|---|---|---|---|
| 1.1 | Argus | A slow start of the computer gave one Forge task per service (24 on the owner's PC) | waits for the start, retires what recovered |
| 1.2 | Argus UI | «1 h 60 min», days in English, module ids in a confirmation | texts through `tr`, rounding |
| 1.3 | Hephaestus | A repair could run twice, and held the lock while it ran | outside the lock, once |
| 1.4 | Hephaestus | Notices of a repair with ids and module names | plain words |
| 1.5 | Hephaestus | Rollback that clashes = error page; automatic one refused = wrong state | 409 with the reason, owner told |
| 1.6 | Hephaestus | Offered an older version as an update | compared with the tag installed |
| 1.7 | Hephaestus | `.env` with a key written twice: the wrong line was changed | the last active line |
| 1.8 | Hephaestus | Tunnel switched off while starting opened the door anyway | generation counter |
| 1.9 | Hephaestus | Forge tools could read `.env.*`; a pattern starting with «-» broke the search | closed, `-e` |
| 1.10 | Hephaestus | A window of Claude kept open after its hours were removed | withdrawn, and it can come back |
| 1.11 | Hub | Names with spaces or `#` cut in the routed address | encoded again |
| 1.12 | Hub | Invalid envelope = 500; a service off slowed everybody's tools | 422, short wait and pause |
| 1.13 | Shared | Big tool answers with nested lists were lost to the model (IndexError) | rewritten shortening |
| 1.14 | Shared | A tool over REST turned every refusal of its module into a 500 | status kept |
| 1.15 | Shared | A cut download counted as complete; a change during an evaluation lost | checked |
| 1.16 | MCP | Token checks stopped the other calls; failures not marked | thread pool, `isError` |
| 1.17 | Atlas | Did not start from its folder; port of Metis; browser closed before the page; address encoded; any scheme opened | see `hestia-atlas.md` |
| 1.18 | Atlas | `atlas_recipe` without a name gave 404 instead of the list | `POST /api/recipes/run` |
| 1.19 | Telegram | The button beside the message box was never set | right call |
| 1.20 | Kairos | «Review» shown for the car inspection | label |
| 1.21 | Every module | Wrong date or enormous number = 500, counted as a fault of the module | `input_errors.accept` |
| 1.22 | Every module | A file that does not exist = 500 | 404 |
| 1.23 | Hercules | A run with a wrong date was saved and then failed; an unknown file = error without a reason | checked before saving |
| 1.24 | Chronos | A paused rule ran at once when switched on again | `resumed_at` |
| 1.25 | Chronos | A one-off run by hand ran again at its time | done |
| 1.26 | Chronos | Taking back the skip of a one-off left it cancelled | back on |
| 1.27 | Chronos | A withdrawn rule never came back; an occurrence moved over 8 days vanished; impossible repetitions saved | fixed, refused |
| 1.28 | Archive | A message taken by a drain that stopped waited for ever | offered again |
| 1.29 | Archive | `DELETE /api/documents/prune` never reached; two drains could win the same message | order, compare-and-set |
| 1.30 | Archive | «Cheapest first» started from the houses without a price; «85 m2» read as 852 | unknown last, first number |
| 1.31 | Archive | Usage per day in UTC; reminders reset at every sync for times without a zone | local day, UTC |
| 1.32 | Hecate | Weather: error page without network, one candidate instead of five, every Japanese or Cyrillic place the same | fixed |
| 1.33 | Hecate | The hour of an event in UTC read as local time; after midnight «today» was yesterday | zone of the place |
| 1.34 | Gates | `check_english` read the packages of a started Atlas | `.venv` left out |
| 1.35 | Chronos, Archive | An event of several days was only on its first days; a whole-day one also on the day after | `ongoing`, midnight to midnight |
| 1.36 | Chronos | «In 2 hours» and «in 30 minutes» for a whole-day event, in the middle of the night | told the day before only |
| 1.37 | Chronos | «Tomorrow» for an event of the same evening; «in 30 minutes» when 10 were left | real distance |
| 1.38 | Chronos | Every day the events that entered the 120-day window were announced as new; also all of them when the calendar was unreachable at the start | `_seen_until` per provider |
| 1.39 | Chronos | The notice of a new event had the month in English and names with `<` broke it | shared format, escaped |
| 1.40 | Chronos | An event asked in chat was missing from the agenda until the next sync, then announced as new | sync at once, known |
| 1.41 | Chronos | The gap proposed for an overlap could end over the next event | rounded while searching |
| 1.42 | Chronos | The weekly message, moved to another day, was about the week almost over | the coming week |
| 1.43 | Chronos | Two changes within 5 seconds: only the first one's week was planned again | every week touched |
| 1.44 | Chronos | The notice before a birthday lost when the computer was off that day | `special_told` |
| 1.45 | Chronos | The mail of a routine lost when the assistant could not answer | tried again by the agenda |
| 1.46 | Chronos | Results of routines after midnight in the recap of the day before; kinds of special days and templates in English | local day, `tr` |
| 1.47 | Archive | Two writes at once could hide a row from the mirror of its module | one writer per store |
| 1.48 | Archive | A backup cut by a stop would have been uploaded as the newest one | written outside «pending» |
| 1.49 | Archive | Restoring an old copy refused when a migration changes the number of rows | compared before |
| 1.50 | Archive | A good copy marked as bad when Google did not answer | not marked |
| 1.51 | Every module | A list read while another request wrote could fail | copy of the rows |
| 1.52 | Telegram, long answers | a line of code over 4000 characters made the splitter loop for ever (thread and memory gone) | the splitter always advances, closes and reopens what is open, never cuts a tag |
| 1.53 | Telegram, actions | the buttons of an old card worked on the action open now: an old «Confirm» confirmed another action | only the buttons of the card of the open action count |
| 1.54 | Telegram, menu and chat settings | «Cancel» left the question open: the next chat message became the new name of the area | going elsewhere closes the question |
| 1.55 | Telegram, results | a result written over the navigation card was deleted at the next menu opened | a result is no longer the navigation card |
| 1.56 | Telegram, waiting notifications | the detail showed the tags of the text and no button for a question or a form | formatted text, question and form |
| 1.57 | Telegram, formatting | `<pre>` lost its opening tag (taken for `<p>`), paragraphs joined, `_` and `*` of addresses, code and «5 * 3 * 2» became italics | exact tag names, code and addresses put aside |
| 1.58 | Telegram, dates | «5 gennaio» written in December was last January; «25:00» became «TNone:00» | the next one; an impossible time is asked again |
| 1.59 | Telegram, Today | «Nothing planned» when the calendar could not be read; «Next» named an event already begun | says it cannot read; what comes next |
| 1.60 | Telegram, import | a file cut short crashed; the import went on without the promised copy of before | said in words; nothing is written without the copy |
| 1.61 | Telegram, threads | two threads for everything: a long answer and an action froze every button | eight |
| 1.62 | Telegram, answers | two taps on a question sent two answers; a card that could not be redrawn lost the answer | taken once, put back when not sent |
| 1.63 | Telegram, chat | texts waiting behind an answer that broke were dropped; «Waiting…» stayed for ever | given back to the chat; the note goes |
| 1.64 | Telegram, many messages | a long list stopped half way when Telegram asked to slow down | waits as long as asked and goes on |
| 1.65 | Telegram, notifications | of a notification in several messages only the last was withdrawn | all of them |
| 1.66 | Telegram, settings | a tone not saved was confirmed as saved | «Not saved, try again» |
| 1.67 | Telegram, menu editor and documents | «Su», «none», «pinned», «verified» not translated; «Keep a document» sent the wrong id; a second area with the same name replaced the first | translated; right id and a list to choose from; its own key |
| 1.68 | Hermes, restart | a notification being delivered when Hermes stopped was never delivered | the retry pass takes it after two minutes |
| 1.69 | Hermes, retry | a notification read on the site rang later on Telegram | only what still asks is retried after being read |
| 1.70 | Hermes, threads | a few spoken notifications or a browser push without a time limit held back every delivery | threads of their own and a limit |
| 1.71 | Hermes, storage away | an event was answered «ok, nobody interested» and lost | 503, the sender knows |
| 1.72 | Hermes, first start | the subscription behind «something needs you» was tried once: a slow first start lost every alert of that kind | tried until it is there |
| 1.73 | Hermes, reminder of what waits | said «Skipped 3 times · since…» of itself | not counted |
| 1.74 | Hermes, answers | a free answer to a choice lost the lines after the first; «Already handled» and «Sent» in English | whole answer; translated |
| 1.75 | Hermes, deliveries page | a filter hid the older pages, a question was not «waiting», `&#x27;` in the texts | fixed, one function reads the texts |
| 1.76 | Hermes, unread count | over 200 notifications read lately pushed the unread ones out of the count | counted apart |
| 1.77 | Athena, thoughts | one unexpected error in a cycle ended the thread: no more thoughts, reflections or messages until a restart | the cycle is guarded, the next one goes on |
| 1.78 | Athena, memory of the night | model away at 3: the facts of that day were never extracted, the day was marked done | the chats missed are tried again while the window is open; same for the reflection of the evening |
| 1.79 | Athena, memory of the night | times compared without zone: the messages of one hour were skipped every day | compared as instants |
| 1.80 | Athena, memory of the night | a fact older than the 30 newest memories was written again at every mention | compared with all of them |
| 1.81 | Athena, clean-ups | «Becomes: …» on the card was not written when one of the two was kept; with the storage away the old ones went and nothing took their place | the new text first, then all the old ones go; not saved is said |
| 1.82 | Athena, clean-ups | ids written as text by the model were ignored, the memory to keep could be removed too, a clean-up refused came back at every review | read both ways, never the kept one, not proposed twice |
| 1.83 | Athena, undo of what was learned | removed a memory the owner had corrected | the correction wins |
| 1.84 | Athena, skills | a skill was deleted in the same night it was created (no «last used» = 999 days), uses were never counted | its age counts, uses are counted |
| 1.85 | Athena, evidence | a proposal stopped by the daily limit lost the days of proof | kept |
| 1.86 | Athena, thoughts | failures were never recorded, so the setting «Urgency boost for failures» did nothing; closed commitments could not be read | recorded; readable until they expire |
| 1.87 | Athena, writes first | storage away at the start: she could write more than the limit of the day | waits until she can read what she wrote |
| 1.88 | Athena, recap | Hermes away at 21:30: the recap of the day was lost | sent again for half an hour |
| 1.89 | Athena, today | «A free day: nothing planned» when the calendar did not answer | says it cannot read it |
| 1.90 | Athena, texts | the area of a reason in English («Expenses: …»), field names in bold not read, a mark out of scale lost the whole audit | translated; read; brought into the scale |
| 1.91 | Hecate, Google | one connection shared by every thread: a mail search during the mail watch could mix or break the two answers | each thread has its own |
| 1.92 | Hecate, start without internet | Google, Gmail and Outlook stayed off until the next restart, and the owner was told to link an account that was linked | tried again every minute; a missing network is never «link again» |
| 1.93 | Hecate, access taken back by Google | the saved access was deleted and nothing said so any more | remembered until linked again, and told |
| 1.94 | Hecate, Hub up later than Hecate | the periodic check of the accounts never started | it starts in any case |
| 1.95 | Hecate, Outlook | access expires after about an hour and was never renewed; repeated events only once; events across the edge of the window lost; HTML in the notes; times shifted when the event had an offset | renewed at the first refusal; calendar view; plain text; time on the event's clock |
| 1.96 | Hecate, calendar times | a time without offset was read as UTC while the event said Europe/Rome | read on the event's clock |
| 1.97 | Hecate, change or delete an event | an event already deleted (410) was an error, an id containing «404» hid real errors, a provider's error was a bare 500 | 404 = not there, 502 = the provider said no |
| 1.98 | Hecate, calendar import | a calendar that did not answer was «0 events, success»; «past days to sync» had no effect; all-day events never marked | error; used; marked |
| 1.99 | Hecate, Gmail search | «from:(x)» lost its bracket, «seen» in a sentence became a filter; accents of old mails lost | kept; capitals only; the mail's own charset |
| 1.100 | Hecate, mail watch | a very long history skipped what was past the last page; state files could be cut by a stop, and a cut one stopped the service from starting | goes on from the last page read; written whole; an unreadable one is started again |
| 1.101 | Hecate, Garmin | a day on which nothing answered was saved as an empty day | an error, and it signs in again |
| 1.102 | Hecate, connections and phone | times shown in UTC; «true»/«1» from the phone's apps not understood; linking Google again said «done» at once | the owner's clock; understood; waits for the new consent |
| 1.103 | Hecate, Gmail push | a stream closed without error was reopened without a pause; new values waited up to 30 minutes | a pause; at once |
| 1.104 | Iris, start | mail that arrived before the rules of the modules were known was taken and given to nobody | offered again until the rules are read |
| 1.105 | Iris, one mail that cannot be stored | deleted meanwhile, or refused by the archive: every later mail waited behind it for ever | left out, the others go on |
| 1.106 | Iris, answers | the answer went to the «From» address also when the sender asks for another one («Reply-To»); writing again after a mail of ours went to ourselves | the right address |
| 1.107 | Iris, conversation | «open the conversation» with its id always said not found (it searched the id in the subjects) | read from the mailbox |
| 1.108 | Iris, new mail | every new mail downloaded up to 200 whole emails for each rule with a search | headers only |
| 1.109 | Iris, page | a new mail while writing an answer changed the open email and the words were lost; the first group could not be closed; one failed search hid the whole mailbox; a revoked access said «I try again by myself» | stays open; closes; the others are shown; «link Google again» |
| 1.110 | Themis, numbers | «1,5» refused, «nan» and «inf» accepted (every later answer broke) or an error 500 | read; refused |
| 1.111 | Themis, approved proposal | closed as approved and announced before being written: a failure left it approved and never applied | written first; if it fails it waits again |
| 1.112 | Themis, undo asked in the chat | «nothing to undo» for every personal choice of the chat (tone, style): it looked only at the system's | looks where the choice lives |
| 1.113 | Themis, log page | names of the settings and modules in English | the owner's language |
| 1.114 | Kairos `save`, `snooze` | «82,50» as an amount, or words where a number goes, ended in an internal error | shared `module_kit.number` |
| 1.115 | Kairos `done` | a deadline of the 31st became of the 28th for ever after February | the original day is kept |
| 1.116 | Kairos `find_amount` | «€ 1.250» in an email was read as 1.25 | thousands in both styles |
| 1.117 | Kairos `daily` | a notice not delivered was marked as told: never said again | marked only when Hermes took it |
| 1.118 | Kairos texts | tip and recurrence in English in notices, calendar and Telegram card | `tr` |
| 1.119 | Hera `contact` | a wrong date was stored and then the whole list of people failed; an older date replaced a newer one | checked, the newest wins |
| 1.120 | Hera `view` | «hear from them every N days» never reminded until a first contact was written | counts from the day it was asked |
| 1.121 | Hera `save` | changing the birthday reset the notice days; the same date added twice; contacts of a deleted person stayed | kept, replaced, deleted |
| 1.122 | Psyche `capture` | a second capture of the evening emptied the note of the first | kept when there is nothing new |
| 1.123 | Apollo `run_next` | ComfyUI closed in the middle of a job: the job was lost with a raw error | back in the queue, 3 tries |
| 1.124 | Lares `listen` | a line that died in silence was never noticed; «connected» stayed true with old states | probe every minute, `lost`, new read |
| 1.125 | Lares `command` | shutters with on/off, locks with toggle/open, thermostats with open: services that do not exist | table of services per kind |
| 1.126 | Lares `home.present` | the signal expired after a day at home without moving | said again every 6 hours |
| 1.127 | Lares undo | «Undo» after a change of temperature switched the heating off | no undo there |
| 1.128 | Calliope blobs | copying a document and deleting the original destroyed the file of the copy | a file goes with its last document |
| 1.129 | Calliope PDF | «č», «ž», Greek and Cyrillic came out as empty squares and the check refused the document | Liberation fonts in the image |
| 1.130 | Calliope download | a title with a letter outside Western Europe gave an internal error | `filename*=UTF-8` |
| 1.131 | Calliope Excel | phone and card numbers lost zeros or digits; «650,00» among the texts to check always failed; two long equal titles could loop for ever | kept as text, compared as numbers, counter |
| 1.132 | Calliope HTML | a paragraph inside a cell made an extra empty column; CSS of a page ended in the text | parser rewritten for cells, hidden tags skipped |
| 1.133 | Shared `coerce` | a number typed on Telegram as «1.250,50» reached the tool as text | `typed_number` |
| 1.134 | Kairos page | after «Done» on a deadline, «Save» wrote the old due day back | the form follows |
| 1.135 | Calliope trash | a thrown folder said «empty» with files inside | counts sent with it |
| 1.136 | Hera page | the relation «Colleague» was written «Link» in English | right text |
| 1.137 | Apollo page | leaving the page while an image was being made kept asking for it for ever | stops with the page |
| 1.138 | Every module | words where a number goes ended in an error 500 | `input_errors.is_bad_number` answers 422 in plain words |
| 1.139 | Every search by name | «???» matched every row and took the first | `search.named` answers nothing when no word is left |
| 1.140 | Demeter meals | editing the text of a meal kept the calories of the old one; the estimate written late covered an edit made meanwhile | the estimate falls with the text and re-reads the meal before saving |
| 1.141 | Demeter goals and supplements | a goal could not be taken away, an unknown moment of the day was kept, the review counted supplements not due | explicit empty = cleared, moment validated, only what was due |
| 1.142 | Aphrodite drawings | a failed first drawing left an empty character behind and said nothing | it is removed and the owner is told why |
| 1.143 | Aphrodite drawings | a character deleted while a pose was being drawn came back half made | the drawing is dropped |
| 1.144 | Aphrodite sheets | a ready sheet was merged with old drawings, a picture of impossible size raised OverflowError | the sheet replaces them, size refused with 422 |
| 1.145 | Aphrodite profile | the built-in name changed with the language, dates could not be removed, colours not touched were not saved | kept, removable, defaults saved |
| 1.146 | Metis nightly review | one turn that could not be judged stopped the review for ever | set aside after three failures |
| 1.147 | Metis ideas | a wrong import wrote them in English | right import |
| 1.148 | Metis dataset | two loads at once lost rows, the filters by score and date were ignored | one lock, filters applied |
| 1.149 | Metis training | a job that failed was marked finished | status from the exit code |
| 1.150 | Plutus statements | a payment notified by the phone was counted again when the statement arrived | the two are linked |
| 1.151 | Plutus statements | an import could not be undone, «yes» without a statement failed | undo, plain answer |
| 1.152 | Plutus amounts | «1.250» typed in the page became 1,25; infinite amounts were accepted | `typed_number`, finite only |
| 1.153 | Plutus mail | a mail not readable for a moment was lost, a day near midnight went to the day before | it stays in line, day in the owner's zone |
| 1.154 | Plutus categories | a name in another alphabet gave an empty key, the owner's rule lost against a built-in one | keys in every alphabet, owner first |
| 1.155 | Plutus links | a movement could be linked to itself or in a circle | refused |
| 1.156 | Plutus recurring | the next charge drifted by days, the budget notice said «exceeded» before it was | same day of the month, exact wording |
| 1.157 | Wardrobe outfits | an outfit with a deleted garment could no longer be edited or archived; deleting one left its photos | «to review» stays editable, photos go |
| 1.158 | Wardrobe marks | the same garments marked twice counted twice, and «undo» took away the older mark | one mark, no undo when already there |
| 1.159 | Wardrobe filters | only the internal keys worked, so words of the owner found nothing | read through the lists |
| 1.160 | Wardrobe photos | a photo of another garment could be removed; «I can't look now» was said as «not recognised» | checked, two answers |
| 1.161 | Wardrobe import | one broken row broke the page of the list | row checked, skipped with a log |
| 1.162 | Wardrobe form | saving lost material percentages, own colours, care and weather not shown | kept |
| 1.163 | Echo listening | when every engine failed the recording was lost | kept, can be tried again |
| 1.164 | Echo listening | with the voiceprint on and Archive away nothing was heard at all | it listens without the check |
| 1.165 | Echo speaking | the text arrived with the end of the stream was never spoken; pieces of code across two sentences were read aloud | cut and spoken, code skipped |
| 1.166 | Echo speaking | an Italian Google voice read English texts and the call failed; the fallback language was always Italian | voice only for its language, owner's language |
| 1.167 | Echo prices | a price written in words stopped every answer by voice | read as zero |
| 1.168 | Echo dictionary | an empty word was accepted, a two-letter name refused | the other way round |
| 1.169 | Echo Piper | the pause between sentences was ignored | applied, zero included |
| 1.170 | Echo voiceprint | a silent or half-second recording became the owner's voice | refused before it is kept |
| 1.171 | Echo set-up | the check of a Wyoming server said yes without asking it | it is really asked |
| 1.172 | WebUI live talk | a lost piece of audio lost the sentence; without a voice the mode stayed on «thinking» | the whole recording is sent at the end; back to listening |
| 1.173 | Hygieia routines | deleting a product made every routine using it impossible to save | its step stays by name |
| 1.174 | Hygieia statistics | a routine made today showed 8% kept: it was judged on twelve weeks before it existed | judged from its first day |
| 1.175 | Hygieia signals | on Monday morning «Routines kept 0% this week, before 90%» | only from Thursday, and only what could already be done |
| 1.176 | Hygieia products | a finished product taken up again kept its end date, so «What works» stopped there | end date cleared |
| 1.177 | Hygieia products | months after opening or years out of range broke every list | refused with 422 |
| 1.178 | Hygieia photo | «50 ml» or one word instead of a list made the reading of the pack fail | read as far as possible |
| 1.179 | Hygieia actives | a pair written by the owner («retinol» + …) never matched, because only the family was compared | both are |
| 1.180 | Hygieia names | every product in another alphabet shared one empty key; «???» found the first product | keys in every alphabet |
| 1.181 | Hygieia log | «saltata» written in words was logged as done, optional steps too when one was skipped, skipping twice counted two | read as said, one skip, no day to come |
| 1.182 | Hygieia tools | days named without a mode were ignored («Monday and Thursday» became once a week) | they are the frequency |
| 1.183 | Hygieia diary | the day told by voice and the nights of the watch were on no page; recordings were left out of the export | shown and exported |
| 1.184 | Hygieia today | a page left open past midnight wrote on the day before; a wait stopped and started again rang early | moves to today, one timer |
| 1.185 | Hygieia texts | «expires in about to end», «expires in 1 days», English words in history and past day | fixed |
| 1.186 | Scout, prices in the emails | the space between thousands also matched a new line | «€ 250.000» followed by «120 m²» on the next line became 250.000.120 €; dots or same-line spaces only |
| 1.187 | Scout, waiting emails | the count of failed tries was cleared after every try | an email the model can never read was sent to it for ever; now left after three tries, as designed |
| 1.188 | Scout, houses not stored | Archive refusing a house was only counted | the email was marked read and the house lost; the email now waits |
| 1.189 | Scout, known houses | when Archive did not answer the list of known houses was empty | every known house was read again by the model and told as new; the emails now wait |
| 1.190 | Scout, Archive down | the page, the search and the cycle answered «no houses» / «no emails» and closed the planned retry | the error is told and another try is planned |
| 1.191 | Scout, listing pages | the handlers changed the stored house in place, then only what differs from it was saved | energy, costs and agency found by a later reading were never stored |
| 1.192 | Scout, Immobiliare pages | heating and the number of the listing were written on a copy that was thrown away | kept |
| 1.193 | Scout, Immobiliare pages | «85.5 m²» read as 855, two amounts side by side joined in one | one reader of numbers and amounts for both portals |
| 1.194 | Scout, idealista pages | «1.667,50 €» read as 50 € | same shared reader |
| 1.195 | Scout, state from an email | the whole house of some minutes before was written back | only the state is written: marks given meanwhile stay |
| 1.196 | Scout, notices | a house whose page is already gone was told as new | no notice |
| 1.197 | Scout, search | sold houses among «Available houses»; typed «200.000» read as 200 € | left out; read as typed |
| 1.198 | Scout, model answer | words or a fence around the JSON made it unreadable | the JSON is taken out |
| 1.199 | Scout, page | search needed the words in the exact order; «New houses» opened with another order; price history without a date showed «Invalid Date»; a marker did not answer the keyboard after a drag | fixed |
| 1.200 | Scout, prices | written the Italian way in every language, «1.5M €» in chat | one writer, the owner's language |
| 1.201 | Scout, map service | a place it does not know was asked again at every round | asked once |
| 1.202 | Hercules progression | new weight rounded to a multiple of the step («+5 kg» gave +7,5) | added to the weight really used |
| 1.203 | Hercules adapt | a light weight cut by 10% rounded to 0 kg; on the live page «too heavy» made it heavier | never below, never zero |
| 1.204 | Hercules adapt | a pain or an equipment word not understood passed in silence | said in the warnings; equipment in every language |
| 1.205 | Hercules check-in | every sync of the watch added a check-in: three syncs = «low energy 3 times» | one row a day, days counted |
| 1.206 | Hercules pain count | today's pain counted twice | days counted |
| 1.207 | Hercules plan | a day override accepted any ten letters as a date | real dates only |
| 1.208 | Hercules sync | one malformed row answered 500 and the phone's outbox stayed stuck for ever | that row is refused, the others go |
| 1.209 | Hercules sync (page) | «Finish» right after a set found a sync running and took the offline way | calls wait for the running exchange |
| 1.210 | Hercules sync (page) | a refused edit stayed on the phone for ever, different from the module | the mirror is downloaded again |
| 1.211 | Hercules sync (page) | after a backup rollback the phone kept its old rows | a cursor going back starts from scratch |
| 1.212 | Hercules live page | «Change exercise» deleted the sets already done | they stay in their own block |
| 1.213 | Hercules live page | weight × duration exercises asked reps | time and weight |
| 1.214 | Hercules week page | «more than last time» never shown (wrong action name) | right name |
| 1.215 | Hercules week widget | always from Monday | follows the personal week start |
| 1.216 | Hercules history page | date field in UTC: a workout after midnight showed the day before | local day |
| 1.217 | Hercules skip | undo of «Skip» deleted the workout moved to that day | it comes back |
| 1.218 | Hercules postpone | moving on a rest day left the workout on its own day too | taken from its day |
| 1.219 | Hercules adaptation | applied again it changed a finished workout | refused |
| 1.220 | Hercules log by words | nothing understood still opened an empty workout; a bad number stopped halfway | read first, then saved |
| 1.221 | Hercules import | Strong files with units in the columns lost every weight, Hevy in pounds too | columns by name, pounds converted |
| 1.222 | Hercules calendar | a workout finished offline or marked done never reached «Workouts», one deleted stayed there | both follow the workout |
| 1.223 | Hercules calendar | two syncs at once could write the same event twice | one at a time |
| 1.224 | Hercules outdoors | a moment not understood cancelled all the proposed ones | refused, nothing changes |
| 1.225 | Hercules outdoors | «Moved» or «Plan» pressed twice made two outings; «Not done» after «Done» kept the outing | once; the outing goes |
| 1.226 | Hercules outdoors | cold, wind or a missing hour were called rain | the real reason, or silence |
| 1.227 | Hercules outdoors | a long outing was checked for two hours only | every hour it lasts |
| 1.228 | Hercules reminder | «at 18:00» compared with the English word: never said in Italian | read from the date |
| 1.229 | Hercules notices | a refusal of the messenger counted as sent | not counted, tried again |
| 1.230 | Hercules goals | a muscle goal in Italian words never moved; label shown in English | words resolved, label in the owner's language |
| 1.231 | Hercules plan edit by chat | removed plans were found, an exercise not there answered «saved», one already there was doubled | fixed |
| 1.232 | Hercules, Hygieia store | archive never read = «nothing», and every call waited 15 s | 503, five seconds between tries |
| 1.233 | Oracle `documents.search` (chat) | searched only the documents of the same conversation: files added from the Documents page or in another chat were never found | every kept document is searched |
| 1.234 | Oracle attachments | a Word or Excel file, or a scanned PDF, given to a model that reads only text was dropped in silence and the model answered as if it had read it | the words of the file go with the question, or the step fails and the next goes on |
| 1.235 | Oracle attachments | «📎 Document saved» also when nothing could be read, with the error message archived as its content | not archived, not announced |
| 1.236 | Oracle, Telegram file types | `.md` files, code, `.m4a` voice memos and CSV files from Windows were refused or read as Excel | one shared list, the name of the file decides when the declared type says too little |
| 1.237 | Oracle `/api/chat/document/json` | the type inside a data address was never used | used when no other type is given |
| 1.238 | Oracle extractor | byte order mark kept, UTF-16 and cp1252 files unreadable, NUL characters made the database refuse the document | decoded and cleaned |
| 1.239 | Oracle Documents page | a file that could not be read stayed «Reading 1 file» for ever | the page says which one was not added |
| 1.240 | Oracle memory | with the store down: «I know nothing about you», and duplicates saved | error said, nothing saved twice |
| 1.241 | Oracle memory | `[CONTROL]` settings and the assistant's own commitments shown and used as things known about the owner | only the owner's memories |
| 1.242 | Oracle memory | facts written in other alphabets were always refused, and never recognised as duplicates | words of every alphabet |
| 1.243 | Oracle user controls | a read that failed overwrote what the owner had set with the defaults; every change left one more row | read first, old rows retired |
| 1.244 | Oracle module map | one failed call to the Hub took away every module's tools for up to two minutes | the last known map stays |
| 1.245 | Oracle records search | module and archive both down = «no records found» | «could not be read» |
| 1.246 | Oracle answer | a stream broken after the tools could end in an empty answer | one plain call, then what was written, then a plain sentence |
| 1.247 | Oracle keys | the Gemini key travelled in the address and could end in the logs | sent in a header |
| 1.248 | Oracle gateway | an unreadable answer of a provider stopped the chain | the next step goes on |
| 1.249 | Oracle models | current Claude, GPT and Qwen models taken as blind, also `openai/gpt-4o` behind an aggregator | families updated, the maker's prefix is ignored |
| 1.250 | Oracle tools | arguments given by a model as a list crashed the turn; the reasoning choice was lost when there were no tools | empty arguments, choice kept |
| 1.251 | Oracle questions | the answer to one of her questions was written in English in the conversation | in the owner's language |
| 1.252 | Oracle conversations | times on UTC in the list; undoing a title did not give back «no title» | owner's clock, title removed |
| 1.253 | Oracle first message | a message beginning with «Nothing…» was thrown away | only NOTHING means silence |
| 1.254 | Oracle handoff | the copy of a file a module refused stayed in the archive for ever | deleted |
| 1.255 | Oracle search everything | store down = «nothing found» | error |
| 1.256 | Oracle pages | «min fa», «/ora» and «No» in Italian for every language, «119,6 s» shown as «1 min 60 s», a new provider or chain with a name already used or not in a-z ignored in silence | translated, rounded, said |
| 1.257 | every module | the ports of the modules accepted scripts of any site (CORS «*»): a page open in the same browser could read and change everything without a password | `hestia_common.web_origin`: only pages of home, 403 for the others, sockets too |
| 1.258 | WebUI server | the door for tools on this PC trusted the address alone; a page on another site could use it | checks where the page comes from (`LocalAccess`) |
| 1.259 | Site, chat | a stop or an answer to a question went to the conversation open at that moment, not to its own | the conversation travels with the message (browser, `ChatHub`) |
| 1.260 | Site, chat | a question whose answer could not be sent was lost; a queued answer landed in the conversation on screen; an answer cut half way lost what was already written | the question comes back with a notice, the queued answer is announced, the text stays |
| 1.261 | Site, chat | the talk did not follow the answer in some browsers and jumped down while reading above | one `FollowScroll` for page, side panel and mascot |
| 1.262 | Site, chat | «Copy» did nothing without https, and nothing said so | a second way to copy, and a notice when neither works |
| 1.263 | Site, answers | a chart with negative values drew outside its frame; an answer block written on more lines was shown as code | drawn from zero, read whole |
| 1.264 | Site, commands | a yes/no field could not be answered «no»; a command that failed looked still running | a choice, a state «failed» |
| 1.265 | Site, talk history | the days asked were cut at midnight UTC | the owner's day |
| 1.266 | Site, voice | the microphone stayed open when the panel was closed while starting | closed as soon as it opens |
| 1.267 | Site, connection | a message written while the connection was coming back failed at once | waits up to 8 seconds |
| 1.268 | Site, dashboards | a choice saved before the old ones were read wiped them; two pages of a module with odd ids were mixed up; a page closed while loading appeared on the next one | not saved until read, compared decoded, late pages dropped |
| 1.269 | Site, files | a picture with transparency became black; a file too big or unreadable vanished without a word | white background, said |
| 1.270 | Site, windows | a second question closed the first without an answer; a menu could not be closed with its own button | the first is settled, the button closes it |
| 1.271 | WebUI server, settings | with the settings service not answering, the owner's instructions looked empty and the next word typed replaced them; a refused save was a bare error 500 | 503, and the box stays closed until they are read; asked again every 10 seconds |
| 1.272 | Site, settings | places typed and not accepted disappeared; «Saving» for ever after an error; «Reset» that failed said nothing | kept until saved, always ended, said |
| 1.273 | Site, export | modules that did not answer were missing from the list without a word; a broken file gave a technical error | named, in plain words |
| 1.274 | Site, sign in | «Invalid token» also when the server was down | two different messages |
| 1.275 | Site, guided setup | a token refused was cleared from its box and had to be typed again; «Saved, but the backup service didn't restart» disappeared at once; the name typed while loading was overwritten | kept, shown, kept |
| 1.276 | Site, connections | the list was rebuilt every minute, closing nothing but reading everything again | only when it changes |
| 1.277 | Site, search everything | «1.250*2» in Italian was 2,5 | thousands and decimals as the language writes them |
| 1.278 | Site, look | «Animations: none» did not stop the characters (they compared with a value that does not exist); with reduced motion of the system the spinning icons blinked at every frame | `none`; one turn and stop |
| 1.279 | Site, look | the line of a new day in the talk was squeezed in one pixel by an old rule with the same name | the old rule removed |
| 1.280 | Site, iPhone | touching a field zoomed the page and left it zoomed | 16 px there |
| 1.281 | Site, notices | a tap on a notice with a page opened long before did nothing | a new page opens |
| 1.282 | Pages of the modules (kit) | «Undo» after marking another day took away today's mark | the day travels with the undo (kit and Home) |
| 1.283 | Pages of the modules (kit) | a price typed «3,5» became 35 in a browser in another language | decimals read as text |
| 1.284 | Pages of the modules (kit) | a choice never made was shown as if the first option were chosen | «Choose…» |
| 1.285 | Pages of the modules (kit) | the ring chart of nothing said 1; numbers in charts always with the point | 0; the owner's language |
| 1.286 | Pages of the modules (kit) | the lists could not be used from the keyboard and the labels were not tied to their fields | both done |
| 1.287 | Connections (kit) | a module that missed one answer lost its cards, and the wait for Google's consent stopped; closed while loading, it asked for ever | the cards stay; stops with the page |
| 1.288 | Iris | a mail without a readable date broke the Email page, and was thrown away and taken again at every turn | dated when first seen |
| 1.289 | Files | a TypeScript file was taken for a video | by its extension, like a CSV |
| 1.290 | Hermes page | technical names of the clients, late answers over newer ones, voice played after leaving | names, guards |
| 1.291 | MCP, AI access | unticking «All tools» without choosing any gave the token every tool | «Choose at least one tool» |
| 1.292 | Athena, what I know | a button pressed on another row threw away the text being corrected | the edit stays open |
| 1.293 | Athena, thoughts and signals | module names, English weeks and priorities; the page kept asking after leaving | people's names, translated, stops |
| 1.294 | Chronos agenda | a rule with its hour in the repetition was moved but went on running at the old hour | the hour follows the new start |
| 1.295 | Chronos agenda | the end and the description of an item could not be removed | empty = remove |
| 1.296 | Chronos standard tasks | one-off repairs and development jobs listed as standard, hours shown 00:00, templates half in English | only repeating rules, hour of the repetition, translated |
| 1.297 | Chronos calendar | a series dragged to another day kept its old weekday, was moved by an hour across the change of the hour, «Undo» restarted a paused one | moved by the clock with its days, state kept |
| 1.298 | Chronos editor and guided creation | closed and lost what was written when saving failed; two presses saved twice; every-first-Monday rules were flattened | closes only when saved, one save, the rule is kept as it is |
| 1.299 | Chronos calendar of the day | an event over more days lost its days when edited; a month that failed was shown as empty | days kept, said with «Try again» |
| 1.300 | Chronos planned things | a refused switch stayed on | goes back and says why |
| 1.301 | Hephaestus diff and text | one invented empty line, path cut on the wrong side, links broken by «_», lists restarted from 1 | fixed |
| 1.302 | `up-all.bat` | since 2026-11-19 it stopped with «cannot find the batch label» both alone and with service names: three sections had been cut out | restored; a new gate checks the labels of every launcher |
| 1.303 | `up-all --build <service>` | stopped the whole of Hestia and brought back only that service | the others keep running |
| 1.304 | Raspberry stack | could not be built: every module needs the shared code, outside its folder | built from the repository; the Hub's data are kept |
| 1.305 | compose of 13 single modules | same | same; a new gate checks what every Dockerfile copies |
| 1.306 | new-service template | a service created with `create-service.bat` did not start (shared code missing), registered once and hid the failure | starts, registers again by itself, writes it in the log; tried |
| 1.307 | installer | run again without options took a Hestia on the latest code back to the older release | a re-run keeps the channel in use |
| 1.308 | release images | building an old tag again made it «latest» | only the newest tag is «latest» |
| 1.309 | Claude band | an address ending with «/» never answered and nobody said why | said at once, with how to write it |
| 1.310 | Claude band | a message at every turn while Hestia is off; a slow pane landed in the next one; development states in English; saved memories miscounted | fixed |
| 1.311 | Claude plugin for developers | refused every file under a folder called `data` of any project | only inside a copy of Hestia |
| 1.312 | `tools/hestia_transfer.py` | a wall of technical text when Hestia is off | one sentence |
| 2.1 | `assistant.service.ts` `serialize()` | what the assistant reads of the page carried the hour of Greenwich next to the time zone of the place | the local hour |
| 2.2 | Athena `consolidator.py` | with the storage away a conversation was closed as «nothing to learn» and never read again | marked as failed, read again |
| 2.3 | Athena `learning.py` | with the storage away the memory page was empty and the clean-up proposed again what had been refused | 502 with a sentence, no proposal |
| 2.4 | Oracle `/api/format`, `/api/embed`, `/api/chat/compact`, `/api/subscriptions/compile` | no model available answered 500, as a fault of Oracle | 503 (504 when its place in line expired) |
| 2.5 | Oracle `run_question_action` | a card whose action failed said «try again» and then «no longer open» | open again until it works |
| 2.6 | Oracle `user_questions.load` | with the storage away a question still open was declared closed | 502, it stays open |
| 2.7 | Oracle `_pending_questions` | answered questions stayed in memory for ever | the last 200 stay |
| 2.8 | Oracle `confirmations.py` | cancelling for good an item of the agenda or a planned activity did not ask, deleting does | `cancel` counts as deleting |
| 2.9 | Oracle `memory_transfer.py` | a label kept the language of the start | translated when read |
| 2.10 | Chronos `routines._ask_oracle` | a routine whose answer broke halfway was «nothing to say» | a failed run, tried again |
| 2.11 | Chronos `routines._deliver` | the result of a routine was lost when Hermes was off | it goes in the recap |
| 2.12 | Chronos `routines.answer` | after «Got it, I'll go on» a failure was never told | told |
| 2.13 | Chronos `special.run_daily` | a birthday whose notice did not leave was marked as told | marked only when it left, the run is tried again |
| 2.14 | Chronos `_slug`, Plutus `catalog.slug`, Hecate weather `_norm` | names in another alphabet became empty: one expense rule for every such merchant, one proposal per day, wrong region of a city | letters of every alphabet |
| 2.15 | Iris `outbox.py` | the text of every email sent or refused stayed for ever in a second copy | cleared when closed |
| 2.16 | Archive `mcp_access_store.mark_used` | calls that arrived together were counted once | counted by the database |
| 2.17 | Archive `llm_usage_store` | one name too long lost the whole batch of the costs | cut |
| 2.18 | Shared `transfer.py`, transfer page, `tools/hestia_transfer.py` | the restore point taken before an import left out every section with pictures (diary, products, photos of the wardrobe): going back after «Replace» lost them | `restore_point`: every record; the files stay in Archive |
| 2.19 | Shared `transfer.py`, Hygieia | an export without photos left out the whole diary and every product, without a word | they leave without their pictures (`optional_files`) |
| 2.20 | Shared `transfer.py` | the names of the sections were shown in English, one even as «alt::Worn» | translated |
| 2.21 | Telegram `handle_file_as_document` | an answer about a file that broke halfway was lost, a typed one was followed again | followed again |
| 2.22 | `command-palette.component.ts` | «Nothing found» also when an area was off or did not answer | the areas missing are named |
| 2.23 | `notifications.service.ts` | «Did not work: [object Object]» | a sentence |
| 2.24 | Chronos `archive_client`, `life_store`, `agenda`, `presence` | with the storage off the calendar, the agenda and the routines answered «nothing planned», and the rules of the modules could be written again over the ones the owner had moved | the read raises `ArchiveDown`: 503 with a sentence; the start tries again |
| 2.25 | Chronos `day_view.day`, Athena `today` | the page «Today» showed a free day when the calendar could not be read | the error reaches the page, which already knew how to say it |
| 2.26 | Hermes `archive_client.get_outbound_events` | with the storage off «no notifications», 0 to read, and a button pressed answered «not found» | `StorageUnavailable`: 503 with a sentence; a new notification goes out all the same |
| 2.27 | Athena `diary`, `recap.history` | the diary said «all quiet» when the notices could not be read; the recaps said none was ever sent | the day says a part is missing; 502 |
| 2.28 | Metis `fetch_feedback`, Oracle `/api/feedback` | «no negative rating» and an empty export when nobody answered | 503 / 502 |
| 2.29 | Echo, Hercules, Hygieia `core/hub.py`, Shared `module_kit.Hub.ok` | an unreachable service was a 500: the module caught only its own `HubError` | `ok` turns it into `HubError(503)` |
| 2.30 | Chronos `_route_hecate`, Hephaestus `hub_own`, Hermes `ui_view` | 500 when the gateway or the Hub does not answer (a new event, the list of calendars, the machines, the deliveries) | 502 with a sentence |
| 2.31 | Argus `/api/argus/status` | with the Hub off «0 of 0, everything works» | 502 |
| 2.32 | Iris `/api/email/messages` | the reason shown to the owner began with the name of a module | only the reason |
| 3.1 | Oracle `agent_loop` | a tool the assistant remembered from the conversation, of an area this message had not opened, was «Unknown tool» | its module opens and the call goes on |
| 3.2 | Telegram, Archive: turn an alert on again | only the alerts already on were offered, so one turned off could never come back; names like «entity.upserted» | the ones off, with the names of their list (`state=off`) |
| 3.3 | Telegram, Athena: close a commitment | the owner had to write its code; the refusal said «try again» | chosen from the list; «no longer open» |
| 3.4 | Hephaestus `container_restart` | a program of the computer (the page reader) was restarted three times as a container that does not exist, then «it does not restart by itself» | refused at once |
| 3.5 | Hephaestus `ClaudeSchedule` | an enormous number of hours stopped the registration of the agenda at every start | a week at most |
| 3.6 | Aphrodite page | «Draw it again» on a pose with no still drawing yet always answered with a refusal | the button shows only once the still pose exists |
| 3.7 | Backup from a terminal | «restore --file» and «decrypt» left a copy of the backup in the container for ever; the opened file, with all the data in clear, was readable by every user of the PC | the copy goes at the end; the opened file belongs to its user only |
| 3.8 | Export and import (Chronos) | appointments and reminders written with no linked calendar were neither exported nor named as missing: lost on a new PC | own section `kept_here` |
| 3.9 | Export and import (Hercules) | runs, swims and the other activities were not in the file | own section `activities` |
| 3.10 | Installers (`install.sh`, `install.ps1`) | with a Hestia running from another folder the check of the ports was skipped: 32 modules were downloaded and then the start stopped on «name already in use» | the check looks at the folder the running one was started from; it asks to stop it and frees the names |
| 3.11 | `up-all` on an installed release | it knew nothing of the ready-made images nor of the project name: a simple restart rebuilt every module on the PC, and in a folder not called Hestia it could not start | it reads both from the running hub |
| 3.12 | `up-all` on a satellite, on a central home, without Telegram | it started every module of the home on the satellite, and Telegram without its token, that restarts for ever | only the modules of the machine's role; Telegram only with its token |
| 3.13 | `up-all.sh --build <name>` | it switched the whole Hestia off to rebuild one module (the Windows one did not) | the others keep running |
| 3.14 | Key files written by the installer | readable by every account of the computer | only by who runs Hestia |
| 3.15 | Installer without a terminal | a raw «/dev/tty: No such device» in the middle of the messages | it asks only when someone can answer |

## 5. Acceptance criteria
- Three rounds done, each with its fixes merged and the automatic checks green.
- `COVERAGE.md` says for every module what was read, what was run and what was not.
