(function () {
  var tts = 'speechSynthesis' in window;
  var token = 0;

  function arVoices() {
    return tts ? speechSynthesis.getVoices().filter(function (v) { return v.lang && v.lang.toLowerCase().indexOf('ar') === 0; }) : [];
  }

  // أزرار الاستماع المنفردة في صفحة الشاعر
  document.querySelectorAll('.listen').forEach(function (btn) {
    var label = btn.textContent;
    btn.addEventListener('click', function () {
      if (!tts) { btn.textContent = 'القراءة الصوتية غير مدعومة في هذا المتصفح'; return; }
      if (speechSynthesis.speaking) { token++; speechSynthesis.cancel(); btn.textContent = label; return; }
      var t = ++token, u = new SpeechSynthesisUtterance(btn.dataset.text);
      u.lang = 'ar-SA'; u.rate = 0.9;
      var v = arVoices()[0]; if (v) u.voice = v;
      u.onend = function () { if (t === token) btn.textContent = label; };
      btn.textContent = 'إيقاف';
      speechSynthesis.speak(u);
    });
  });

  // مشغّل صفحة الاستماع
  var bar = document.getElementById('player');
  if (!bar) return;
  var items = [].slice.call(document.querySelectorAll('.track'));
  var title = document.getElementById('pl-title'), note = document.getElementById('pl-note');
  var toggle = document.getElementById('pl-toggle'), rate = document.getElementById('rate'), voiceSel = document.getElementById('voice');
  var cur = -1, playing = false;

  function fillVoices() {
    var vs = arVoices();
    voiceSel.innerHTML = '';
    if (!vs.length) { voiceSel.style.display = 'none'; note.textContent = tts ? 'لم يُعثر على صوت عربي في هذا الجهاز، وسيُستخدم الصوت الافتراضي.' : 'القراءة الصوتية غير مدعومة في هذا المتصفح.'; return; }
    voiceSel.style.display = '';
    vs.forEach(function (v, i) { var o = document.createElement('option'); o.value = i; o.textContent = v.name; voiceSel.appendChild(o); });
  }
  if (tts) { fillVoices(); speechSynthesis.onvoiceschanged = fillVoices; } else { fillVoices(); }

  function visible() { return items.filter(function (el) { return el.offsetParent !== null; }); }
  function mark(el) { items.forEach(function (x) { x.classList.remove('now'); }); if (el) el.classList.add('now'); }

  function stop() { token++; if (tts) speechSynthesis.cancel(); playing = false; toggle.textContent = '▶'; mark(null); }

  function play(i) {
    var list = visible(); if (!list.length || !tts) return;
    cur = (i + list.length) % list.length;
    var el = list[cur], t = ++token;
    speechSynthesis.cancel();
    var u = new SpeechSynthesisUtterance(el.dataset.text);
    u.lang = 'ar-SA'; u.rate = parseFloat(rate.value);
    var vs = arVoices(); if (vs.length) u.voice = vs[parseInt(voiceSel.value || 0, 10)] || vs[0];
    u.onend = function () { if (t !== token) return; if (cur < list.length - 1) play(cur + 1); else stop(); };
    title.textContent = el.querySelector('strong').textContent;
    mark(el); playing = true; toggle.textContent = '⏸';
    el.scrollIntoView({ block: 'center', behavior: 'smooth' });
    speechSynthesis.speak(u);
  }

  items.forEach(function (el) {
    el.querySelector('.play-btn').addEventListener('click', function () {
      var list = visible(), idx = list.indexOf(el);
      if (playing && cur === idx) stop(); else play(idx);
    });
  });
  toggle.addEventListener('click', function () { if (playing) stop(); else play(cur < 0 ? 0 : cur); });
  document.getElementById('pl-next').addEventListener('click', function () { play(cur + 1); });
  document.getElementById('pl-prev').addEventListener('click', function () { play(cur - 1); });
  rate.addEventListener('change', function () { if (playing) play(cur); });
  voiceSel.addEventListener('change', function () { if (playing) play(cur); });

  document.querySelectorAll('.tab').forEach(function (b) {
    b.addEventListener('click', function () {
      stop(); cur = -1; title.textContent = 'لم يبدأ التشغيل';
      document.querySelectorAll('.tab').forEach(function (x) { x.classList.toggle('on', x === b); });
      document.querySelectorAll('.tab-panel').forEach(function (p) { p.hidden = p.id !== 'tab-' + b.dataset.tab; });
    });
  });
  window.addEventListener('beforeunload', function () { if (tts) speechSynthesis.cancel(); });
})();
