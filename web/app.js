const byId = id => document.getElementById(id);
const categories = { all: 'الكل', urgent: 'عاجل', good: 'أخبار سارة', bad: 'أخبار تعيسة', normal: 'أخبار عادية' };
const stamp = new Intl.DateTimeFormat('ar-YE', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Riyadh' });
const numbers = new Intl.NumberFormat('ar-YE');
let items = [], filter = 'all', installPrompt, busy = false;
let pending = new URLSearchParams(location.hash.slice(1)).get('login');
if (pending) history.replaceState(null, '', location.pathname + location.search);
byId('date').textContent = new Intl.DateTimeFormat('ar-YE', { dateStyle: 'full', timeZone: 'Asia/Riyadh' }).format(new Date());

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function externalURL(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}
function articleCard(item, first) {
  const card = element('article', '', 'card');
  card.dataset.category = item.category;
  const imageURL = externalURL(item.image);
  if (imageURL) {
    const frame = element('div', '', 'media');
    const image = element('img');
    image.loading = first ? 'eager' : 'lazy';
    image.alt = '';
    image.referrerPolicy = 'no-referrer';
    image.onerror = () => frame.remove();
    image.src = imageURL;
    frame.append(image);
    card.append(frame);
  }
  const copy = element('div', '', 'copy');
  const meta = element('div', '', 'meta');
  meta.append(element('span', categories[item.category] || 'بانتظار التصنيف', 'tag'));
  if (item.urgent) meta.append(element('b', 'عاجل', 'urgent'));
  const date = new Date(item.date * 1000);
  const time = element('time', stamp.format(date));
  time.dateTime = date.toISOString();
  meta.append(time);
  copy.append(meta, element('h3', item.title), element('p', item.summary));
  const refs = element('div', '', 'refs');
  for (const source of item.sources) {
    const url = externalURL(source.url);
    if (!url) continue;
    const link = element('a', source.name, 'source');
    link.href = url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    refs.append(link);
  }
  if (refs.children.length) copy.append(refs);
  card.append(copy);
  return card;
}
function render() {
  const visible = items.filter(n => filter === 'all' || (filter === 'urgent' ? n.urgent : n.category === filter));
  byId('grid').replaceChildren(...visible.map((n, i) => articleCard(n, i === 0)));
  byId('empty').hidden = visible.length > 0;
  byId('count').textContent = '(' + numbers.format(visible.length) + ')';
  for (const button of byId('filters').children) button.setAttribute('aria-pressed', button.dataset.key === filter);
}
for (const [key, label] of Object.entries(categories)) {
  const button = element('button', label);
  button.dataset.key = key;
  button.onclick = () => { filter = key; render(); };
  byId('filters').append(button);
}
function notice(title, message, login = false) {
  byId('noticeTitle').textContent = title;
  byId('noticeText').textContent = message;
  byId('notice').hidden = false;
  byId('loginForm').hidden = !login;
  byId('reader').hidden = true;
}
async function refresh() {
  if (busy) return;
  busy = true;
  byId('refresh').disabled = true;
  byId('loginForm').querySelector('button').disabled = true;
  try {
    let expired = false;
    if (pending) {
      const result = await fetch('/api/login', { method: 'POST', body: pending });
      if (!result.ok && ![400,401].includes(result.status)) throw Error();
      expired = !result.ok;
      pending = null;
      byId('loginLink').value = '';
    }
    // A used link can still open a reader whose session is valid.
    const response = await fetch('/api/news', { cache: 'no-store' });
    if (response.status === 401) {
      notice(expired ? 'رابط الدخول غير صالح' : 'افتح نشرتك الخاصة',
        expired ? 'انتهت صلاحية الرابط أو استُخدم من قبل. أرسل /web للبوت وافتح الرابط الجديد خلال خمس دقائق.'
                : 'أرسل /web في محادثتك الخاصة مع البوت، ثم افتح رابط مِرقاب أو الصقه هنا.', true);
      byId('refresh').hidden = true;
      return;
    }
    if (!response.ok) throw Error();
    items = await response.json();
    render();
    byId('reader').hidden = false;
    byId('notice').hidden = true;
    byId('refresh').hidden = false;
  } catch {
    notice('تعذّر الاتصال بالنشرة', 'تحقق من الاتصال واضغط «تحديث النشرة» لإعادة المحاولة.');
    byId('refresh').hidden = false;
  } finally {
    busy = false;
    byId('refresh').disabled = false;
    byId('loginForm').querySelector('button').disabled = false;
  }
}
byId('loginForm').onsubmit = event => {
  event.preventDefault();
  try {
    const url = new URL(byId('loginLink').value.trim());
    const token = new URLSearchParams(url.hash.slice(1)).get('login');
    if (url.origin !== location.origin || !/^[A-Za-z0-9_-]{43}$/.test(token || '')) throw Error();
    pending = token;
    refresh();
  } catch {
    notice('تحقّق من الرابط', 'الصق رابط الدخول الكامل الذي أرسله البوت لهذا الموقع.', true);
    byId('loginLink').focus();
  }
};
byId('refresh').onclick = refresh;
refresh();
window.addEventListener('beforeinstallprompt', event => {
  event.preventDefault();
  installPrompt = event;
  byId('install').hidden = false;
});
byId('install').onclick = async () => {
  if (installPrompt) await installPrompt.prompt();
  installPrompt = null;
  byId('install').hidden = true;
};
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
