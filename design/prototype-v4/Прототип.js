(() => {
  const get = id => document.getElementById(id);
  const storageKey = 'davolshebnik-v4-demo-v1';
  const empty = () => ({ registrationStarted: false, confirmationStep: false,
    member: false, returnItem: null, choices: {}, requests: [] });
  let state = empty();
  try { state = JSON.parse(sessionStorage.getItem(storageKey)) ?? state; } catch { /* local fallback */ }
  let shown = null;
  let activeItem = null;

  function save() {
    try { sessionStorage.setItem(storageKey, JSON.stringify(state)); } catch { /* keep in this page */ }
    get('count-start').textContent = Number(state.registrationStarted);
    get('count-member').textContent = Number(state.member);
    get('count-quote').textContent = state.requests.length;
  }

  const nav = get('site-nav');
  const menu = get('menu-switch');
  const routeDialog = get('route-dialog');
  function toggleMenu(open, restoreFocus = false) {
    nav.dataset.open = String(open);
    menu.setAttribute('aria-expanded', String(open));
    if (restoreFocus) menu.focus();
  }
  menu.addEventListener('click', () => toggleMenu(nav.dataset.open !== 'true'));
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && nav.dataset.open === 'true' && !routeDialog.open) toggleMenu(false, true);
  });
  document.addEventListener('pointerdown', event => {
    if (nav.dataset.open === 'true' && !routeDialog.open && !event.target.closest('#site-nav, #menu-switch')) {
      toggleMenu(false);
    }
  });
  matchMedia('(max-width:1120px)').addEventListener('change', () => toggleMenu(false));
  nav.querySelector('a').addEventListener('click', () => toggleMenu(false));
  for (const button of nav.querySelectorAll('.nav-pending')) {
    button.addEventListener('click', () => {
      get('route-title').textContent = button.textContent;
      routeDialog.showModal();
    });
  }

  const itemRoute = key => '#item/' + key;
  const validItem = key => Object.hasOwn(productData, key);
  const move = hash => {
    if (location.hash === hash) render();
    else location.hash = hash;
  };

  function startRegistration(key) {
    state.returnItem = validItem(key) ? key : null;
    if (state.member) {
      save();
      move(state.returnItem ? itemRoute(state.returnItem) : '#member');
      return;
    }
    state.registrationStarted = true;
    save();
    move('#signup');
  }

  function showItem(key) {
    activeItem = key;
    const product = productData[key];
    get('item-title').textContent = product.name;
    get('item-details').textContent = product.details;
    get('item-article').hidden = !product.article;
    get('item-article').textContent = product.article ? 'Артикул ' + product.article : '';
    const picture = get('item-picture');
    picture.src = product.image;
    picture.alt = product.alt;
    get('item-fields').replaceChildren(...product.fields.map(([value, caption]) => {
      const label = document.createElement('label');
      const input = document.createElement('input');
      input.type = 'checkbox';
      input.name = 'detail';
      input.value = value;
      input.checked = (state.choices[key] ?? []).includes(value);
      label.append(input, document.createTextNode(caption));
      return label;
    }));
    get('guest-rule').hidden = state.member;
    get('gate').hidden = true;
    get('quote-status').hidden = true;
  }

  function render() {
    let [screen, key] = location.hash.slice(1).split('/');
    if (screen === 'item' && !validItem(key)) screen = 'catalog';
    if (screen === 'signup' && !state.registrationStarted) screen = 'cover';
    if (screen === 'confirm' && !state.confirmationStep) screen = 'cover';
    if (['member', 'idea'].includes(screen) && !state.member) screen = 'cover';
    if (!['cover', 'catalog', 'item', 'signup', 'confirm', 'member', 'idea'].includes(screen)) screen = 'cover';
    for (const section of document.querySelectorAll('main > section')) {
      section.hidden = section.id !== screen && !(section.id === 'wall-section' && screen === 'cover');
    }
    if (screen === 'item') showItem(key);
    if (screen === 'signup') get('signup-back').href = state.returnItem ? itemRoute(state.returnItem) : '#cover';
    if (screen === 'confirm') {
      get('confirmation-status').hidden = !state.member;
      get('confirmation-status').textContent = state.member ? 'Демо-членство подтверждено.' : '';
      get('continue-member').hidden = !state.member;
      get('continue-member').href = state.returnItem ? itemRoute(state.returnItem) : '#member';
      get('continue-member').textContent = state.returnItem ? 'Вернуться к выбранной модели →' : 'Продолжить →';
    }
    toggleMenu(false);
    const route = screen === 'item' ? screen + '/' + key : screen;
    if (route !== shown) {
      shown = route;
      window.scrollTo(0, 0);
      if (location.hash) get(screen + '-title').focus({ preventScroll: true });
    }
    save();
  }

  function addRequest(signature) {
    if (state.requests.includes(signature)) return false;
    state.requests.push(signature);
    save();
    return true;
  }

  get('join').addEventListener('click', () => startRegistration(null));
  get('join-from-item').addEventListener('click', () => startRegistration(activeItem));
  get('registration').addEventListener('submit', event => {
    event.preventDefault();
    if (!state.registrationStarted) return;
    state.confirmationStep = true;
    save();
    move('#confirm');
  });
  get('confirm-demo').addEventListener('click', () => {
    if (!state.confirmationStep) return;
    state.member = true;
    render();
  });
  get('item-fields').addEventListener('change', () => {
    state.choices[activeItem] = Array.from(get('item-fields').querySelectorAll(':checked'), field => field.value);
    get('quote-status').hidden = true;
    save();
  });
  get('quote-form').addEventListener('submit', event => {
    event.preventDefault();
    if (!state.member) {
      get('gate').hidden = false;
      get('join-from-item').focus();
      return;
    }
    const details = state.choices[activeItem] ?? [];
    const added = addRequest(JSON.stringify(['model', activeItem, [...details].sort()]));
    const status = get('quote-status');
    const captions = productData[activeItem].fields.filter(([key]) => details.includes(key)).map(([, label]) => label);
    status.textContent = (added ? 'Демо-запрос учтён. ' : 'Такой демо-запрос уже учтён. ') +
      (captions.length ? 'Детали для уточнения: ' + captions.join(', ') + '. ' : '') + 'Отправки производителю нет.';
    status.hidden = false;
  });
  get('idea-form').addEventListener('submit', event => {
    event.preventDefault();
    if (!state.member) return;
    const text = get('idea-text').value.trim();
    if (!text) return;
    const added = addRequest(JSON.stringify(['idea', text]));
    const status = get('idea-status');
    status.textContent = added ? 'Демо-запрос по вашему замыслу учтён в этой вкладке.' : 'Такой демо-запрос уже учтён.';
    status.hidden = false;
  });

  const frame = get('wall-frame');
  window.addEventListener('message', event => {
    if (event.source !== frame.contentWindow) return;
    if (event.data?.type === 'v4-open-catalog') move('#catalog');
    if (event.data?.type === 'v4-wall-height' && Number.isInteger(event.data.height) &&
      event.data.height >= 400 && event.data.height <= 2400) {
      frame.style.height = event.data.height + 'px';
    }
  });
  window.addEventListener('hashchange', render);
  render();
})();
