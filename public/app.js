let offset = 0;
const $ = (id) => document.getElementById(id);

async function api(path, options = {}) {
  const res = await fetch(path, { credentials: 'same-origin', ...options });
  if (res.status === 204) return null;
  const data = await res.json();
  if (!res.ok) throw new Error(data.message || 'Request failed');
  return data;
}

function addFeedItem(item) {
  const box = document.createElement('div');
  box.className = 'item';
  const meta = document.createElement('div');
  meta.className = 'meta';
  meta.textContent = `${item.sender_name} → ${item.recipient_name} · ${item.created_at}`;
  const msg = document.createElement('p');
  msg.className = 'msg';
  msg.textContent = item.message; // textContent prevents XSS
  box.append(meta, msg);
  $('feed').append(box);
}

async function loadFeed(reset = true) {
  if (reset) { offset = 0; $('feed').replaceChildren(); }
  const data = await api(`/api/kudos?limit=20&offset=${offset}`);
  data.items.forEach(addFeedItem);
  offset += data.items.length;
  $('load-more').hidden = !data.has_more;
}

async function loadUsers() {
  const data = await api('/api/users');
  const sel = $('recipient');
  sel.replaceChildren();
  data.users.forEach((u) => {
    const opt = document.createElement('option');
    opt.value = u.id;
    opt.textContent = u.display_name;
    sel.append(opt);
  });
}

$('login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  try {
    await api('/api/auth/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: $('email').value, password: $('password').value }),
    });
    $('login-panel').hidden = true;
    $('app').hidden = false;
    $('logout').hidden = false;
    await Promise.all([loadUsers(), loadFeed()]);
  } catch (err) { $('compose-status').textContent = err.message; }
});

$('message').addEventListener('input', () => {
  $('counter').textContent = `${$('message').value.length} / 500`;
});

$('composer').addEventListener('submit', async (e) => {
  e.preventDefault();
  $('compose-status').textContent = '';
  try {
    await api('/api/kudos', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ recipient_id: Number($('recipient').value), message: $('message').value }),
    });
    $('message').value = '';
    $('counter').textContent = '0 / 500';
    await loadFeed();
  } catch (err) { $('compose-status').textContent = err.message; }
});

$('load-more').addEventListener('click', () => loadFeed(false));
$('logout').addEventListener('click', async () => {
  await api('/api/auth/logout', { method: 'POST' });
  $('app').hidden = true; $('login-panel').hidden = false; $('logout').hidden = true;
});
