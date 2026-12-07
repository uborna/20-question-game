(() => {
  'use strict';

  const T = {
    fa: {
      title: 'بیست سؤال',
      lead: 'یک کلمه در ذهن من است. با ۲۰ سؤال بله/خیر پیدایش کن.',
      pick_category: 'موضوع',
      start: 'شروع بازی',
      kicker: 'بازی حدس کلمه',
      theme_dark: 'تیره', theme_light: 'روشن',
      how1: 'من یک کلمه را مخفی در ذهنم نگه می‌دارم.',
      how2: 'سؤال بله/خیر بپرس؛ هر سؤال یک نوبت از ۲۰ نوبت است.',
      how3: 'هر وقت مطمئن شدی، کلمه را حدس بزن!',
      empty_title: 'از یکی از این‌ها شروع کن یا سؤال خودت را بنویس:',
      hint_auto: 'سؤال یا حدس؛ خودم تشخیص می‌دهم',
      cat_any: 'هر چیزی', cat_animal: 'حیوان', cat_object: 'شیء', cat_food: 'غذا', cat_place: 'مکان', cat_nature: 'طبیعت',
      remaining: '{n} نوبت مانده',
      hint_cat: 'موضوع: {c}',
      ask_ph: 'سؤال یا حدست را بنویس…',
      guess_ph: 'کلمه را بنویس…',
      ask_btn: 'بپرس',
      guess_btn: 'حدس می‌زنم',
      mode_to_guess: 'کلمه را می‌دانم',
      mode_to_ask: 'برگرد به سؤال',
      give_up: 'تسلیم',
      last_guess: 'نوبت‌ها تمام شد. حدس نهایی‌ات را بزن.',
      yes: 'بله', no: 'نه', invalid: 'سؤال بله/خیر نیست', wrong: 'نادرست', guess_label: 'حدس: {t}',
      won: 'درست حدس زدی!', lost: 'این بار نشد. کلمه این بود:', gave_up: 'کلمه این بود:',
      play_again: 'بازی تازه',
      dup: 'این سؤال را قبلاً پرسیده بودی؛ از نوبت‌ها کم نشد.',
      wrong_toast: 'نه، این نیست.',
      mic: 'ضبط صدا', mic_stop: 'پایان ضبط', transcribing: 'در حال تبدیل صدا به متن…',
      mic_denied: 'دسترسی به میکروفون ممکن نیست.', no_speech: 'صدایی شنیده نشد.',
      ai_unavailable: 'هوش مصنوعی موقتاً در دسترس نیست. کمی بعد دوباره تلاش کن.',
      network: 'ارتباط با سرور برقرار نشد.',
      lang_btn: 'English',
    },
    en: {
      title: '20 Questions',
      lead: 'I am thinking of a word. Find it in 20 yes/no questions.',
      pick_category: 'Category',
      start: 'Start game',
      kicker: 'A word-guessing game',
      theme_dark: 'Dark', theme_light: 'Light',
      how1: 'I keep a secret word in mind.',
      how2: 'Ask yes/no questions; each one costs one of your 20 turns.',
      how3: 'When you feel sure, guess the word!',
      empty_title: 'Start with one of these, or write your own:',
      hint_auto: 'Question or guess, I tell which',
      cat_any: 'Anything', cat_animal: 'Animal', cat_object: 'Object', cat_food: 'Food', cat_place: 'Place', cat_nature: 'Nature',
      remaining: '{n} turns left',
      hint_cat: 'Category: {c}',
      ask_ph: 'Ask or guess…',
      guess_ph: 'Type the word…',
      ask_btn: 'Ask',
      guess_btn: 'Guess',
      mode_to_guess: 'I know the word',
      mode_to_ask: 'Back to questions',
      give_up: 'Give up',
      last_guess: 'No turns left. Make your final guess.',
      yes: 'Yes', no: 'No', invalid: 'Not a yes/no question', wrong: 'Wrong', guess_label: 'Guess: {t}',
      won: 'You got it!', lost: 'Not this time. The word was:', gave_up: 'The word was:',
      play_again: 'New game',
      dup: 'You already asked that, so it was free.',
      wrong_toast: 'Nope, that is not it.',
      mic: 'Record voice', mic_stop: 'Stop recording', transcribing: 'Turning your voice into text…',
      mic_denied: 'Microphone access is not available.', no_speech: 'No speech detected.',
      ai_unavailable: 'The AI is temporarily unavailable. Please try again shortly.',
      network: 'Could not reach the server.',
      lang_btn: 'فارسی',
    },
  };
  const CATEGORIES = ['any', 'animal', 'object', 'food', 'place', 'nature'];
  const API_BASE_URL = (window.GAME_API_BASE_URL || '').replace(/\/+$/, '');
  const SUGGESTIONS = {
    fa: ['آیا جاندار است؟', 'آیا می‌شود آن را در دست گرفت؟', 'آیا در خانه پیدا می‌شود؟', 'آیا از آن می‌توان خورد؟', 'آیا بزرگ‌تر از یک انسان است؟'],
    en: ['Is it alive?', 'Can you hold it in your hand?', 'Is it found in a house?', 'Can you eat it?', 'Is it bigger than a person?'],
  };
  const MAX_RECORD_MS = 15000;

  const $ = (sel) => document.querySelector(sel);
  const state = {
    lang: localStorage.getItem('tq_lang') || 'fa',
    category: 'any',
    game: null,
    mode: 'ask',
    busy: false,
    pending: null, // question being answered right now
    recorder: null,
  };

  const t = (key, vars = {}) =>
    (T[state.lang][key] ?? key).replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? '');
  const num = (n) => new Intl.NumberFormat(state.lang === 'fa' ? 'fa-IR' : 'en-US').format(n);

  // ---- helpers ---------------------------------------------------------
  async function api(path, options = {}) {
    let res;
    try {
      res = await fetch(`${API_BASE_URL}${path}`, options);
    } catch {
      throw Object.assign(new Error(t('network')), { code: 'network' });
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.message || t('network')), { code: data.error, status: res.status });
    return data;
  }
  const post = (path, body) =>
    api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });

  function errorText(err) {
    if (err.code === 'ai_unavailable') return t('ai_unavailable');
    if (err.code === 'network') return t('network');
    return err.message;
  }

  let toastTimer;
  function toast(message) {
    const el = $('#toast');
    el.textContent = message;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 3500);
  }

  // ---- language --------------------------------------------------------
  function applyLanguage() {
    document.documentElement.lang = state.lang;
    document.documentElement.dir = state.lang === 'fa' ? 'rtl' : 'ltr';
    document.title = t('title');
    document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
    $('#langBtn').textContent = t('lang_btn');
    $('#themeBtn').textContent = t(document.documentElement.dataset.theme === 'light' ? 'theme_dark' : 'theme_light');
    $('#micBtn').setAttribute('aria-label', t('mic'));
    $('#micBtn').title = t('mic');
    renderChips();
    render();
  }

  function renderChips() {
    const box = $('#chips');
    box.replaceChildren();
    for (const c of CATEGORIES) {
      const label = document.createElement('label');
      label.className = 'chip';
      const input = Object.assign(document.createElement('input'), {
        type: 'radio', name: 'category', value: c, checked: c === state.category,
      });
      input.addEventListener('change', () => { state.category = c; });
      const span = document.createElement('span');
      span.textContent = t('cat_' + c);
      label.append(input, span);
      box.append(label);
    }
  }

  // ---- rendering -------------------------------------------------------
  function turnRow(turn, index) {
    const li = document.createElement('li');
    li.className = 'turn' + (turn.kind === 'guess' ? ' guess' : '');
    const q = document.createElement('p');
    q.className = 'bubble';
    const n = Object.assign(document.createElement('span'), { className: 'num', textContent: num(index + 1) });
    q.append(n, document.createTextNode(turn.kind === 'guess' ? t('guess_label', { t: turn.text }) : turn.text));
    const badge = document.createElement('span');
    const key = turn.answer === 'correct' ? 'yes' : turn.answer;
    badge.className = 'badge ' + (turn.answer === 'correct' ? 'yes' : turn.answer);
    const icon = '';
    badge.textContent = icon + (turn.answer === 'invalid' && turn.note ? turn.note : t(key));
    li.append(q, badge);
    return li;
  }

  function render() {
    const g = state.game;
    $('#start').hidden = !!g;
    if (!g) $('#bignum').textContent = num(20);
    $('#play').hidden = !g;
    if (!g) return;

    // lanterns: one per counted turn, in order
    const counted = g.turns.filter((x) => x.counted);
    const lanterns = $('#lanterns');
    lanterns.replaceChildren();
    for (let i = 0; i < g.max_questions; i++) {
      const li = document.createElement('li');
      const turn = counted[i];
      if (turn) li.className = turn.kind === 'guess' ? 'wrong' : turn.answer;
      lanterns.append(li);
    }
    $('#remaining').textContent = t('remaining', { n: num(g.remaining) });
    $('#bignum').textContent = num(g.remaining);
    const pill = $('#catPill');
    pill.hidden = !T[state.lang]['cat_' + g.hint_category];
    pill.textContent = t('hint_cat', { c: t('cat_' + g.hint_category) });

    // conversation
    const log = $('#log');
    log.replaceChildren(...g.turns.map((x, i) => turnRow(x, i)));
    if (state.pending) {
      const li = document.createElement('li');
      li.className = 'turn';
      const q = Object.assign(document.createElement('p'), { className: 'bubble', textContent: state.pending });
      const b = Object.assign(document.createElement('span'), { className: 'badge pending' });
      b.innerHTML = '<span class="dots"><i></i><i></i><i></i></span>';
      li.append(q, b);
      log.append(li);
    }
    renderSuggestions(g);
    requestAnimationFrame(() => log.scrollTo({ top: log.scrollHeight, behavior: 'smooth' }));

    // finished?
    const over = g.status !== 'active';
    $('#composer').hidden = over;
    $('#result').hidden = !over;
    if (over) {
      $('#resultTitle').textContent = t(g.status);
      $('#resultWord').textContent = g.secret;
      $('#result').classList.toggle('won', g.status === 'won');
            $('#empty').hidden = true;
      return;
    }

    // composer: one box, the server decides question vs guess
    $('#composer').classList.toggle('final', !!g.final_guess);
    $('#lastNote').hidden = !g.final_guess;
    $('#input').placeholder = t(g.final_guess ? 'guess_ph' : 'ask_ph');
    $('#sendBtn').setAttribute('aria-label', t(g.final_guess ? 'guess_btn' : 'ask_btn'));
    $('#sendBtn').title = t(g.final_guess ? 'guess_btn' : 'ask_btn');
    $('#hint').textContent = g.final_guess ? '' : t('hint_auto');
    for (const id of ['#input', '#sendBtn', '#giveUpBtn', '#micBtn']) $(id).disabled = state.busy;
  }

  function setGame(game) {
    state.game = game;
    if (game && game.status === 'active') localStorage.setItem('tq_game', game.id);
    else localStorage.removeItem('tq_game');
    render();
  }

  function renderSuggestions(g) {
    const empty = $('#empty');
    const show = g.status === 'active' && g.turns.length === 0 && !state.pending;
    empty.hidden = !show;
    const box = $('#suggest');
    box.replaceChildren();
    if (!show) return;
    for (const text of SUGGESTIONS[state.lang]) {
      const b = Object.assign(document.createElement('button'), { type: 'button', textContent: text });
      b.addEventListener('click', () => { $('#input').value = text; $('#composer').requestSubmit(); });
      box.append(b);
    }
  }

  // ---- theme + toggle ---------------------------------
  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'light' ? '#e8e1d1' : '#14120f');
    $('#themeBtn').textContent = t(theme === 'light' ? 'theme_dark' : 'theme_light');
  }
  function initTheme() {
    const saved = localStorage.getItem('tq_theme');
    applyTheme(saved || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'));
    $('#themeBtn').addEventListener('click', () => {
      const next = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
      localStorage.setItem('tq_theme', next);
      applyTheme(next);
    });
  }
  // ---- actions ---------------------------------------------------------
  async function startGame() {
    $('#startError').hidden = true;
    $('#startBtn').disabled = true;
    try {
      state.mode = 'ask';
      setGame(await post('/api/games', { language: state.lang, category: state.category }));
      $('#input').focus();
    } catch (err) {
      const el = $('#startError');
      el.textContent = errorText(err);
      el.hidden = false;
    } finally {
      $('#startBtn').disabled = false;
    }
  }

  async function submit(event) {
    event.preventDefault();
    const text = $('#input').value.trim();
    if (!text || state.busy || !state.game) return;
    const id = state.game.id;
    state.busy = true;
    state.pending = text;
    render();
    try {
      const res = await post(`/api/games/${id}/message`, { text });
      state.pending = null;
      $('#input').value = '';
      setGame(res.state);
      if (res.kind === 'guess') {
        if (!res.correct && res.state.status === 'active') toast(t('wrong_toast'));
      } else if (res.duplicate) toast(t('dup'));
      else if (res.answer === 'invalid' && res.note) toast(res.note);
    } catch (err) {
      state.pending = null;
      toast(errorText(err));
    } finally {
      state.busy = false;
      state.pending = null;
      render();
      if (state.game && state.game.status === 'active') $('#input').focus();
    }
  }

  async function giveUp() {
    if (!state.game || state.busy) return;
    try { setGame(await post(`/api/games/${state.game.id}/give-up`)); } catch (err) { toast(errorText(err)); }
  }

  function newGame() {
    state.game = null;
    state.mode = 'ask';
    localStorage.removeItem('tq_game');
    render();
  }

  // ---- voice input (MediaRecorder -> /api/transcribe -> Gemini) ---------
  function pickMime() {
    return ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus']
      .find((m) => window.MediaRecorder && MediaRecorder.isTypeSupported(m));
  }

  async function toggleRecording() {
    if (state.recorder) { state.recorder.stop(); return; }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      toast(t('mic_denied'));
      return;
    }
    const mime = pickMime();
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    const chunks = [];
    rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    rec.onstop = async () => {
      clearTimeout(stopTimer);
      stream.getTracks().forEach((tr) => tr.stop());
      state.recorder = null;
      $('#micBtn').classList.remove('rec');
      $('#micBtn').title = t('mic');
      const blob = new Blob(chunks, { type: rec.mimeType || 'audio/webm' });
      if (!blob.size) return;
      state.busy = true; render();
      toast(t('transcribing'));
      try {
        const form = new FormData();
        form.append('audio', blob, 'voice');
        form.append('language', state.lang);
        const { text } = await api('/api/transcribe', { method: 'POST', body: form });
        if (text) $('#input').value = text; else toast(t('no_speech'));
      } catch (err) {
        toast(errorText(err));
      } finally {
        state.busy = false; render(); $('#input').focus();
      }
    };
    const stopTimer = setTimeout(() => rec.state === 'recording' && rec.stop(), MAX_RECORD_MS);
    rec.start();
    state.recorder = rec;
    $('#micBtn').classList.add('rec');
    $('#micBtn').title = t('mic_stop');
  }

  // ---- boot ------------------------------------------------------------
  async function boot() {
    $('#langBtn').addEventListener('click', () => {
      state.lang = state.lang === 'fa' ? 'en' : 'fa';
      localStorage.setItem('tq_lang', state.lang);
      applyLanguage();
    });
    $('#startBtn').addEventListener('click', startGame);
    $('#composer').addEventListener('submit', submit);
    initTheme();
    $('#giveUpBtn').addEventListener('click', giveUp);
    $('#againBtn').addEventListener('click', newGame);
    $('#micBtn').addEventListener('click', toggleRecording);
    if (navigator.mediaDevices && window.MediaRecorder && pickMime()) $('#micBtn').hidden = false;

    applyLanguage();
    const saved = localStorage.getItem('tq_game');
    if (saved) {
      try { setGame(await api(`/api/games/${saved}`)); } catch { localStorage.removeItem('tq_game'); }
    }
  }
  boot();
})();
