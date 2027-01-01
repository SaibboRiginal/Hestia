// On a listing the owner opened: once it is drawn, the listing's own parts go to the worker, never the whole page: the
// rest may hold the owner's name, email or session. It clicks, changes and opens nothing.
const DRAWN_MS = 2500;
const LISTING = /^\/(?:[a-z]{2}\/)?(?:annunci|immobile)\/(?:p-)?\d+(?:\/|$)/;

// What Scout reads of each site (Hestia-Scout/app/worker/sites): a part it learns to read is added here too.
const HEAD = ['meta[property^="og:"]', 'meta[name="description"]'];
const PARTS = {
  'www.idealista.it': [...HEAD, 'script[type="application/ld+json"]', '.main-info__title-main', '.main-info__title-minor', 'strong.price',
    '.info-data-price', '.price-feature', '.info-features', '.details-property_features', 'p.time-since-last-modification', '#stats p.stats-text',
    '#mapWrapper .header-map-list', '.txt-ref', 'p.advertiser-name', 'div.adCommentsLanguage', 'div.comment'],
  'www.immobiliare.it': [...HEAD, "h1[class*='Title_title']", "div[class*='Price_price']", "button[class*='BlockTitle_link']",
    "div[class*='MainFeatures_item']", "dl[class*='FeaturesGrid_list']", "ul[class*='Energy_wrapper']", "div[class*='LastUpdate_wrapper']",
    "p[class*='Heading_reference']", "p[class*='Manager_text']", "div[class*='Referent_referent'] p", "span[id='caratteristiche']",
    "div[class*='SurfaceElement_element']", "div[class*='FeaturesBadges_badges']", "div[class*='ReadAll_readAll']", "section[id='descrizione']"],
};
// The same marks of a check as Atlas (Hestia-Atlas/app/fetcher.py).
const CHECK = /captcha-delivery|ddblock|datadome|why_captcha|\/captcha\//i;
const NEVER = 'form, input, textarea, select, iframe, style, noscript, script:not([type="application/ld+json"])';
const ATTRIBUTES = ['id', 'class', 'type', 'property', 'name', 'content', 'itemprop'];
const HOUSE = ['id', 'title', 'price', 'properties', 'advertiser', 'reference', 'contract', 'typology'];

function bare(node, to) {
  const copy = to.createElement(node.localName);
  for (const name of ATTRIBUTES) if (node.hasAttribute(name)) copy.setAttribute(name, node.getAttribute(name));
  return copy;
}

/** The node with all it says (`whole`), or only the way down to the parts wanted; null when it holds none. */
function kept(node, wanted, to, whole = false) {
  if (node.nodeType === Node.TEXT_NODE) return whole ? to.createTextNode(node.data) : null;
  if (node.nodeType !== Node.ELEMENT_NODE || node.matches(NEVER)) return null;
  const all = whole || node.matches(wanted);
  if (!all && !node.querySelector(wanted)) return null;
  const copy = bare(node, to);
  for (const child of node.childNodes) {
    const part = kept(child, wanted, to, all);
    if (part) copy.append(part);
  }
  return copy;
}

/** Of the page's own data, the house only. */
function houseData(path) {
  try {
    const house = JSON.parse(document.getElementById('__NEXT_DATA__').textContent).props.pageProps.detailData.realEstate;
    if (!path.split('/').some((part) => part === String(house.id) || part === `p-${house.id}`)) return '';     // another listing's data
    const realEstate = Object.fromEntries(HOUSE.filter((key) => key in house).map((key) => [key, house[key]]));
    return JSON.stringify({ props: { pageProps: { detailData: { realEstate } } } });
  } catch {
    return '';                       // the other site, or a page without them: the drawn parts are enough
  }
}

/** Of the script with the gallery, the addresses of photos and floor plans only. */
function gallery() {
  const script = [...document.scripts].find((s) => s.textContent.includes('fullScreenGalleryPics'));
  const pics = [];
  for (const item of script ? script.textContent.split('fullScreenGalleryPics').slice(1).join('').split('},{') : []) {
    const address = /imageDataService:\s*"(https:\/\/[^"]+)"/.exec(item);
    if (address) pics.push(`{imageDataService:"${address[1]}",isPlan:${/"?isPlan"?:\s*true/.test(item)}}`);
  }
  return pics.length ? `fullScreenGalleryPics:[${pics.join(',')}]` : '';
}

function listing(path) {
  const page = document.implementation.createHTMLDocument('');
  const wanted = PARTS[location.hostname].join(', ');
  for (const part of ['head', 'body']) {
    const copy = kept(document[part], wanted, page);
    if (copy) page[part].append(...copy.childNodes);
  }
  for (const [id, text] of [['__NEXT_DATA__', houseData(path)], ['gallery', gallery()]]) {
    if (!text) continue;
    const script = page.createElement('script');
    script.id = id;
    script.type = 'text/plain';       // words to read, never to run
    script.textContent = text;
    page.body.append(script);
  }
  return page.body.childNodes.length ? page.documentElement.outerHTML : '';
}

const opened = location.pathname;

setTimeout(async () => {
  try {
    if (location.pathname !== opened || !LISTING.test(opened)) return;        // the site went to another page meanwhile
    const answer = performance.getEntriesByType('navigation')[0];
    const status = answer && new URL(answer.name).pathname === opened ? answer.responseStatus : 0;       // of this listing, not of the page before
    if (status === 404 || status === 410) {       // the site says that this listing is gone: nothing of the page is needed
      if (CHECK.test(document.documentElement.outerHTML)) return;       // the site is asking the owner something: it says nothing of the listing
      await chrome.runtime.sendMessage({ url: location.origin + opened, status });
      return;
    }
    const html = listing(opened);
    if (html) await chrome.runtime.sendMessage({ url: location.origin + opened, html });
  } catch (error) {
    console.warn('Hestia: the listing was not handed over', error);
  }
}, DRAWN_MS);
