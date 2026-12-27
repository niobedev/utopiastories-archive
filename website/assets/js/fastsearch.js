// Instant search over index.json. Exact word matching does the work; Fuse.js is
// only used as a typo-tolerant fallback, because it takes ~0.5s per query here.
const LIMIT = 50;
const MIN_LENGTH = 2;
const DEBOUNCE_MS = 120;

const input = document.getElementById('searchInput');
const list = document.getElementById('searchResults');
const status = document.createElement('p');
status.className = 'search-status';
status.setAttribute('role', 'status');
list.before(status);

let docs = null;
let fuse = null;
let timer;

const normalize = (text) => text.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

function prepare(item) {
    return {
        item,
        title: normalize(String(item.title ?? '')),
        authors: normalize((item.authors ?? []).join(' ')),
        tags: (item.tags ?? []).flat().map((tag) => normalize(String(tag))),
        summary: normalize(item.summary ?? ''),
    };
}

// Weight for text containing the term, higher when it starts a word
function weigh(text, term, wordStart, inside) {
    let at = text.indexOf(term);
    if (at < 0) return 0;
    for (; at >= 0; at = text.indexOf(term, at + 1)) {
        if (at === 0 || !/[\p{L}\p{N}]/u.test(text[at - 1])) return wordStart;
    }
    return inside;
}

function score(doc, query, terms) {
    let total = 0;
    for (const term of terms) {
        const best = Math.max(
            weigh(doc.title, term, 20, 6),
            weigh(doc.authors, term, 16, 4),
            doc.tags.includes(term) ? 12 : doc.tags.some((tag) => tag.startsWith(term)) ? 5 : 0,
            weigh(doc.summary, term, 2, 0),
        );
        if (!best) return 0; // every term has to match somewhere
        total += best;
    }
    if (doc.title === query || doc.authors === query) total += 100;
    else if (doc.title.startsWith(query)) total += 60;
    else if (doc.title.includes(query) || doc.authors.includes(query)) total += 30;
    return total;
}

const byTitle = new Intl.Collator(undefined, { numeric: true });

function search(raw) {
    const query = normalize(raw).replace(/\s+/g, ' ');
    const terms = query.split(' ');
    const hits = [];
    for (const doc of docs) {
        const points = score(doc, query, terms);
        if (points) hits.push({ doc, points });
    }
    if (hits.length) {
        hits.sort((a, b) => b.points - a.points || byTitle.compare(a.doc.title, b.doc.title));
        return { total: hits.length, items: hits.slice(0, LIMIT).map((hit) => hit.doc.item) };
    }
    if (query.length < 4) return { total: 0, items: [] };

    fuse ??= new Fuse(docs, { keys: ['title', 'authors'], threshold: 0.35, ignoreLocation: true });
    const items = fuse.search(query, { limit: LIMIT }).map((result) => result.item.item);
    return { total: items.length, items, fuzzy: true };
}

function renderItem(item) {
    const li = document.createElement('li');
    li.className = 'post-entry';

    const header = document.createElement('header');
    header.className = 'entry-header';
    header.textContent = item.title;

    const meta = document.createElement('div');
    meta.className = 'result-meta';
    meta.textContent = [
        item.part,
        (item.authors ?? []).join(', '),
        item.date,
        (item.tags ?? []).flat().slice(0, 6).join(', '),
    ].filter(Boolean).join(' · ');

    const link = document.createElement('a');
    link.href = item.permalink;
    link.setAttribute('aria-label', `${item.title} ${meta.textContent}`);

    li.append(header, meta, link);
    return li;
}

function update() {
    const query = input.value.trim();
    if (query.length < MIN_LENGTH) {
        list.replaceChildren();
        status.textContent = query ? 'Keep typing…' : '';
        return;
    }
    if (!docs) return; // still loading; update() runs again once the index arrives

    const { total, items, fuzzy } = search(query);
    list.replaceChildren(...items.map(renderItem));
    if (!total) status.textContent = `No stories found for “${query}”.`;
    else if (fuzzy) status.textContent = 'No exact matches. Similar titles and authors:';
    else if (total > LIMIT) status.textContent = `Showing the top ${LIMIT} of ${total.toLocaleString()} stories.`;
    else status.textContent = total === 1 ? '1 story' : `${total} stories`;
}

input.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(update, DEBOUNCE_MS);
});

// Arrow keys move between the input and the results; Escape clears
document.getElementById('searchbox').addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        input.value = '';
        update();
        input.focus();
        return;
    }
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const stops = [input, ...list.querySelectorAll('a')];
    const next = stops[stops.indexOf(document.activeElement) + (e.key === 'ArrowDown' ? 1 : -1)];
    e.preventDefault();
    next?.focus();
});

status.textContent = 'Loading search…';
fetch('../index.json')
    .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
    })
    .then((data) => {
        docs = data.map(prepare);
        update();
    })
    .catch((error) => {
        console.error(error);
        status.textContent = 'Search could not be loaded. Please reload the page.';
    });
