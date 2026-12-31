// On a listing the owner opened: once it is drawn, its page goes to the worker. It clicks, changes and opens nothing.
const DRAWN_MS = 2500;

setTimeout(async () => {
  try {
    await chrome.runtime.sendMessage({ url: location.origin + location.pathname, html: document.documentElement.outerHTML });
  } catch (error) {
    console.warn('Hestia: the page was not handed over', error);
  }
}, DRAWN_MS);
