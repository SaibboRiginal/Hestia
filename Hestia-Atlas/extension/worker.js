// Hands the page to Atlas on this same computer, the only address this extension may call. The mark on the icon says how
// it went: a tick = Hestia has it, «!» = Atlas is off or did not take it (the title says why).
const ATLAS = 'http://127.0.0.1:19030/api/fetch/opened';

async function mark(tabId, text, title) {
  try {
    await chrome.action.setBadgeText({ tabId, text });
    await chrome.action.setTitle({ tabId, title });
  } catch {
    // the tab was closed meanwhile
  }
}

async function handOver(page, tabId) {
  try {
    const answer = await fetch(ATLAS, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(page), signal: AbortSignal.timeout(25000),
    });
    const { status } = answer.ok ? await answer.json() : { status: `error ${answer.status}` };
    await mark(tabId, status === 'started' ? '\u2713' : status === 'check' ? '' : '!', status === 'started' ? 'Hestia: OK' : `Hestia: ${status}`);
  } catch {
    await mark(tabId, '!', 'Hestia: Atlas is off on this computer');
  }
}

chrome.runtime.onMessage.addListener((page, sender, done) => {
  (async () => {
    await handOver(page, sender.tab.id);
    done();
  })();
  return true;      // the worker stays awake until the page is handed over
});
