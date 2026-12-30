/* Deney Seti arayüzü. Bütün düğmeler data-a (tıklama) ve data-d (değişiklik) ile eylemlere bağlanır. */
'use strict';

// ---- Kalıcı veri. Kartta bunun karşılığı ESP'nin dosya alanıdır ----
const ANAHTAR = 'deney-seti-1';
const V = Object.assign({ foyler: null, oturumlar: {}, raporlar: [], ogr: { ad: '', no: '' }, aktif: 'serbest', kal: {}, set: 'Set 1' },
  (() => { try { return JSON.parse(localStorage.getItem(ANAHTAR)) || {}; } catch { return {}; } })());
if (!V.foyler) V.foyler = JSON.parse(JSON.stringify(HAZIR_FOYLER));
const sakla = () => { try { localStorage.setItem(ANAHTAR, JSON.stringify(V)); } catch { bildir('Kayıt alanı doldu. Eski raporları sil.', { tur: 'hata' }); } };

const kart = kartSec();
const ui = { sayfa: 'osilo', deneyAlt: 'foyler', hocaAlt: 'canli', hoca: false, foyAcik: null, rapor: null, duzen: null, olaylar: [], mesgul: false, defterAcik: false };
const ben = () => ui.hoca ? 'Hoca' : 'Öğrenci';
function olay(metin) {
  ui.olaylar.unshift({ t: new Date(), kim: ben(), metin });
  ui.olaylar.length = Math.min(ui.olaylar.length, 40);
  if (ui.sayfa === 'hoca') cizOlaylar();
}
const saat = t => new Date(t).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
const gun = t => new Date(t).toLocaleDateString('tr-TR', { day: 'numeric', month: 'long', year: 'numeric' });

// ---- Bildirim ve pencere ----
let bildirimZ;
function bildir(metin, { eylem, fn, tur = '' } = {}) {
  const b = $('#bildirim');
  b.innerHTML = `<span>${esc(metin)}</span>${eylem ? `<button>${esc(eylem)}</button>` : ''}`;
  b.className = 'acik ' + tur;
  if (eylem) $('button', b).onclick = () => { b.className = ''; fn(); };
  clearTimeout(bildirimZ); bildirimZ = setTimeout(() => b.className = '', eylem ? 6000 : 3500);
}
/** Form penceresi; onaylanırsa alanları, vazgeçilirse null döndürür. */
function pencere(baslik, govde, tamam = 'Kaydet', iptal = 'Vazgeç') {
  const d = $('#pencere');
  d.innerHTML = `<form method="dialog"><h2>${esc(baslik)}</h2>${govde}<div class="dugmeler"><button value="iptal" class="d" formnovalidate>${esc(iptal)}</button><button value="tamam" class="d ana">${esc(tamam)}</button></div></form>`;
  d.returnValue = 'iptal'; d.showModal();
  const ilk = $('input,textarea', d) || $('.ana', d); ilk.focus();
  $('form', d).addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.tagName === 'INPUT') { e.preventDefault(); $('.ana', d).click(); } });
  return new Promise(r => d.onclose = () => r(d.returnValue === 'tamam' ? Object.fromEntries(new FormData($('form', d))) : null));
}
const bekle = ms => new Promise(r => setTimeout(r, ms));

// ---- Jeneratör ----
const gen = { hz: 1000, wave: 'SIN', out: false, vpp: 0, degisti: -1e9 };
const DALGA = { SIN: 'Sinüs', TRI: 'Üçgen', SQR: 'Kare' };
const RMS_K = { SIN: Math.SQRT1_2, TRI: 1 / Math.sqrt(3), SQR: 1 };
kart.on('stat', s => {
  gen.vpp = s.WARN & 2 ? null : s.VPP; gen.warn = s.WARN;
  // Kartın ayarı esastır: başka cihazdan değiştirilirse burada da görünür. Yeni basılan düğme bir an korunur.
  if (!kart.demo && !ded.calis && performance.now() - gen.degisti > 700 && (s.F !== gen.hz || s.W !== gen.wave || !!s.OUT !== gen.out)) { gen.hz = s.F; gen.wave = s.W; gen.out = !!s.OUT; olculerSil(); cizGen(); }
  cizGenDeger();
});

/** Kart yokken ayar değişmiş gibi görünmesin: kullanıcıya söyler, ekranı karttaki son duruma döndürür. */
function kartHazir() {
  if (kart.demo || kart.stmVar) return true;
  bildir(kart.bekliyor ? 'Kart bağlanıyor, birazdan yeniden dene.' : 'Kart bağlı değil, komut gönderilmedi.', { tur: 'hata' }); cizGen(); return false;
}
function frekansAyarla(hz, kayit = true) {
  if (kayit && !kartHazir()) return;
  gen.degisti = performance.now(); gen.hz = clamp(Math.round(hz * 10) / 10, 0.1, 12.5e6);
  kart.send('FREQ:' + gen.hz); olculerSil(); cizGen();
  if (kayit) olay(`Frekansı ${eng(gen.hz, 'Hz', 4)} yaptı`);
}
async function dalgaAyarla(w) {
  if (!kartHazir()) return false;
  if (w === 'SQR' && gen.wave !== 'SQR') {
    const o = await pencere('Kareye geçmeden önce potu kıs', '<p>Kare dalga çok daha yüksek genlikli gelir. Pot %30’un üstündeyse ADS1115 girişi zarar görebilir.</p>', 'Potu kıstım, geç');
    if (!o) { cizGen(); return false; }
  }
  gen.degisti = performance.now(); gen.wave = w; kart.send('WAVE:' + w); olculerSil(); cizGen(); olay(`${DALGA[w]} dalgaya geçti`); return true;
}
function cikisAyarla(a) { if (!kartHazir()) return; gen.degisti = performance.now(); gen.out = a; kart.send('OUT:' + (a ? 1 : 0)); olculerSil(); cizGen(); olay(a ? 'Çıkışı açtı' : 'Çıkışı kapattı'); }
const genSerit = () => `<div class="serit" aria-label="Jeneratör">
  <button class="cikis" data-a="cikis"></button>
  <label class="frek"><span class="gizli">Frekans</span><input data-gen="hz" data-d="frek" inputmode="decimal" autocomplete="off"><select data-gen="birim" data-d="birim" aria-label="Frekans birimi"><option value="1">Hz</option><option value="1000">kHz</option><option value="1000000">MHz</option></select></label>
  <div class="secim" data-gen="dalga">${Object.entries(DALGA).map(([k, v]) => `<button data-a="dalga" data-v="${k}">${v}</button>`).join('')}</div>
  <div class="genlik"><span>Vpp</span> <b data-gen="vpp">—</b><em data-gen="uyari" role="status"></em></div></div>`;
const genBirim = () => gen.hz >= 1e6 ? 1e6 : gen.hz >= 1e3 ? 1e3 : 1;
function cizGen() {
  const b = genBirim();
  $$('[data-gen="hz"]').forEach(e => { if (document.activeElement !== e) e.value = trSayi(+(gen.hz / b).toPrecision(9)); });
  $$('[data-gen="birim"]').forEach(e => e.value = b);
  $$('[data-gen="dalga"] button').forEach(e => e.setAttribute('aria-pressed', e.dataset.v === gen.wave));
  $$('.cikis').forEach(e => { e.textContent = gen.out ? 'Çıkış açık' : 'Çıkış kapalı'; e.classList.toggle('acik', gen.out); e.setAttribute('aria-pressed', gen.out); });
  const k = $('#frekKaydir'); if (k && document.activeElement !== k) k.value = Math.log10(gen.hz);
  cizGenDeger();
}
function cizGenDeger() {
  const v = gen.out ? gen.vpp : null, u = gen.vpp == null && !(gen.warn & 2) ? '' : gen.warn & 1 ? 'Genlik çok yüksek, potu kıs!' : gen.warn & 2 ? 'ADS1115 cevap vermiyor' : '';
  $$('[data-gen="uyari"]').forEach(e => { if (e.textContent !== u) e.textContent = u; });
  $$('[data-gen="vpp"]').forEach(e => e.textContent = degerYaz(v, 'V'));
  $$('[data-gen="vpeak"]').forEach(e => e.textContent = degerYaz(v && v / 2, 'V'));
  $$('[data-gen="vrms"]').forEach(e => e.textContent = degerYaz(v && v / 2 * RMS_K[gen.wave], 'V'));
}

// ---- Osiloskop ----
const S = { on: { 1: true, 2: true }, v: { 1: 4, 2: 4 }, pos: { 1: 2, 2: -2 }, ac: { 1: false, 2: false }, t: 7, hpos: 0, level: 0, kaynak: 1, dusen: false, normal: false, calis: true, tek: false, imlec: null, imlecler: { zaman: [-2, 2], volt: [2, -2] }, net: { 1: 'VOUT', 2: 'VC' } };
const osilo = { frame: null, volts: {}, sonuc: {}, oran: null, tasma: false, son: 0, gecmis: [], oto: null, bekleyen: [], kareler: [], ort: { 1: 0, 2: 0 }, seviyeT: 0 };
/** Kullanıcının kartında Python paneliyle yapılmış kalibrasyon; yeni bir cihaz (telefon) bunlarla başlar. */
const KART_KAL = { osilo: { 1: 2004.26, 2: 2013.57 }, V: { sifir: -0.004468, carpan: 1.002458 } };
const gercekKart = () => !kart.demo && !kart.esp.AD?.startsWith('TEST');
const kalOku = t => V.kal[t] || (gercekKart() && KART_KAL[t]) || {};
/** 0 V'un ham ADC karşılığı. */
const sifirHam = ch => gercekKart() ? kalOku('osilo')[ch] ?? ZERO_RAW : ZERO_RAW;
const maske = () => (S.on[1] ? 1 : 0) | (S.on[2] ? 2 : 0);
function scpKomut() {
  if (!S.calis) return 'SCP:0';
  const m = maske(), tb = TIME_STEPS[S.t], ticks = Math.max(MIN_TICKS * (m === 3 ? 2 : 1), Math.round(tb * 10 / SAMPLES * CLOCK_HZ)), dt = ticks / CLOCK_HZ;
  let pre = Math.round((5 + S.hpos) * tb / dt);
  if (tb * 10 / dt < SAMPLES - 1) pre += Math.round((SAMPLES - tb * 10 / dt) / 2);
  const k = tetikKaynagi(S), ham = sifirHam(k) + (S.level + (S.ac[k] ? osilo.ort[k] : 0)) / LSB_V;
  return `SCP:${S.tek ? 3 : S.normal ? 2 : 1},${m},${ticks},${k},${+S.dusen},${clamp(Math.round(ham), 0, ADC_MAX)},${clamp(pre, 5, SAMPLES - 5)}`;
}
function olculerSil() { osilo.gecmis = []; osilo.bekleyen = osilo.bekleyen.filter(b => { b.kalan = b.n; return true; }); }
function osiloGonder() { osilo.gonderildi = performance.now(); olculerSil(); kart.send(scpKomut()); cizOsiloKumanda(); cizEkran(); }

kart.on('frame', f => {
  if (ded.calis) { ded.kare?.(f); return; }
  if (!S.calis) return;
  if (S.tek) { S.tek = false; S.calis = false; cizOsiloKumanda(); }
  osilo.frame = f; osilo.son = performance.now();
  osilo.kareler.push(osilo.son); while (osilo.kareler[0] < osilo.son - 1500) osilo.kareler.shift();
  hizala(f, tetikKaynagi(S), Number(scpKomut().split(',')[5]) || ZERO_RAW);
  osilo.volts = {}; osilo.sonuc = {}; osilo.tasma = false;
  for (const ch of [1, 2]) {
    const ham = f.raw[ch]; if (!ham || !S.on[ch]) continue;
    if (ham.some(r => r <= 1 || r >= ADC_MAX - 1)) osilo.tasma = true;
    const sifir = sifirHam(ch); let v = ham.map(r => (r - sifir) * LSB_V), m = olc(v, f.dt);
    osilo.ort[ch] = m.mean;
    if (S.ac[ch]) { v = v.map(x => x - m.mean); m = olc(v, f.dt); }
    osilo.volts[ch] = v; osilo.sonuc[ch] = m;
  }
  osilo.oran = osilo.sonuc[1] && osilo.sonuc[2] ? kazancFaz(f, osilo.volts[1], osilo.volts[2], osilo.sonuc[1]) : null;
  osilo.gecmis.push({ 1: osilo.sonuc[1], 2: osilo.sonuc[2], oran: osilo.oran }); if (osilo.gecmis.length > 4) osilo.gecmis.shift();
  if (osilo.oto === f.ticks) otoBitir();
  osilo.bekleyen = osilo.bekleyen.filter(b => --b.kalan > 0 || (b.r(true), false));
  cizEkran(); cizOkumalar();
});
const bekleKare = n => new Promise(r => { osilo.bekleyen.push({ n, kalan: n, r }); setTimeout(() => r(false), 15000); });

function otoAyar() {
  Object.assign(S, { calis: true, tek: false, normal: false, hpos: 0 });
  const hz = gen.out ? gen.hz : osilo.sonuc[tetikKaynagi(S)]?.freq;
  if (hz) { const i = TIME_STEPS.findIndex(t => t >= 3 / hz / 10 * .99); S.t = i < 0 ? TIME_STEPS.length - 1 : i; }
  osilo.oto = Number(scpKomut().split(',')[2]); osiloGonder();
}
function otoBitir() {
  osilo.oto = null; const iki = S.on[1] && S.on[2];
  for (const ch of [1, 2]) {
    const m = osilo.sonuc[ch]; if (!m) continue;
    const i = VOLT_STEPS.findIndex(v => v * (iki ? 3.4 : 6) >= m.vpp); S.v[ch] = i < 0 ? VOLT_STEPS.length - 1 : i;
    S.pos[ch] = clamp(Math.round(((iki ? (ch === 1 ? 2 : -2) : 0) - (m.vmax + m.vmin) / 2 / VOLT_STEPS[S.v[ch]]) * 10) / 10, -4, 4);
  }
  const m = osilo.sonuc[tetikKaynagi(S)]; if (m) S.level = +((m.vmax + m.vmin) / 2).toFixed(3);
  osiloGonder();
}
function osiloDurum() {
  if (!S.calis) return ['Durdu', '#ff8f8a'];
  if (!kart.demo && !kart.stmVar) return kart.bekliyor ? ['Bağlanıyor', '#ffd27a'] : [kart.bagli ? 'STM32 bağlı değil' : 'ESP bağlı değil', '#ff8f8a'];
  if (performance.now() - osilo.son > Math.max(800, 60000 * TIME_STEPS[S.t])) return [S.normal || S.tek ? 'Tetik bekleniyor' : 'Veri bekleniyor', '#f2cc60'];
  return osilo.frame?.trig ? ['Tetiklendi', '#56d364'] : ['Otomatik (tetik yok)', '#f2cc60'];
}
const goruntu = () => ({ frame: osilo.frame, volts: osilo.volts, ayar: S, durum: osiloDurum(), tasma: osilo.tasma, seviyeCizgisi: performance.now() < osilo.seviyeT });
function cizEkran() {
  for (const id of ['ekran', 'hocaEkran']) {
    const cv = $('#' + id); if (!cv || !cv.offsetParent) continue;
    const w = cv.clientWidth, h = cv.clientHeight; if (w) osiloCiz(tuvalHazirla(cv, w, h), w, h, goruntu());
  }
}
const OLCULER = [['vpp', 'Vpp', 'V'], ['rms', 'Vrms', 'V'], ['mean', 'Ortalama', 'V'], ['vmax', 'En yüksek', 'V'], ['vmin', 'En düşük', 'V'], ['freq', 'Frekans', 'Hz']];
function cizOkumalar() {
  $$('[data-src]').forEach(e => { const [k, a] = e.dataset.src.split('.'); if (k === 'dmm') return; const v = k === 'oran' ? osilo.oran?.[a] : osilo.sonuc[k[2]]?.[a]; e.textContent = degerYaz(v ?? null, KAYNAKLAR[e.dataset.src][1]); });
  const k = $('#imlecYazi');
  if (k) {
    if (S.imlec === 'zaman') { const d = Math.abs(S.imlecler.zaman[0] - S.imlecler.zaman[1]) * TIME_STEPS[S.t]; k.textContent = `Δt ${eng(d, 's')}   1/Δt ${d ? eng(1 / d, 'Hz') : '—'}`; }
    else if (S.imlec === 'volt') { const c = tetikKaynagi(S); k.textContent = `CH${c}  ΔV ${eng(Math.abs(S.imlecler.volt[0] - S.imlecler.volt[1]) * VOLT_STEPS[S.v[c]], 'V')}`; }
    else k.textContent = '';
  }
}
setInterval(() => {
  const n = osilo.kareler.length, h = n > 1 && performance.now() - osilo.son < 1500 ? (n - 1) * 1000 / (osilo.kareler[n - 1] - osilo.kareler[0]) : 0;
  const tur = kart.demo ? null : kart.tur;
  $('#hiz').textContent = (h ? `${h >= 10 ? Math.round(h) : trSayi(h.toFixed(1))} kare/sn` : 'Görüntü yok') + (tur == null ? '' : `, ${Math.round(tur)} ms`); cizEkran();
}, 500);

const basamak = (ad, etiket) => `<div class="basamak" role="group" aria-label="${etiket}"><button data-a="adim" data-v="${ad},-1" aria-label="${etiket} azalt">−</button><output data-o="${ad}"></output><button data-a="adim" data-v="${ad},1" aria-label="${etiket} artır">+</button></div>`;
const kanalKarti = ch => `<section class="kanal k${ch}" data-kanal="${ch}">
  <header><button class="chip" data-a="kanal" data-v="${ch}" title="Kanalı aç/kapat">CH${ch}</button>
  <label class="net"><span>Net</span><input data-d="kanalNet" data-v="${ch}" list="netler" autocomplete="off" maxlength="16"></label>
  ${basamak('v' + ch, `CH${ch} volt/bölme`)}<button class="d kucuk" data-a="kuplaj" data-v="${ch}"></button></header>
  <div class="okuma">${OLCULER.map(([k, ad]) => `<button data-a="yaz" data-v="ch${ch}.${k}"><span>${ad}</span><b data-src="ch${ch}.${k}">—</b></button>`).join('')}</div></section>`;
const osiloSayfa = () => `${genSerit()}
  <div class="ekranKutu"><canvas id="ekran" aria-label="Osiloskop ekranı"></canvas></div>
  <div class="arac">
    <button class="d" data-a="calis" id="calisBtn"></button><button class="d" data-a="tek">Tek</button><button class="d" data-a="oto">Oto ayar</button>
    <div class="grup"><span>Zaman</span>${basamak('t', 'Zaman/bölme')}</div>
    <div class="grup"><span>Tetik</span><div class="secim" id="tetikSec"><button data-a="tkaynak">CH1</button><button data-a="tkenar"></button><button data-a="tmod"></button><button data-a="torta" title="Tetik seviyesini sinyalin ortasına al">Ortala</button></div></div>
    <div class="grup"><span>İmleç</span><div class="secim" id="imlecSec"><button data-a="imlec" data-v="">Kapalı</button><button data-a="imlec" data-v="zaman">Zaman</button><button data-a="imlec" data-v="volt">Volt</button></div><output id="imlecYazi"></output></div>
    <div class="grup sag"><button class="d" data-a="osiloSifir" title="Girişler GND’deyken okunan seviyeyi 0 V sayar">Sıfır ayarı</button><button class="d" data-a="png">PNG indir</button><button class="d ana" data-a="goruntu">Görüntüyü deftere ekle</button></div>
  </div>
  <div class="kanallar">${kanalKarti(1)}${kanalKarti(2)}</div>
  <div class="oran okuma"><i>CH2 / CH1</i>${[['gain', 'Kazanç'], ['db', 'Kazanç (dB)'], ['phase', 'Faz farkı']].map(([k, ad]) => `<button data-a="yaz" data-v="oran.${k}"><span>${ad}</span><b data-src="oran.${k}">—</b></button>`).join('')}<p>Bir ölçüme dokununca kanalın netiyle deftere yazılır.</p></div>`;
function cizOsiloKumanda() {
  const o = { t: eng(TIME_STEPS[S.t], 's'), v1: eng(VOLT_STEPS[S.v[1]], 'V'), v2: eng(VOLT_STEPS[S.v[2]], 'V') };
  $$('[data-o]').forEach(e => e.textContent = o[e.dataset.o]);
  $('#calisBtn').textContent = S.calis ? 'Durdur' : 'Çalıştır'; $('#calisBtn').classList.toggle('calisiyor', S.calis);
  for (const ch of [1, 2]) {
    const k = $(`[data-kanal="${ch}"]`); k.classList.toggle('kapali', !S.on[ch]);
    $('.chip', k).setAttribute('aria-pressed', S.on[ch]); $('[data-a="kuplaj"]', k).textContent = S.ac[ch] ? 'AC' : 'DC';
    const n = $('.net input', k); if (document.activeElement !== n) n.value = S.net[ch];
  }
  const [k, e, m] = $$('#tetikSec button'); k.textContent = 'CH' + tetikKaynagi(S); e.textContent = S.dusen ? 'Düşen ↓' : 'Yükselen ↑'; m.textContent = S.normal ? 'Normal' : 'Oto';
  $$('#imlecSec button').forEach(b => b.setAttribute('aria-pressed', (S.imlec || '') === b.dataset.v));
  $('.oran').classList.toggle('kapali', !(S.on[1] && S.on[2]));
}
function ekranHareketleri() {
  const cv = $('#ekran'); let sur = null;
  const olcek = e => { const r = cv.getBoundingClientRect(), W = r.width, H = r.height, b = W > GENIS, kx = b ? 20 : 8, ky = b ? 26 : 8; return { x: (e.clientX - r.left - kx) / (W - 2 * kx) * 10 - 5, y: 4 - (e.clientY - r.top - ky) / (H - 2 * ky) * 8 }; };
  cv.addEventListener('pointerdown', e => {
    const p = olcek(e), yakin = (a, b, s) => Math.abs(a - b) < s; cv.setPointerCapture(e.pointerId);
    if (S.imlec) { const im = S.imlecler[S.imlec], q = S.imlec === 'zaman' ? p.x : p.y, i = Math.abs(im[0] - q) < Math.abs(im[1] - q) ? 0 : 1; if (yakin(im[i], q, .6)) { sur = { tur: 'imlec', i }; return; } }
    if (p.x > 4.4) sur = { tur: 'seviye' };
    else if (p.x < -4.5) { const c = [1, 2].filter(c => S.on[c]).sort((a, b) => Math.abs(S.pos[a] - p.y) - Math.abs(S.pos[b] - p.y))[0]; sur = { tur: 'konum', c }; }
    else sur = { tur: 'yatay', x: p.x, h: S.hpos };
  });
  cv.addEventListener('pointermove', e => {
    if (!sur) return; const p = olcek(e), yu = v => Math.round(clamp(v, -4, 4) * 10) / 10;
    if (sur.tur === 'imlec') S.imlecler[S.imlec][sur.i] = S.imlec === 'zaman' ? clamp(p.x, -5, 5) : clamp(p.y, -4, 4);
    if (sur.tur === 'seviye') { const k = tetikKaynagi(S); S.level = (clamp(p.y, -4, 4) - S.pos[k]) * VOLT_STEPS[S.v[k]]; osilo.seviyeT = performance.now() + 900; }
    if (sur.tur === 'konum') S.pos[sur.c] = yu(p.y);
    if (sur.tur === 'yatay') S.hpos = Math.round(clamp(sur.h + p.x - sur.x, -4.9, 4.9) * 10) / 10;
    cizEkran(); cizOkumalar();
  });
  const birak = () => { if (sur && sur.tur !== 'imlec') osiloGonder(); sur = null; };
  cv.addEventListener('pointerup', birak); cv.addEventListener('pointercancel', birak);
  cv.addEventListener('wheel', e => { e.preventDefault(); eylem.adim(`t,${e.deltaY > 0 ? 1 : -1}`); }, { passive: false });
}

// ---- Multimetre ----
const KIPLER = { V: ['DC gerilim', 'V', 25, '±25 V’a kadar. 220 V’a bağlama.'], I: ['DC akım', 'A', .5, 'Yükle seri bağla, kaynağa paralel bağlama. Sigorta 500 mA.'], R: ['Direnç', 'Ω', 3e5, 'Direnci devreden çıkararak ölç.'], C: ['Süreklilik', 'Ω', 300, '30 Ω altında ses gelir. Ölçülen devrede enerji olmasın.'] };
const metre = { kip: 'V', ham: {}, net: 'VR', calis: true, gec: [], ist: null };
const metreTur = k => k === 'C' ? 'R' : k;
function metreOku(t) { const h = metre.ham[t]; if (h == null) return null; if (!Number.isFinite(h)) return h; const k = kalOku(t), v = (h - (k.sifir || 0)) * (k.carpan || 1); return t === 'R' ? Math.max(0, v) : v; }
let ses;
kart.on('dmm', d => {
  metre.son = performance.now(); if (!metre.calis) return; metre.ham = d;
  const v = metreOku(metreTur(metre.kip)), t = performance.now();
  metre.gec.push([t, Number.isFinite(v) ? v : null]); while (metre.gec[0][0] < t - 60000) metre.gec.shift();
  if (Number.isFinite(v)) { const s = metre.ist ||= { lo: v, hi: v, top: 0, n: 0 }; s.lo = Math.min(s.lo, v); s.hi = Math.max(s.hi, v); s.top += v; s.n++; }
  if (metre.kip === 'C' && v != null && v < 30 && ui.sayfa === 'metre') { ses ||= new AudioContext(); const o = ses.createOscillator(); o.frequency.value = 1800; o.connect(ses.destination); o.start(); o.stop(ses.currentTime + .15); }
  cizMetre();
});
const metreSayfa = () => `<div class="metre"><div class="lcd"><div class="lcdUst"><span id="mKip"></span><span id="mDurum"></span></div><div class="lcdDeger"><b id="mDeger">—</b><i id="mBirim"></i></div><div class="cubuk"><i id="mCubuk"></i></div><div class="cubukYazi"><span>0</span><span id="mTam"></span></div></div>
  <div class="kipler secim">${Object.entries(KIPLER).map(([k, v]) => `<button data-a="kip" data-v="${k}">${v[0]}</button>`).join('')}</div>
  <div class="arac"><label class="net"><span>Net</span><input id="mNet" data-d="metreNet" list="netler" autocomplete="off" maxlength="16"></label><button class="d ana" data-a="metreYaz">Deftere yaz</button><button class="d" data-a="metreDur" id="mDur"></button><div class="grup sag"><button class="d" data-a="metreSifir">Sıfırla</button><button class="d" data-a="metreKal">Kalibre et</button></div></div>
  <p class="ipucu" id="mIpucu"></p>
  <div class="ucKart"><div><span>En az</span><b id="mLo">—</b></div><div><span>Ortalama</span><b id="mOrt">—</b></div><div><span>En çok</span><b id="mHi">—</b></div><button class="d kucuk" data-a="metreIst">İstatistiği sil</button></div>
  <div class="ekranKutu egilim"><canvas id="mGrafik" aria-label="Son 60 saniyenin grafiği"></canvas></div></div>`;
function cizMetre() {
  $$('[data-src^="dmm."]').forEach(e => { const t = e.dataset.src.slice(4); e.textContent = degerYaz(metreOku(t), KAYNAKLAR[e.dataset.src][1]); });
  if (ui.sayfa !== 'metre') return;
  const [ad, birim, tam, ip] = KIPLER[metre.kip], v = metreOku(metreTur(metre.kip)), y = degerYaz(v, birim), i = y.lastIndexOf(' ');
  $('#mKip').textContent = ad; $('#mDurum').textContent = !metre.calis ? 'DURDU' : v == null ? 'VERİ YOK' : metre.kip === 'C' ? (v < 30 ? 'TEMAS VAR' : 'TEMAS YOK') : v === Infinity ? 'ARALIK DIŞI' : '';
  $('#mDeger').textContent = i > 0 ? y.slice(0, i) : y; $('#mBirim').textContent = i > 0 ? y.slice(i + 1) : '';
  $('#mCubuk').style.width = clamp(Math.abs(v || 0) / tam * 100, 0, 100) + '%'; $('#mTam').textContent = eng(tam, birim);
  $('#mIpucu').textContent = ip; $('#mDur').textContent = metre.calis ? 'Durdur' : 'Çalıştır';
  $$('.kipler button').forEach(b => b.setAttribute('aria-pressed', b.dataset.v === metre.kip));
  if (document.activeElement !== $('#mNet')) $('#mNet').value = metre.net;
  const s = metre.ist; $('#mLo').textContent = degerYaz(s?.lo ?? null, birim); $('#mOrt').textContent = degerYaz(s ? s.top / s.n : null, birim); $('#mHi').textContent = degerYaz(s?.hi ?? null, birim);
  const cv = $('#mGrafik'), W = cv.clientWidth, H = cv.clientHeight, c = tuvalHazirla(cv, W, H), T = TEMA.ekran, d = metre.gec.filter(p => p[1] != null);
  c.fillStyle = T.zemin; c.fillRect(0, 0, W, H); if (d.length < 2) return;
  let lo = Math.min(...d.map(p => p[1])), hi = Math.max(...d.map(p => p[1])); const pay = Math.max((hi - lo) * .15, { V: .01, A: 5e-5, 'Ω': 5 }[birim]); lo -= pay; hi += pay;
  const t1 = metre.gec[metre.gec.length - 1][0], X = t => 74 + (t - t1 + 60000) / 60000 * (W - 88), Y = v => H - 24 - (v - lo) / (hi - lo) * (H - 38);
  c.font = YAZI(11); c.textBaseline = 'middle'; c.strokeStyle = T.izgara; c.fillStyle = T.soluk; c.textAlign = 'right'; c.beginPath();
  for (let k = 0; k <= 2; k++) { const q = lo + (hi - lo) * k / 2; c.moveTo(74, Y(q)); c.lineTo(W - 14, Y(q)); c.fillText(degerYaz(q, birim), 68, Y(q)); } c.stroke();
  c.textAlign = 'left'; c.fillText('60 sn önce', 74, H - 10); c.textAlign = 'right'; c.fillText('şimdi', W - 14, H - 10);
  c.strokeStyle = T.ch[2]; c.lineWidth = 2; c.lineJoin = 'round'; c.beginPath(); d.forEach((p, i) => i ? c.lineTo(X(p[0]), Y(p[1])) : c.moveTo(X(p[0]), Y(p[1]))); c.stroke();
}

// ---- Devre dedektifi ----
const ded = { calis: false, panel: false, secim: 0, mesaj: '', nok: [], alt: 10, ust: 1e5, fit: null, fareX: null, tur: 'R', deger: '10k' };
const dedSayfa = () => `${genSerit()}<div class="arac"><label class="alan"><span>Başlangıç</span><select id="dAlt">${[1, 5, 10, 20, 100].map(f => `<option value="${f}" ${f === 10 ? 'selected' : ''}>${eng(f, 'Hz')}</option>`).join('')}</select></label>
  <label class="alan"><span>Bitiş</span><select id="dUst">${[1e4, 5e4, 1e5].map(f => `<option value="${f}" ${f === 1e5 ? 'selected' : ''}>${eng(f, 'Hz')}</option>`).join('')}</select></label>
  <label class="alan"><span>Sıklık</span><select id="dSik"><option value="8">Hızlı</option><option value="16">Ayrıntılı</option></select></label>
  <label class="alan"><span>Bildiğin eleman</span><select id="dTur" data-d="dedTur"><option value="R">Direnç</option><option value="C">Kondansatör</option><option value="L">Bobin</option><option value="">Bilmiyorum</option></select></label>
  <label class="alan"><span>Değeri</span><input id="dDeger" data-d="dedDeger" value="10k" size="6" autocomplete="off"></label>
  <div class="grup sag"><button class="d ana" data-a="tara" id="dBtn">Taramayı başlat</button></div><button class="d" data-a="dedKablo" id="dKablo" title="İki kanal arasındaki küçük farkı ölçer ve sonraki taramalardan çıkarır. Önce J1-1 ve J2-1’i birlikte VOUT’a bağla.">Kablo ayarı</button></div>
  <div class="ilerleme" id="dIler"><i></i></div>
  <div class="ekranKutu bode"><canvas id="bode" aria-label="Bode grafiği"></canvas><p id="dBos">VOUT’u devrenin girişine ve CH1’e, devrenin çıkışını CH2’ye bağla. Sonra taramayı başlat.</p></div>
  <div class="dedSonuc" id="dSonuc"></div>`;
function cizBode() {
  const cv = $('#bode'); if (!cv.offsetParent) return; const w = cv.clientWidth, h = cv.clientHeight;
  bodeCiz(tuvalHazirla(cv, w, h), w, h, ded.nok, { alt: ded.alt, ust: ded.ust, egri: ded.fit?.egri, fc: ded.fit?.kose, fareX: ded.fareX });
  $('#dBos').hidden = ded.nok.length > 0 || ded.calis;
}
/** Bir frekansı ölçer: iki görüntü aynı sonucu verene kadar bekler. { hata } ya da nokta döndürür. */
async function noktaOlc(f, oturma = clamp(1000 / f, 60, 500)) {
  frekansAyarla(f, false); await bekle(oturma);
  let ticks = taramaAraligi(f);
  if (ticks === ded.ticks) ticks += ticks < 720000 ? 1 : -1;   // Aralık hep farklı: yoldaki eski görüntü bu noktaya sayılmaz
  ded.ticks = ticks; const okunan = [], hz = ddsHz(f); let uydu = false;
  for (let deneme = 0; deneme < 2 && ded.calis && !uydu && okunan.length < 2; deneme++) {      // Komut yolda kaybolduysa bir kez daha istenir
    await new Promise(bitir => {
      let z; const sure = () => { clearTimeout(z); z = setTimeout(bitir, 2000 * ticks / CLOCK_HZ * 1000 + 2000); }, son = () => { clearTimeout(z); bitir(); };
      ded.iptal = son; sure();
      ded.kare = k => { if (k.ticks !== ticks || k.mask !== 3) return; sure(); const o = dedOku(k, hz), n = okunan.push(o); uydu = n > 1 && dedUyar(o, okunan[n - 2]); if (o.tasti || uydu || n >= DED.enCok) son(); };
      kart.send(`SCP:1,3,${ticks},1,0,${Math.round(sifirHam(1))},${SAMPLES / 2}`);
    });
    ded.kare = ded.iptal = null;
  }
  if (!okunan.length) return { hata: 'Karttan görüntü gelmedi. Bağlantıyı kontrol et.' };
  const b = okunan[okunan.length - 1], a = okunan[okunan.length - 2] || b, v1 = (a.v1 + b.v1) / 2;
  if (b.tasti) return { hata: 'Sinyal osiloskobun sınırını aşıyor. Potu kısıp yeniden dene.' };
  if (v1 < DED.ch1) return { hata: `CH1’de ${eng(f, 'Hz')} sinyali yok ya da çok küçük. Potu aç, VOUT → J1-1 bağlantısını kontrol et.` };
  if (b.kalan > .35 * v1) return { hata: 'CH1’de temiz bir sinüs görünmüyor. GND bağlantısını kontrol et.' };
  return dedNokta(f, [(a.h[0] + b.h[0]) / 2, (a.h[1] + b.h[1]) / 2], v1, (a.v2 + b.v2) / 2, uydu);
}
async function tara(kablo) {
  if (ded.calis) { ded.calis = false; ded.iptal?.(); return; }
  if (!kartHazir()) return;
  if (ded.panel) return bildir('Bilgisayardaki panel tarama yapıyor, bitince yeniden dene.', { tur: 'hata' });
  const eski = { hz: gen.hz, wave: gen.wave, out: gen.out }, bas = kablo === true;
  Object.assign(ded, { calis: true, nok: [], fit: null, secim: 0, mesaj: '', ticks: osilo.frame?.ticks, alt: bas ? 20 : +$('#dAlt').value, ust: bas ? 1e5 : +$('#dUst').value });
  olay(bas ? 'Kablo ayarını başlattı' : 'Dedektif taramasını başlattı'); $('#dBtn').textContent = 'Taramayı durdur'; cizDedSonuc(); cizBode();
  if (eski.wave !== 'SIN') { gen.wave = 'SIN'; kart.send('WAVE:SIN'); }
  if (!eski.out) { gen.out = true; kart.send('OUT:1'); }
  let is = taramaNoktalari(ded.alt, ded.ust, bas ? 5 : +$('#dSik').value), ek = bas ? 0 : DED.ek, toplam = is.length, ham = [];
  const ilk = await noktaOlc(1000, eski.out ? undefined : 2000); ded.mesaj = ilk.hata || '';     // Çıkış yeni açıldıysa C1 oturana kadar beklenir
  while (ded.calis && !ded.mesaj) {
    if (!is.length && ek > 0) { is = siklastir(ded.nok, Math.min(12, ek)); ek = is.length ? ek - is.length : 0; toplam += is.length; }
    if (!is.length) break;
    const n = await noktaOlc(is.shift()); if (!ded.calis) break; if (n.hata) { ded.mesaj = n.hata; break; }
    ham.push(n); ham.sort((a, b) => a.f - b.f); ded.nok = bas ? ham : kabloDuzelt(ham, V.kal.kablo);
    $('#dIler i').style.width = ham.length / toplam * 100 + '%'; cizBode();
  }
  const bitti = ded.calis && !ded.mesaj; ded.calis = false;
  frekansAyarla(eski.hz, false); if (eski.wave !== 'SIN') { gen.wave = eski.wave; kart.send('WAVE:' + eski.wave); } if (!eski.out) { gen.out = false; kart.send('OUT:0'); }
  cizGen(); osiloGonder(); $('#dBtn').textContent = 'Taramayı başlat'; $('#dIler i').style.width = 0;
  if (bitti && bas) {
    if (ham.every(n => Math.abs(kBoy(n.h) - 1.025) < .225 && Math.abs(n.faz) < 25)) { V.kal.kablo = ham.map(n => [n.f, +n.h[0].toFixed(6), +n.h[1].toFixed(6)]); sakla(); ded.mesaj = 'Kablo ayarı kaydedildi. Şimdi devreyi bağlayıp taramayı başlat.'; }
    else ded.mesaj = 'Kablo ayarı yapılamadı: iki kanal aynı sinyali görmüyor. J1-1 ve J2-1’i birlikte VOUT’a bağla.';
    ded.nok = [];
  } else if (bitti) {
    if (ded.nok.every(n => n.zayif)) ded.mesaj = 'CH2’de sinyal yok. Devrenin çıkışı → J2-1 bağlantısını kontrol et; devre GND’ye kısa devre de olabilir.';
    else if (!(ded.fit = devreyiTani(ded.nok))) ded.mesaj = 'Ölçülebilen nokta çok az. Potu aç veya tarama aralığını değiştir.';
  } else if (!ded.mesaj) ded.mesaj = 'Tarama durduruldu.';
  cizBode(); cizDedSonuc();
}
/** Bilgisayardaki panelin taraması: B,alt,üst | P,frekans,gerçel,sanal,v1,v2,oturdu | S,bilinen tür,değer | X (yarım kaldı) */
if (!kart.demo) kart.on('bode', v => {
  if (ded.calis) return;
  const [tur, ...a] = v.split(','), n = a.map(Number), bitir = mesaj => { ded.panel = false; ded.mesaj = mesaj; osiloGonder(); cizBode(); cizDedSonuc(); };
  clearTimeout(ded.panelZ);
  if (tur === 'B' || (tur === 'P' && !ded.panel)) {          // Telefon tarama ortasında bağlandıysa kalan noktaları çizer
    Object.assign(ded, { panel: true, nok: [], fit: null, secim: 0, mesaj: '', alt: tur === 'B' ? n[0] : 5, ust: tur === 'B' ? n[1] : 1e5 });
    if (ui.sayfa !== 'dedektif') bildir('Bilgisayardaki panel Bode çiziyor.', { eylem: 'Göster', fn: () => git('dedektif') });
  }
  if (tur === 'P' && n.length === 6 && n.every(Number.isFinite)) ded.nok = [...ded.nok.filter(p => p.f !== n[0]), dedNokta(n[0], [n[1], n[2]], n[3], n[4], n[5] === 1)].sort((x, y) => x.f - y.f);
  if (tur === 'S' && ded.panel) {
    ded.tur = 'RCL'.includes(a[0]) ? a[0] : ''; if (n[1] > 0) ded.deger = eng(n[1], '', 4).replace(' ', '');
    $('#dTur').value = ded.tur; $('#dDeger').value = ded.deger; ded.fit = devreyiTani(ded.nok);
    return bitir(ded.fit ? '' : 'Ölçülebilen nokta çok az.');
  }
  if (tur === 'X') return ded.panel && bitir('Paneldeki tarama yarım kaldı.');
  ded.panelZ = setTimeout(() => bitir('Paneldeki taramadan haber kesildi.'), 40000);
  cizBode(); cizDedSonuc();
});
/** Seçili devre; elemanlar bilinen değere göre her seferinde yeniden hesaplanır. */
const dedDevre = () => { const d = devreler(ded.fit, ded.tur, ded.tur && elemanDegeri(ded.deger)); return [d, d[Math.min(ded.secim || 0, d.length - 1)]]; };
const dedDeger = (v, b) => b ? degerYaz(v, b) : trSayi(v.toFixed(2));
function cizDedSonuc() {
  const k = $('#dSonuc'), b = $('#dKablo'); b.textContent = V.kal.kablo ? 'Kablo ayarını sil' : 'Kablo ayarı'; b.disabled = ded.calis;
  if (ded.calis || ded.panel) { k.innerHTML = `<p class="ipucu">${ded.panel ? `Bilgisayardaki panel ölçüyor… ${ded.nok.length} nokta` : 'Ölçülüyor…'}</p>`; return; }
  if (!ded.fit) { k.innerHTML = ded.mesaj ? `<p class="ipucu">${esc(ded.mesaj)}</p>` : ''; return; }
  const f = ded.fit, [hepsi, d] = dedDevre(), bulunan = d.elemanlar.filter(e => !e.bilinen && e.v != null), notlar = [d.not];
  if (!f.emin) notlar.push('Eğri bu modele tam oturmuyor, sonuç yaklaşıktır.');
  if (f.disari) notlar.push('Köşe frekansı taranan aralığın dışında, aralığı genişlet.');
  if (!d.makul) notlar.push('Bulunan değerler olağan dışı; bildiğin elemanı ve değerini kontrol et.');
  if (bulunan.some(e => e.tur === 'C' && e.v < 200e-12)) notlar.push('200 pF altındaki değerleri kartın ve breadboard’un kapasitesi bozar.');
  if (d.elemanlar.length && d.elemanlar.some(e => e.v == null)) notlar.push(ded.tur && !elemanDegeri(ded.deger) ? 'Bildiğin değeri 10k, 4k7 veya 100n gibi yaz.' : 'Bütün değerler için devredeki bir elemanı bildir.');
  k.innerHTML = `<div><h3>${esc(d.ad)}</h3>${hepsi.length > 1 ? `<div class="secim">${hepsi.map((x, i) => `<button data-a="dedSec" data-v="${i}" aria-pressed="${x === d}">${esc(x.ad)}</button>`).join('')}</div><p class="ipucu">Bu eğriyi ${hepsi.length} devre de verir; elindekini seç.</p>` : ''}
    <dl>${egriBilgisi(f).map(([a, v, br]) => `<dt>${a}</dt><dd>${dedDeger(v, br)}</dd>`).join('')}${bulunan.map(e => `<dt>${esc(e.ad)}</dt><dd>≈ ${eng(e.v, BIRIM[e.tur])} <small>standart ${eng(standart(e.tur, e.v), BIRIM[e.tur])}</small></dd>`).join('')}<dt>Eğriyle fark</dt><dd>${degerYaz(f.farkDb, 'dB')}</dd></dl>
    ${notlar.filter(Boolean).map(n => `<p class="ipucu">${esc(n)}</p>`).join('')}
    <div class="dugmeler sol"><button class="d ana" data-a="dedYaz">Sonucu deftere yaz</button><button class="d" data-a="bodeEkle">Grafiği deftere ekle</button><button class="d" data-a="csv">CSV indir</button></div></div>${devreCiz(d, 'VOUT', S.net[2])}`;
}

// ---- Jeneratör sayfası ----
const genSayfa = () => `<div class="genBuyuk">${genSerit()}
  <input type="range" id="frekKaydir" min="-1" max="5.3" step="0.01" data-d="kaydir" aria-label="Frekans (logaritmik)"><div class="cubukYazi"><span>0,1 Hz</span><span>200 kHz</span></div>
  <div class="hazir">${[10, 50, 100, 500, 1e3, 5e3, 1e4, 5e4, 1e5].map(f => `<button class="d" data-a="hz" data-v="${f}">${eng(f, 'Hz')}</button>`).join('')}</div>
  <div class="ucKart"><div><span>Vpp</span><b data-gen="vpp">—</b></div><div><span>Vtepe</span><b data-gen="vpeak">—</b></div><div><span>Vrms</span><b data-gen="vrms">—</b></div></div>
  <p class="ipucu">Genliği karttaki potla ayarla. Temiz çıkış için 200 kHz altında kal; daha yüksek değerleri frekans kutusuna yazabilirsin (en çok 12,5 MHz).</p></div>`;

// ---- Ölçüm defteri: etkin föyün oturumu ----
const foyBul = id => V.foyler.find(f => f.id === id);
function yeniOturum(f) { return { satirlar: f ? f.tablolar.map(t => t.satirlar.map(r => t.sutunlar.map((_, i) => r[i] ?? null))) : [], tablo: 0, satir: 0, olcumler: [], goruntuler: [], cevap: [], adim: [], not: '' }; }
function oturum(id = V.aktif) { return V.oturumlar[id] ||= yeniOturum(foyBul(id)); }
function etkinlestir(id) {
  V.aktif = id; const f = foyBul(id); oturum();
  if (f?.kanal) { S.net = { 1: f.kanal[1] || 'CH1', 2: f.kanal[2] || 'CH2' }; S.on = { 1: true, 2: !!f.kanal[2] }; osiloGonder(); }
  if (f?.dmm) metre.net = f.dmm;
  sahne(); sakla(); cizDefter(); cizDeney(); cizOsiloKumanda(); cizMetre();
}
/** Yalnızca benzetimde: sanal devreyi seçili föye uydurur. */
function sahne() {
  if (!kart.demo) return; const f = foyBul(V.aktif), b = f?.benzetim || {}, o = oturum();
  kart.sahne.devre = b.devre || { tur: 'lp', R: 10e3, C: 100e-9 }; Object.assign(kart.sahne, b.satir ? b.satir(o.satirlar[0]?.[o.satir] || [0]) : { V: 3.296, I: 0, R: 9950 });
}
HAZIR_FOYLER.forEach(h => { const f = foyBul(h.id); if (f) f.benzetim = h.benzetim; });
const sutunAdi = s => s.ad + (s.birim ? ` (${s.birim})` : '');
const hucre = v => v == null || v === '' ? '' : typeof v === 'number' ? trSayi(+v.toFixed(Math.abs(v) >= 100 ? 1 : Math.abs(v) >= 10 ? 2 : 3)) : String(v);
function satirDeger(t, r) { const d = {}; t.sutunlar.forEach((s, i) => { d[String.fromCharCode(65 + i)] = s.tur === 'hesap' ? hesapla(s.formul, d) : r[i]; }); return Object.values(d); }
const satirDolu = (t, r) => t.sutunlar.every((s, i) => s.tur !== 'olcum' || r[i] != null);
const dolulukOrani = (f, o) => { let d = 0, n = 0; f.tablolar.forEach((t, k) => o.satirlar[k].forEach(r => t.sutunlar.forEach((s, i) => { if (s.tur === 'olcum') { n++; if (r[i] != null) d++; } }))); return [d, n]; };
/** Canlı değer, son dört görüntünün ortalaması. */
function canliOku(src) {
  const [k, a] = src.split('.'); if (k === 'dmm') return metreOku(a);
  const d = osilo.gecmis.map(g => k === 'oran' ? g.oran?.[a] : g[k[2]]?.[a]).filter(v => v != null); return d.length ? d.reduce((x, y) => x + y, 0) / d.length : null;
}
const CARPAN = { mV: 1e3, mA: 1e3, 'µA': 1e6, 'kΩ': 1e-3, kHz: 1e-3 };
async function satirOlc() {
  const f = foyBul(V.aktif); if (!f || ui.mesgul || !kartHazir()) return;
  const o = oturum(), t = f.tablolar[o.tablo], r = o.satirlar[o.tablo][o.satir], src = t.sutunlar.filter(s => s.tur === 'olcum').map(s => s.kaynak), osl = src.some(s => !s.startsWith('dmm'));
  if (osl && !gen.out) { bildir('Jeneratör çıkışı kapalı.', { eylem: 'Çıkışı aç ve ölç', fn: () => { cikisAyarla(true); satirOlc(); } }); return; }
  ui.mesgul = true; cizDefter();
  try {
    for (let i = 0; i < t.sutunlar.length; i++) {
      if (t.sutunlar[i].tur === 'freq' && Math.abs(gen.hz - r[i] * ({ kHz: 1e3 }[t.sutunlar[i].birim] || 1)) > .05) frekansAyarla(r[i] * ({ kHz: 1e3 }[t.sutunlar[i].birim] || 1));
      if (t.sutunlar[i].tur === 'wave') { const w = Object.keys(DALGA).find(k => DALGA[k] === r[i]); if (w && w !== gen.wave && !await dalgaAyarla(w)) return; }
    }
    if (osl) {
      if (src.some(s => /^(ch1|oran)/.test(s))) S.on[1] = true; if (src.some(s => /^(ch2|oran)/.test(s))) S.on[2] = true;
      otoAyar(); if (!await bekleKare(6)) { bildir('Osiloskoptan görüntü gelmedi. Bağlantıyı kontrol et.', { tur: 'hata' }); return; }
    } else await bekle(600);
    const eksik = [];
    t.sutunlar.forEach((s, i) => { if (s.tur !== 'olcum') return; const v = canliOku(s.kaynak); if (v == null || !Number.isFinite(v)) eksik.push(s.ad); else r[i] = s.birim === '°' ? +v.toFixed(1) : +(v * (CARPAN[s.birim] || 1)).toPrecision(4); });
    olay(`${t.ad}: ${o.satir + 1}. satırı ölçtü`);
    if (eksik.length) bildir(`Ölçülemedi: ${eksik.join(', ')}. Sinyali kontrol et.`, { tur: 'hata' });
    else { const s = o.satirlar[o.tablo].findIndex(r => !satirDolu(t, r)); if (s >= 0) o.satir = s; else { const k = f.tablolar.findIndex((t, k) => o.satirlar[k].some(r => !satirDolu(t, r))); if (k >= 0) { o.tablo = k; o.satir = o.satirlar[k].findIndex(r => !satirDolu(f.tablolar[k], r)); } else bildir('Tablo tamam.', { eylem: 'Rapor olarak kaydet', fn: raporKaydet }); } }
  } finally { ui.mesgul = false; sahne(); sakla(); cizDefter(); cizDeney(); cizHoca(); }
}
function olcumEkle(net, buyukluk, v, birim, alet) {
  if (v == null || !Number.isFinite(v)) { bildir('Şu an kaydedilecek bir değer yok.', { tur: 'hata' }); return; }
  const o = oturum(), k = { id: uid(), t: Date.now(), net: net || '—', buyukluk, v, birim, alet }; o.olcumler.push(k); sakla(); cizDefter(); cizHoca(); olay(`${k.net} ${buyukluk}: ${degerYaz(v, birim)} kaydetti`);
  bildir(`${k.net}  ${buyukluk}  ${degerYaz(v, birim)} yazıldı`, { eylem: 'Geri al', fn: () => { o.olcumler = o.olcumler.filter(x => x !== k); sakla(); cizDefter(); } });
}
function goruntuKaydi() {
  if (!osilo.frame) return null; const { dt, mask, pre, frac, trig } = osilo.frame, volts = {};
  for (const c of [1, 2]) if (osilo.volts[c]) volts[c] = osilo.volts[c].map(v => +v.toFixed(3));
  return { id: uid(), t: Date.now(), tur: 'osilo', hz: gen.hz, wave: gen.wave, frame: { dt, mask, pre, frac, trig }, volts, ayar: structuredClone(S), ozet: [1, 2].filter(c => osilo.sonuc[c]).map(c => `${S.net[c]}: ${degerYaz(osilo.sonuc[c].vpp, 'V')}pp, ${degerYaz(osilo.sonuc[c].freq, 'Hz')}`).join('   ') };
}
function goruntuCiz(cv, g, w, h, tema) {
  const c = tuvalHazirla(cv, w, h); if (g.tur === 'bode') bodeCiz(c, w, h, g.nok, { alt: g.alt, ust: g.ust, fc: g.fc, tema }); else osiloCiz(c, w, h, { frame: g.frame, volts: g.volts, ayar: g.ayar, durum: [`${gun(g.t)} ${saat(g.t)}`, '#8296a0'] }, tema);
}
function indir(ad, icerik) { const a = document.createElement('a'); a.href = typeof icerik === 'string' && icerik.startsWith('data:') ? icerik : URL.createObjectURL(icerik); a.download = ad; a.click(); }
function pngIndir(g) { const cv = document.createElement('canvas'); goruntuCiz(cv, g, 1200, 720, 'ekran'); cv.toBlob(b => indir(`osiloskop_${new Date(g.t).toISOString().slice(0, 19).replace(/[:T]/g, '-')}.png`, b)); }

function cizDefter() {
  const f = foyBul(V.aktif), o = oturum(), secenek = V.foyler.filter(x => !x.gizli || x.id === V.aktif).map(x => `<option value="${x.id}" ${x.id === V.aktif ? 'selected' : ''}>${esc(x.ad)}</option>`).join('');
  let satir = '', hap = `<button class="hapYazi" data-a="defter">Defter<small>${o.olcumler.length} ölçüm, ${o.goruntuler.length} görüntü</small></button>`;
  if (f) {
    const t = f.tablolar[o.tablo], r = o.satirlar[o.tablo][o.satir], d = satirDeger(t, r), [dolu, top] = dolulukOrani(f, o), hedef = d[0], ilk = t.sutunlar[0], ayar = t.sutunlar.some(s => s.tur === 'freq' || s.tur === 'wave');
    const etiket = `${hucre(hedef)}${ilk.birim ? ' ' + ilk.birim : ''}`, btn = `<button class="d ana" data-a="satirOlc" ${ui.mesgul ? 'disabled' : ''}>${ui.mesgul ? 'Ölçülüyor…' : ayar ? 'Ayarla ve ölç' : 'Ölç ve yaz'}</button>`;
    satir = `<section class="satirKart"><header><button class="ok" data-a="satirGit" data-v="-1" aria-label="Önceki satır">‹</button><div><b>${esc(ilk.tur === 'net' ? '' : ilk.ad + ' = ')}${esc(etiket)}</b><small>${esc(t.ad)}, satır ${o.satir + 1} / ${o.satirlar[o.tablo].length}</small></div><button class="ok" data-a="satirGit" data-v="1" aria-label="Sonraki satır">›</button></header>
      <dl>${t.sutunlar.map((s, i) => i === 0 ? '' : `<dt>${esc(sutunAdi(s))}</dt><dd class="${s.tur === 'olcum' ? 'murekkep' : ''}">${esc(hucre(d[i])) || '<span class="bos">boş</span>'}</dd>`).join('')}</dl>${btn}<div class="doluluk"><i style="width:${top ? dolu / top * 100 : 0}%"></i></div><small>${dolu} / ${top} ölçüm yazıldı</small></section>`;
    hap = `<button class="hapYazi" data-a="defter">${esc(etiket)}<small>satır ${o.satir + 1} / ${o.satirlar[o.tablo].length}, ${dolu} / ${top} yazıldı</small></button>${dolu === top && !ui.mesgul ? '<button class="d ana" data-a="rapor">Raporu kaydet</button>' : btn}`;
  }
  $('#defter').innerHTML = `<header class="defterBas"><h2>Ölçüm defteri</h2><button class="d kucuk kapat" data-a="defter">Kapat</button><select data-d="aktif" aria-label="Etkin deney"><option value="serbest">Serbest ölçüm</option>${secenek}</select></header><div class="defterIc">${satir}
    <h3>Net ölçümleri</h3>${o.olcumler.length ? `<table class="netTablo"><tbody>${o.olcumler.map(m => `<tr><th><input value="${esc(m.net)}" data-d="olcumNet" data-v="${m.id}" aria-label="Net adı" list="netler"></th><td>${esc(m.buyukluk)}</td><td class="murekkep">${degerYaz(m.v, m.birim)}</td><td><button class="sil" data-a="olcumSil" data-v="${m.id}" aria-label="${esc(m.net)} ${esc(m.buyukluk)} ölçümünü sil">×</button></td></tr>`).join('')}</tbody></table>` : '<p class="ipucu">Osiloskop veya multimetrede bir değere dokun, net adıyla buraya yazılır.</p>'}
    <button class="d kucuk" data-a="elleEkle">Elle ölçüm ekle</button>
    <h3>Görüntüler</h3><div class="kucukler">${o.goruntuler.map(g => `<figure><button data-a="gorAc" data-v="${g.id}" aria-label="Görüntüyü aç"><canvas data-g="${g.id}"></canvas></button><figcaption>${saat(g.t)}<button class="sil" data-a="gorSil" data-v="${g.id}" aria-label="Görüntüyü sil">×</button></figcaption></figure>`).join('') || '<p class="ipucu">Henüz görüntü yok.</p>'}</div></div>
    <footer><button class="d ana" data-a="rapor">Rapor olarak kaydet</button></footer>`;
  $('#hap').innerHTML = hap;
  o.goruntuler.forEach(g => goruntuCiz($(`#defter [data-g="${g.id}"]`), g, 140, 84, 'ekran'));
  $('#netler').innerHTML = [...new Set([...(f?.netler || ['VOUT', 'V_PEAK', 'V_HALF', 'VC']), S.net[1], S.net[2], ...o.olcumler.map(m => m.net)])].map(n => `<option value="${esc(n)}">`).join('');
}

// ---- Deney föyleri ve raporlar ----
const tabloHtml = (f, o, { elle = false, secili = false } = {}) => f.tablolar.map((t, k) => `<div class="tabloKutu"><h3>${esc(t.ad)}</h3><div class="kaydir"><table class="olcum"><thead><tr>${t.sutunlar.map(s => `<th>${esc(s.ad)}${s.birim ? `<small>${esc(s.birim)}</small>` : ''}</th>`).join('')}</tr></thead><tbody>${o.satirlar[k].map((r, i) => {
  const d = satirDeger(t, r); return `<tr class="${secili && o.tablo === k && o.satir === i ? 'secili' : ''}" ${secili ? `data-a="satirSec" data-v="${k},${i}"` : ''}>${t.sutunlar.map((s, j) => s.tur === 'olcum' ? `<td class="murekkep">${elle ? `<input inputmode="decimal" value="${esc(hucre(d[j]))}" data-d="hucre" data-v="${k},${i},${j}" aria-label="${esc(sutunAdi(s))}, satır ${i + 1}">` : esc(hucre(d[j]))}</td>` : `<td>${esc(hucre(d[j]))}</td>`).join('')}</tr>`; }).join('')}</tbody></table></div></div>`).join('');
const liste = (a, tur = 'ul') => a?.length ? `<${tur}>${a.map(x => `<li>${esc(x)}</li>`).join('')}</${tur}>` : '';
function cizDeney() {
  const k = $('#s-deney'); if (k.contains(document.activeElement) && document.activeElement.tagName === 'TEXTAREA') return;
  if (ui.rapor) { k.innerHTML = raporGorunum(ui.rapor); raporResimleri(k); return; }
  const f = ui.foyAcik && foyBul(ui.foyAcik);
  if (f) {
    const o = oturum(f.id), et = V.aktif === f.id;
    k.innerHTML = `<div class="ustSatir"><button class="d kucuk" data-a="foyKapat">‹ Deneyler</button><div class="grup sag"><button class="d kucuk" data-a="foySifirla">Ölçümleri temizle</button>${et ? '' : `<button class="d ana" data-a="foyBasla" data-v="${f.id}">Bu deneye başla</button>`}</div></div>
    <article class="foy"><h1>${esc(f.ad)}</h1><p class="amac">${esc(f.amac)}</p><div class="foyIki"><div>${f.malzeme?.length ? '<h3>Malzeme</h3>' + liste(f.malzeme) : ''}</div><div>${f.devre ? '<h3>Devre</h3>' + devreSvg(f.devre) : ''}</div></div>
    ${f.adimlar?.length ? `<h3>Yapılacaklar</h3><ol class="adimlar">${f.adimlar.map((a, i) => `<li><label><input type="checkbox" data-d="adim" data-v="${i}" ${o.adim[i] ? 'checked' : ''}><span>${esc(a)}</span></label></li>`).join('')}</ol>` : ''}
    ${tabloHtml(f, o, { elle: et, secili: et })}${et ? '<p class="ipucu">Satıra dokunup “Ayarla ve ölç” veya “Ölç ve yaz”a bas. Mavi hücrelere elle de yazabilirsin.</p>' : ''}
    ${f.sorular?.length ? `<h3>Sorular</h3>${f.sorular.map((s, i) => `<label class="soru"><span>${i + 1}. ${esc(s)}</span><textarea rows="2" data-d="cevap" data-v="${i}">${esc(o.cevap[i] || '')}</textarea></label>`).join('')}` : ''}
    <label class="soru"><span>Sonuç ve yorum</span><textarea rows="3" data-d="not">${esc(o.not)}</textarea></label></article>${et ? '<div class="dugmeler"><button class="d ana" data-a="rapor">Rapor olarak kaydet</button></div>' : ''}`;
    return;
  }
  const sek = `<div class="ustSatir"><div class="secim buyuk"><button data-a="deneyAlt" data-v="foyler" aria-pressed="${ui.deneyAlt === 'foyler'}">Deneyler</button><button data-a="deneyAlt" data-v="raporlar" aria-pressed="${ui.deneyAlt === 'raporlar'}">Raporlar (${V.raporlar.length})</button></div></div>`;
  if (ui.deneyAlt === 'raporlar') { k.innerHTML = sek + raporListesi(); return; }
  k.innerHTML = sek + `<div class="foyListe">${V.foyler.filter(f => !f.gizli).map(f => { const o = V.oturumlar[f.id], [d, n] = o ? dolulukOrani(f, o) : [0, 0]; return `<button data-a="foyAc" data-v="${f.id}">${devreSvg(f.devre)}<span><b>${esc(f.ad)}</b><small>${esc(f.alet || '')}${f.sure ? `, ${f.sure} dakika` : ''}</small>${V.aktif === f.id ? '<em>Etkin</em>' : ''}${d ? `<em class="sade">${d} / ${n} yazıldı</em>` : ''}</span></button>`; }).join('')}</div>`;
}
const raporListesi = () => V.raporlar.length ? `<ul class="raporListe">${V.raporlar.map(r => `<li><button data-a="raporAc" data-v="${r.id}"><b>${esc(r.ad)}</b><small>${esc(r.ogr.ad)}${r.ogr.no ? `, ${esc(r.ogr.no)}` : ''}, ${gun(r.t)} ${saat(r.t)}</small></button><em class="${r.incelendi ? 'tamam' : ''}">${r.incelendi ? 'İncelendi' : 'Bekliyor'}</em></li>`).join('')}</ul>` : '<p class="bosDurum">Kaydedilmiş rapor yok. Bir deneyi doldurup “Rapor olarak kaydet”e bas.</p>';
async function raporKaydet() {
  const f = foyBul(V.aktif), o = oturum(), [d, n] = f ? dolulukOrani(f, o) : [1, 1];
  if (!f && !o.olcumler.length && !o.goruntuler.length) { bildir('Raporlanacak ölçüm yok.', { tur: 'hata' }); return; }
  const c = await pencere('Rapor olarak kaydet', `${d < n ? `<p class="uyari">Tabloda ${n - d} boş ölçüm var. Rapor böyle de kaydedilir.</p>` : ''}<label>Ad soyad<input name="ad" required value="${esc(V.ogr.ad)}" autocomplete="name"></label><label>Öğrenci numarası<input name="no" value="${esc(V.ogr.no)}" inputmode="numeric"></label>${f ? '' : '<label>Rapor başlığı<input name="baslik" value="Serbest ölçüm"></label>'}`);
  if (!c) return; V.ogr = { ad: c.ad, no: c.no }; const { benzetim, ...foy } = f || {};
  const r = { id: uid(), t: Date.now(), ad: f ? f.ad : c.baslik || 'Serbest ölçüm', ogr: V.ogr, foy: f ? structuredClone(foy) : null, o: structuredClone(o), hocaNot: '', incelendi: false };
  V.raporlar.unshift(r); sakla(); olay(`“${r.ad}” raporunu kaydetti`); ui.rapor = r.id; ui.defterAcik = false; git('deney'); bildir('Rapor kaydedildi. Hoca da görebilir.');
}
function raporHtml(r) {
  const f = r.foy, o = r.o, bode = f?.tablolar.map((t, k) => t.grafik === 'bode' ? bodeNoktalari(t, o.satirlar[k]) : []).find(a => a.length > 2);
  return `<article class="rapor"><header><div><h1>${esc(r.ad)}</h1><p>Deney raporu</p></div><dl><dt>Ad soyad</dt><dd>${esc(r.ogr.ad)}</dd><dt>Numara</dt><dd>${esc(r.ogr.no || '—')}</dd><dt>Tarih</dt><dd>${gun(r.t)}</dd></dl></header>
  ${f ? `<section><h2>Amaç</h2><p>${esc(f.amac)}</p></section>${f.devre ? `<section><h2>Devre</h2>${devreSvg(f.devre)}</section>` : ''}<section><h2>Ölçümler</h2>${tabloHtml(f, o)}</section>` : ''}
  ${bode ? '<section class="bolme"><h2>Grafik</h2><img data-bode alt="Ölçülen noktalardan Bode grafiği"></section>' : ''}
  ${o.olcumler.length ? `<section><h2>Net ölçümleri</h2><table class="olcum yazili"><thead><tr><th>Net</th><th>Büyüklük</th><th>Ölçülen</th><th>Alet</th><th>Saat</th></tr></thead><tbody>${o.olcumler.map(m => `<tr><td>${esc(m.net)}</td><td>${esc(m.buyukluk)}</td><td class="murekkep">${degerYaz(m.v, m.birim)}</td><td>${esc(m.alet)}</td><td>${saat(m.t)}</td></tr>`).join('')}</tbody></table></section>` : ''}
  ${o.goruntuler.length ? `<section><h2>Ekran görüntüleri</h2><div class="raporGor">${o.goruntuler.map((g, i) => `<figure><img data-gor="${i}" alt="Ekran görüntüsü ${i + 1}"><figcaption>Şekil ${i + 1}. ${esc(g.ozet)}</figcaption></figure>`).join('')}</div></section>` : ''}
  ${f?.sorular?.length ? `<section><h2>Sorular</h2>${f.sorular.map((s, i) => `<div class="cevap"><b>${i + 1}. ${esc(s)}</b><p>${esc(o.cevap[i] || 'Yanıtlanmadı.')}</p></div>`).join('')}</section>` : ''}
  ${o.not ? `<section><h2>Sonuç ve yorum</h2><p>${esc(o.not)}</p></section>` : ''}${r.hocaNot ? `<section class="hocaNot"><h2>Hocanın notu</h2><p>${esc(r.hocaNot)}</p></section>` : ''}</article>`;
}
function bodeNoktalari(t, satirlar) {
  const k = t.sutunlar.findIndex(s => s.birim === 'dB'), z = t.sutunlar.findIndex(s => s.birim === '°');
  return satirlar.map(r => satirDeger(t, r)).filter(d => d[k] != null && d[z] != null).map(d => ({ f: d[0], db: d[k], faz: d[z] }));
}
function raporResimleri(kok, r = V.raporlar.find(x => x.id === ui.rapor)) {
  const cv = document.createElement('canvas');
  $$('[data-gor]', kok).forEach(i => { goruntuCiz(cv, r.o.goruntuler[i.dataset.gor], 760, 430, 'kagit'); i.src = cv.toDataURL('image/png'); });
  $$('[data-bode]', kok).forEach(i => { const nok = r.foy.tablolar.map((t, k) => t.grafik === 'bode' ? bodeNoktalari(t, r.o.satirlar[k]) : []).find(a => a.length > 2), f = nok.map(n => n.f); bodeCiz(tuvalHazirla(cv, 760, 430), 760, 430, nok, { alt: 10 ** Math.floor(Math.log10(Math.min(...f))), ust: 10 ** Math.ceil(Math.log10(Math.max(...f))), tema: 'kagit' }); i.src = cv.toDataURL('image/png'); });
}
function raporGorunum(id) {
  const r = V.raporlar.find(x => x.id === id);
  return `<div class="ustSatir"><button class="d kucuk" data-a="raporKapat">‹ Raporlar</button><div class="grup sag"><button class="d" data-a="raporSil" data-v="${id}">Sil</button><button class="d ana" data-a="pdf" data-v="${id}">PDF indir</button></div></div>
  ${ui.hoca ? `<section class="inceleme"><label>Hocanın notu<textarea rows="2" data-d="hocaNot" data-v="${id}">${esc(r.hocaNot)}</textarea></label><button class="d ${r.incelendi ? '' : 'ana'}" data-a="incele" data-v="${id}">${r.incelendi ? 'İncelenmedi yap' : 'İncelendi olarak işaretle'}</button></section>` : ''}<div class="kagit">${raporHtml(r)}</div>`;
}
async function pdf(id) {
  const r = V.raporlar.find(x => x.id === id), b = $('#baski'); b.innerHTML = raporHtml(r); raporResimleri(b, r); await Promise.all($$('img', b).map(i => i.decode().catch(() => 0)));
  const eski = document.title; document.title = `${r.ad} - ${r.ogr.ad}`; print(); document.title = eski;
}

// ---- Hoca ekranı ----
function cizOlaylar() { const k = $('#olaylar'); if (k) k.innerHTML = ui.olaylar.map(e => `<li><time>${saat(e.t)}</time><b class="${e.kim === 'Hoca' ? 'h' : ''}">${e.kim}</b> ${esc(e.metin)}</li>`).join('') || '<li>Henüz işlem yok.</li>'; }
function cizHoca() {
  const k = $('#s-hoca'); if (ui.sayfa !== 'hoca') return;
  const sek = `<div class="ustSatir"><div class="secim buyuk">${[['canli', 'Canlı izle'], ['foyler', 'Föyler'], ['raporlar', `Raporlar (${V.raporlar.length})`], ['ag', 'Ağ']].map(([v, a]) => `<button data-a="hocaAlt" data-v="${v}" aria-pressed="${ui.hocaAlt === v}">${a}</button>`).join('')}</div></div>`;
  if (ui.hocaAlt === 'raporlar') k.innerHTML = sek + raporListesi();
  else if (ui.hocaAlt === 'foyler') k.innerHTML = ui.duzen ? foyDuzenle() : sek + `<div class="ustSatir"><p class="ipucu">Yayındaki föyler öğrencinin Deneyler ekranında görünür.</p><button class="d ana" data-a="foyYeni">Yeni föy</button></div><ul class="raporListe">${V.foyler.map(f => `<li><button data-a="foyDuzen" data-v="${f.id}"><b>${esc(f.ad)}</b><small>${f.tablolar.length} tablo, ${f.sorular?.length || 0} soru</small></button><em class="${f.gizli ? '' : 'tamam'}">${f.gizli ? 'Gizli' : 'Yayında'}</em><button class="d kucuk" data-a="foyGizle" data-v="${f.id}">${f.gizli ? 'Yayınla' : 'Gizle'}</button><button class="d kucuk" data-a="foyKopya" data-v="${f.id}">Kopyala</button></li>`).join('')}</ul>`;
  else if (ui.hocaAlt === 'ag') k.innerHTML = sek + `<div class="agKart"><section><h3>Setin kendi ağı</h3><p class="ipucu">Her zaman açıktır, internet gerekmez.</p><dl><dt>Ağ adı</dt><dd>WIFI_AG_ADI</dd><dt>Adres</dt><dd>http://192.168.4.1</dd></dl></section><section><h3>Var olan Wi-Fi’ye katıl</h3><p class="ipucu">Ev ya da telefon ağına bağlanınca cihazının interneti kesilmez. Kart bağlandığında etkinleşir.</p><button class="d" disabled>Ağları tara</button></section></div>`;
  else {
    const f = foyBul(V.aktif), o = oturum();
    k.innerHTML = sek + `<div class="canli"><div>${genSerit()}<div class="ekranKutu"><canvas id="hocaEkran" aria-label="Öğrencinin osiloskop ekranı"></canvas></div><div class="ucKart canliOku">${['ch1.vpp', 'ch2.vpp', 'oran.phase', 'dmm.V', 'dmm.I'].map(s => `<div><span>${KAYNAKLAR[s][0]}</span><b data-src="${s}">—</b></div>`).join('')}</div></div>
      <div><h2>${esc(f ? f.ad : 'Serbest ölçüm')}</h2>${f ? tabloHtml(f, o, { secili: true }) : ''}${o.olcumler.length ? `<h3>Net ölçümleri</h3><table class="netTablo"><tbody>${o.olcumler.map(m => `<tr><th>${esc(m.net)}</th><td>${esc(m.buyukluk)}</td><td class="murekkep">${degerYaz(m.v, m.birim)}</td></tr>`).join('')}</tbody></table>` : ''}<h3>Son işlemler</h3><ul id="olaylar"></ul></div></div>`;
    cizOlaylar(); cizGen(); cizEkran(); cizOkumalar();
  }
}
function foyDuzenle() {
  const f = ui.duzen, t = f.tablolar[0], alan = (ad, et, v, n = 0) => `<label>${et}${n ? `<textarea rows="${n}" data-d="fd" data-v="${ad}">${esc(v)}</textarea>` : `<input data-d="fd" data-v="${ad}" value="${esc(v)}">`}</label>`;
  return `<div class="ustSatir"><button class="d kucuk" data-a="foyDuzenKapat">Vazgeç</button><div class="grup sag">${foyBul(f.id) ? '<button class="d" data-a="foySil">Föyü sil</button>' : ''}<button class="d ana" data-a="foyKaydet">Föyü kaydet</button></div></div>
  <div class="duzenle">${alan('ad', 'Deneyin adı', f.ad)}${alan('amac', 'Amaç', f.amac, 2)}<div class="foyIki">${alan('malzeme', 'Malzeme (her satıra bir tane)', (f.malzeme || []).join('\n'), 4)}${alan('adimlar', 'Yapılacaklar (her satıra bir adım)', (f.adimlar || []).join('\n'), 4)}</div>
  ${alan('tad', 'Tablonun adı', t.ad)}<h3>Sütunlar</h3><div class="kaydir"><table class="sutunlar"><thead><tr><th></th><th>Başlık</th><th>Birim</th><th>Tür</th><th>Kaynak veya formül</th><th></th></tr></thead><tbody>${t.sutunlar.map((s, i) => `<tr><td>${String.fromCharCode(65 + i)}</td><td><input data-d="fs" data-v="${i},ad" value="${esc(s.ad)}" aria-label="Başlık"></td><td><input data-d="fs" data-v="${i},birim" value="${esc(s.birim || '')}" size="4" aria-label="Birim"></td><td><select data-d="fs" data-v="${i},tur" aria-label="Tür">${Object.entries(TURLER).map(([k, a]) => `<option value="${k}" ${k === s.tur ? 'selected' : ''}>${a}</option>`).join('')}</select></td><td>${s.tur === 'olcum' ? `<select data-d="fs" data-v="${i},kaynak" aria-label="Kaynak">${Object.entries(KAYNAKLAR).map(([k, a]) => `<option value="${k}" ${k === s.kaynak ? 'selected' : ''}>${a[0]}${a[1] ? ` (${a[1]})` : ''}</option>`).join('')}</select>` : s.tur === 'hesap' ? `<input data-d="fs" data-v="${i},formul" value="${esc(s.formul || '')}" placeholder="20*log10(C/B)" aria-label="Formül">` : '<span class="ipucu">satırlardan gelir</span>'}</td><td><button class="sil" data-a="sutunSil" data-v="${i}" aria-label="Sütunu sil">×</button></td></tr>`).join('')}</tbody></table></div><button class="d kucuk" data-a="sutunEkle">Sütun ekle</button>
  ${alan('satirlar', `Satırlar: ${t.sutunlar.filter(s => !['olcum', 'hesap'].includes(s.tur)).map(s => s.ad).join(' ; ') || 'her satır için bir çizgi'} (her satıra bir ölçüm, değerleri ; ile ayır)`, t.satirlar.map(r => t.sutunlar.map((s, i) => ['olcum', 'hesap'].includes(s.tur) ? null : hucre(r[i])).filter(x => x !== null).join(' ; ')).join('\n'), 6)}${alan('sorular', 'Sorular (her satıra bir tane)', (f.sorular || []).join('\n'), 3)}</div>`;
}
const satirCoz = (t, metin) => metin.split('\n').filter(s => s.trim()).map(s => { const p = s.split(';').map(x => x.trim()); let k = 0; return t.sutunlar.map(c => { if (['olcum', 'hesap'].includes(c.tur)) return null; const x = p[k++] ?? '', n = parseSayi(x); return n != null && c.tur !== 'net' ? n : x || null; }); });

// ---- Eylemler ----
function cizHat() {
  const r = $('#rozet'), [ad, sinif] = kart.demo ? ['Benzetim', ''] : !kart.bagli ? ['ESP yok', 'kotu'] : kart.bekliyor ? ['Bağlanıyor', ''] : !kart.stmVar ? ['STM32 yok', 'kotu'] : kart.esp.AD?.startsWith('TEST') ? ['Bağlı, test verisi', 'iyi'] : ['Bağlı', 'iyi'];
  r.textContent = ad; r.className = 'durumRozet ' + sinif;
  const k = $('#hatListe'); if (!k) return;
  const e = kart.esp, bozuk = e.CRC - kart.taban?.CRC || 0, kayip = e.KAYIP - kart.taban?.KAYIP || 0, satir = (a, b, iyi) => `<dt>${a}</dt><dd class="${iyi == null ? '' : iyi ? 'iyi' : 'kotu'}">${esc(b)}</dd>`;
  k.innerHTML = satir('Tarayıcı ↔ ESP32', kart.bagli ? 'Bağlı' : 'Bağlı değil', kart.bagli) + satir('ESP32 ↔ STM32', kart.stmVar ? 'Bağlı' : !kart.bagli || kart.bekliyor ? 'Bilinmiyor' : 'Ses yok', kart.stmVar || (!kart.bagli || kart.bekliyor ? null : false)) + satir('STM32 yazılımı', e.AD || '—')
    + satir('Komut gidiş dönüşü', kart.tur == null ? '—' : `${Math.round(kart.tur)} ms`) + satir('Görüntü gidiş dönüşü', +e.GECIKME ? `${e.GECIKME} ms` : '—') + satir('STM32’den gelen', `${e.KARE || 0} görüntü/sn, ${e.KB || 0} KB/sn`) + satir('Wi-Fi’den giden', `${e.GIDEN || 0} görüntü/sn`) + satir('Telefon sinyali', +e.SINYAL ? `${e.SINYAL.replace('-', '−')} dBm` : '—')
    + satir('Bozuk paket', bozuk, !bozuk) + satir('Kayıp paket', kayip, !kayip) + satir('Bağlı tarayıcı', e.ISTEMCI || '0');
  $('#hatIpucu').textContent = !kart.bagli ? 'Telefon WIFI_AG_ADI ağından çıkmış olabilir. Ağa yeniden bağlan, “internet yok” uyarısında bağlı kal de ve mobil veriyi kapat.' : kart.bekliyor ? 'Bağlantı kuruluyor.' : !kart.stmVar ? 'D8 → GPIO4, D2 → GPIO5 ve GND tellerini kontrol et. İki veri teli ters takılmış olabilir.' : bozuk || kayip ? 'Sayılar artmaya devam ediyorsa telleri kısalt ve GND’yi sıkı tak.' : 'Hat temiz çalışıyor.';
}
if (!kart.demo) kart.on('durum', ne => {
  // Kart yeni geldiyse osiloskop ve multimetre isteği yeniden gönderilir; jeneratöre dokunulmaz
  if ((ne === 'acildi' || ne === 'stm') && !ded.calis && !ded.panel) { osiloGonder(); kart.send('DMM:1'); metre.son = performance.now(); }
  const t = performance.now();
  if (kart.stmVar && !ded.calis && !ded.panel) {
    // Kart kendi başına susarsa (başka cihaz durdurduysa, komut yolda kaybolduysa) istek yenilenir
    if (S.calis && !S.tek && !S.normal && t - Math.max(osilo.son, osilo.gonderildi || 0) > Math.max(2500, 60000 * TIME_STEPS[S.t])) osiloGonder();
    if (t - (metre.son || 0) > 2500) { metre.ham = {}; metre.son = t; kart.send('DMM:1'); cizMetre(); }
  }
  // Bağlantı yokken eski değerler ekranda kalmaz, deftere de yazılamaz. Durdurulmuş görüntü ise geçerlidir.
  if (!kart.stmVar && !kart.bekliyor && (gen.vpp != null || metre.ham.V != null || osilo.gecmis.length)) {
    gen.vpp = null; gen.warn = 0; if (metre.calis) metre.ham = {};
    if (S.calis) { osilo.sonuc = {}; osilo.oran = null; osilo.gecmis = []; }
    cizGenDeger(); cizOkumalar(); cizMetre();
  }
  const surum = $('meta[name="surum"]')?.content;
  if (surum && kart.esp.SURUM && kart.esp.SURUM !== surum && !ui.surumSoruldu) { ui.surumSoruldu = true; bildir('ESP’deki arayüz yenilenmiş.', { eylem: 'Sayfayı yenile', fn: () => location.reload() }); }
  cizHat();
});
if (!kart.demo) kart.on('diag', d => {
  const k = $('#diagListe'); if (!k) return;
  const hat = v => v === 'OK' ? 'Sağlam' : v === 'GND' ? 'GND’ye kısa devre' : '3,3 V’a kısa devre', satir = (a, b, iyi) => `<dt>${a}</dt><dd class="${iyi ? 'iyi' : 'kotu'}">${b}</dd>`, ads = d.ADS === '1' && d.CFG === '4283';
  k.innerHTML = ['FSYNC', 'SCLK', 'SDATA'].map(h => satir('AD9833 ' + h, hat(d[h]), d[h] === 'OK')).join('') + satir('Jeneratörün ADS1115’i', ads ? 'Çalışıyor' : d.ADS === '1' ? 'Ayarı bozuk' : 'Cevap yok', ads);
});
if (!kart.demo) kart.on('hata', k => bildir({ FREQ_RANGE: 'Frekans 0,1 Hz ile 12,5 MHz arasında olmalı.', SCP_ARG: 'Kart osiloskop ayarını kabul etmedi.', BUSY: 'Bilgisayardaki panel tarama yapıyor, bitince yeniden dene.' }[k] || `Kart komutu kabul etmedi (${k}).`, { tur: 'hata' }));

const eylem = {
  hat: async () => { if (kart.demo) return bildir('Bu ekran benzetim verisiyle çalışıyor. Gerçek kart için ESP’nin ağına bağlanıp 192.168.4.1 adresini aç.'); const p = pencere('Bağlantı testi', '<dl class="hatListe" id="hatListe"></dl><p class="ipucu" id="hatIpucu"></p><button type="button" class="d kucuk" data-a="diag">Jeneratör ve ADS1115’i sına</button><dl class="hatListe" id="diagListe"></dl>', 'Tamam', 'Kapat'); cizHat(); await p; },
  diag: () => { if (kartHazir()) kart.send('DIAG'); },
  sayfa: v => { if (v === 'deney') { ui.rapor = ui.foyAcik = null; } git(v); },
  cikis: () => cikisAyarla(!gen.out), dalga: v => dalgaAyarla(v), hz: v => frekansAyarla(+v),
  adim: v => { const [k, y] = v.split(','); if (k === 't') S.t = clamp(S.t + +y, 0, TIME_STEPS.length - 1); else S.v[k[1]] = clamp(S.v[k[1]] + +y, 0, VOLT_STEPS.length - 1); osiloGonder(); },
  calis: () => { S.calis = !S.calis; S.tek = false; osiloGonder(); }, tek: () => { S.calis = S.tek = true; osiloGonder(); }, oto: otoAyar,
  kanal: v => { if (S.on[v] && !S.on[3 - v]) return; S.on[v] = !S.on[v]; osiloGonder(); }, kuplaj: v => { S.ac[v] = !S.ac[v]; osiloGonder(); },
  tkaynak: () => { if (S.on[1] && S.on[2]) S.kaynak = 3 - tetikKaynagi(S); osiloGonder(); }, tkenar: () => { S.dusen = !S.dusen; osiloGonder(); }, tmod: () => { S.normal = !S.normal; osiloGonder(); },
  torta: () => { const m = osilo.sonuc[tetikKaynagi(S)]; if (m) S.level = +((m.vmax + m.vmin) / 2).toFixed(3); osilo.seviyeT = performance.now() + 1200; osiloGonder(); },
  imlec: v => { S.imlec = v || null; cizOsiloKumanda(); cizEkran(); cizOkumalar(); },
  yaz: v => { const [k, a] = v.split('.'), [ad, birim] = KAYNAKLAR[v]; if (k === 'oran') olcumEkle(`${S.net[2]}/${S.net[1]}`, a === 'phase' ? 'Faz farkı' : 'Kazanç', canliOku(v), birim, 'Osiloskop'); else olcumEkle(S.net[k[2]], OLCULER.find(o => o[0] === a)[1], canliOku(v), birim, `Osiloskop CH${k[2]}`); },
  png: () => { const g = goruntuKaydi(); g ? pngIndir(g) : bildir('Henüz görüntü yok.'); },
  goruntu: () => { const g = goruntuKaydi(); if (!g) return bildir('Henüz görüntü yok.'); oturum().goruntuler.push(g); sakla(); cizDefter(); olay('Ekran görüntüsü ekledi'); bildir('Görüntü deftere eklendi.', { eylem: 'PNG indir', fn: () => pngIndir(g) }); },
  gorAc: async v => { const g = oturum().goruntuler.find(x => x.id === v), s = pencere('Ekran görüntüsü', `<canvas id="gorBuyuk"></canvas><p class="ipucu">${esc(g.ozet)}</p>`, 'PNG indir', 'Kapat'); const w = Math.min(720, innerWidth - 64), cv = $('#gorBuyuk'); cv.style.cssText = `width:${w}px;height:${w * .6}px`; goruntuCiz(cv, g, w, w * .6, 'ekran'); if (await s) pngIndir(g); },
  gorSil: v => { const o = oturum(), g = o.goruntuler.find(x => x.id === v); o.goruntuler = o.goruntuler.filter(x => x !== g); sakla(); cizDefter(); bildir('Görüntü silindi.', { eylem: 'Geri al', fn: () => { o.goruntuler.push(g); sakla(); cizDefter(); } }); },
  kip: v => { metre.kip = v; metre.gec = []; metre.ist = null; cizMetre(); }, metreDur: () => { metre.calis = !metre.calis; cizMetre(); }, metreIst: () => { metre.ist = null; metre.gec = []; cizMetre(); },
  metreYaz: () => { const [ad, b] = KIPLER[metre.kip]; olcumEkle(metre.net, ad, metreOku(metreTur(metre.kip)), b, 'Multimetre'); },
  osiloSifir: async () => {
    if (!osilo.frame || !S.calis || performance.now() - osilo.son > 2000) return bildir('Sıfır ayarı için canlı görüntü gerekli.', { tur: 'hata' });
    if (gen.out) return bildir('Sıfır ayarı için önce jeneratör çıkışını kapat.', { tur: 'hata' });
    if (!await pencere('Sıfır ayarı', '<p>CH1 ve CH2 girişlerini GND’ye bağla. Şu an okunan seviye 0 V sayılacak.</p>', 'Sıfırla')) return;
    const iyi = [], kotu = [], yeni = { ...kalOku('osilo') };
    for (const ch of [1, 2]) { const h = osilo.frame.raw[ch]; if (!h) continue; const o = [...h].sort((a, b) => a - b).slice(10, -10), m = o.reduce((a, b) => a + b, 0) / o.length; if (o[o.length - 1] - o[0] < 60 && Math.abs(m - ZERO_RAW) * LSB_V < .8) { yeni[ch] = +m.toFixed(2); iyi.push('CH' + ch); } else kotu.push('CH' + ch); }
    V.kal.osilo = yeni; sakla(); osiloGonder(); bildir(kotu.length ? `${kotu.join(' ve ')} sıfırlanamadı: girişi GND’ye bağla.` : `${iyi.join(' ve ')} sıfırlandı.`, kotu.length ? { tur: 'hata' } : {});
  },
  metreSifir: () => { const t = metreTur(metre.kip), h = metre.ham[t], s = { V: 1.5, I: .02, R: 10 }[t]; if (!Number.isFinite(h) || Math.abs(h) > s) return bildir(`Sıfırlanmadı: değer sıfırdan çok uzak. ${{ V: 'V ve COM uçlarını birbirine değdir.', I: 'Akım uçları boşta olmalı.', R: 'Ω ve COM uçlarını birbirine değdir.' }[t]}`, { tur: 'hata' }); V.kal[t] = { ...kalOku(t), sifir: h }; sakla(); eylem.metreIst(); bildir('Sıfırlandı.'); },
  metreKal: async () => { const t = metreTur(metre.kip), b = { V: 'V', I: 'mA', R: 'Ω' }[t], c = t === 'I' ? 1000 : 1, k = kalOku(t), taban = metre.ham[t] - (k.sifir || 0); const o = await pencere('Kalibre et', `<label>Diğer multimetre kaç ${b} gösteriyor?<input name="v" inputmode="decimal" required value="${esc(hucre(metreOku(t) * c))}"></label>`, 'Kalibre et'); if (!o) return; const g = parseSayi(o.v) / c / taban; if (!(g >= .8 && g <= 1.25)) return bildir('Kalibre edilmedi: fark çok büyük. Değeri ve bağlantıyı kontrol et.', { tur: 'hata' }); V.kal[t] = { ...kalOku(t), carpan: g }; sakla(); eylem.metreIst(); bildir('Kalibre edildi.'); },
  tara: () => tara(), dedSec: v => { ded.secim = +v; cizDedSonuc(); },
  dedKablo: async () => { if (V.kal.kablo) { delete V.kal.kablo; sakla(); cizDedSonuc(); return bildir('Kablo ayarı silindi.'); } if (await pencere('Kablo ayarı', '<p>J1-1 ve J2-1’i birlikte VOUT’a bağla. İki kanal arasındaki küçük fark ölçülür ve sonraki taramalardan çıkarılır.</p>', 'Ölç')) tara(true); },
  dedYaz: () => { const [ad, v, b] = egriBilgisi(ded.fit)[0]; olcumEkle(`${S.net[2]}/${S.net[1]}`, ad, v, b, 'Dedektif'); for (const e of dedDevre()[1].elemanlar) if (!e.bilinen && e.v != null) olcumEkle(e.ad, 'Bulunan değer', e.v, BIRIM[e.tur], 'Dedektif'); },
  bodeEkle: () => { oturum().goruntuler.push({ id: uid(), t: Date.now(), tur: 'bode', nok: ded.nok.map(n => ({ f: n.f, db: +n.db.toFixed(3), faz: +n.faz.toFixed(2) })), alt: ded.alt, ust: ded.ust, fc: ded.fit?.kose, ozet: `Bode grafiği, ${dedDevre()[1].ad}` }); sakla(); cizDefter(); bildir('Grafik deftere eklendi.'); },
  csv: () => indir('bode.csv', new Blob(['\ufeffFrekans (Hz);Kazanç (dB);Faz (derece)\n' + ded.nok.map(n => [n.f, n.db.toFixed(3), n.faz.toFixed(2)].join(';').replace(/\./g, ',')).join('\n')], { type: 'text/csv' })),
  satirOlc, satirGit: v => { const f = foyBul(V.aktif), o = oturum(); let s = o.satir + +v, t = o.tablo; if (s < 0) { t--; s = o.satirlar[t]?.length - 1; } else if (s >= o.satirlar[t].length) { t++; s = 0; } if (!f.tablolar[t]) return; o.tablo = t; o.satir = s; sahne(); cizDefter(); cizDeney(); },
  satirSec: v => { const o = oturum(); [o.tablo, o.satir] = v.split(',').map(Number); sahne(); $$('#s-deney tr[data-a]').forEach(r => r.classList.toggle('secili', r.dataset.v === v)); cizDefter(); },
  defter: () => { ui.defterAcik = !ui.defterAcik; $('#uyg').classList.toggle('defterAcik', ui.defterAcik); },
  olcumSil: v => { const o = oturum(), i = o.olcumler.findIndex(m => m.id === v), [m] = o.olcumler.splice(i, 1); sakla(); cizDefter(); bildir('Ölçüm silindi.', { eylem: 'Geri al', fn: () => { o.olcumler.splice(i, 0, m); sakla(); cizDefter(); } }); },
  elleEkle: async () => { const c = await pencere('Elle ölçüm ekle', '<label>Net<input name="net" list="netler" required placeholder="VOUT"></label><label>Büyüklük<input name="b" required placeholder="Vpp, akım, direnç"></label><div class="yanyana"><label>Değer<input name="v" inputmode="decimal" required></label><label>Birim<select name="birim"><option>V</option><option value="A">mA</option><option>Ω</option><option>Hz</option><option>°</option><option>dB</option></select></label></div>', 'Ekle'); if (!c) return; const v = parseSayi(c.v); if (v == null) return bildir('Değer sayı olmalı.', { tur: 'hata' }); olcumEkle(c.net, c.b, c.birim === 'A' ? v / 1000 : v, c.birim, 'Elle'); },
  rapor: raporKaydet, raporAc: v => { ui.rapor = v; git('deney'); }, raporKapat: () => { ui.rapor = null; ui.deneyAlt = 'raporlar'; if (ui.hoca && ui.hocaAlt === 'raporlar') git('hoca'); else cizDeney(); }, pdf,
  raporSil: async v => { const r = V.raporlar.find(x => x.id === v); if (!await pencere('Rapor silinsin mi?', `<p>“${esc(r.ad)}” raporu kalıcı olarak silinir.</p>`, 'Raporu sil')) return; V.raporlar = V.raporlar.filter(x => x !== r); sakla(); eylem.raporKapat(); },
  incele: v => { const r = V.raporlar.find(x => x.id === v); r.incelendi = !r.incelendi; sakla(); cizDeney(); },
  deneyAlt: v => { ui.deneyAlt = v; cizDeney(); }, foyAc: v => { ui.foyAcik = v; cizDeney(); $('main').scrollTop = 0; }, foyKapat: () => { ui.foyAcik = null; cizDeney(); }, foyBasla: v => { etkinlestir(v); bildir('Deney başladı. Ölçümler deftere bu deneyle yazılır.'); },
  foySifirla: async () => { if (!await pencere('Ölçümler temizlensin mi?', '<p>Bu deneydeki tablo, görüntü ve yanıtlar silinir. Kaydettiğin raporlar kalır.</p>', 'Temizle')) return; delete V.oturumlar[ui.foyAcik]; sakla(); sahne(); cizDefter(); cizDeney(); },
  hocaGiris: async () => { if (ui.hoca) { ui.hoca = false; ui.duzen = null; cizKimlik(); if (ui.sayfa === 'hoca') git('osilo'); return; } const c = await pencere('Hoca girişi', '<label>Şifre<input name="s" type="password" required autocomplete="off"></label><p class="ipucu">Şifre, uygulama.js içinde ayarlanır.</p>', 'Gir'); if (!c) return; if (c.s !== 'HOCA_SIFRESI') return bildir('Şifre yanlış.', { tur: 'hata' }); ui.hoca = true; cizKimlik(); git('hoca'); },
  hocaAlt: v => { ui.hocaAlt = v; cizHoca(); }, foyDuzen: v => { ui.duzen = structuredClone((({ benzetim, ...f }) => f)(foyBul(v))); cizHoca(); },
  foyYeni: () => { ui.duzen = { id: uid(), ad: 'Yeni deney', amac: '', malzeme: [], adimlar: [], sorular: [], tablolar: [{ ad: 'Ölçümler', sutunlar: [{ ad: 'Net', birim: '', tur: 'net' }, { ad: 'Gerilim', birim: 'V', tur: 'olcum', kaynak: 'dmm.V' }], satirlar: [['VOUT', null]] }] }; cizHoca(); },
  foyKopya: v => { const { benzetim, ...f } = foyBul(v); ui.duzen = structuredClone({ ...f, id: uid(), ad: f.ad + ' (kopya)' }); cizHoca(); }, foyGizle: v => { const f = foyBul(v); f.gizli = !f.gizli; sakla(); cizHoca(); }, foyDuzenKapat: () => { ui.duzen = null; cizHoca(); },
  sutunEkle: () => { ui.duzen.tablolar[0].sutunlar.push({ ad: 'Yeni sütun', birim: 'V', tur: 'olcum', kaynak: 'ch1.vpp' }); ui.duzen.tablolar[0].satirlar.forEach(r => r.push(null)); cizHoca(); }, sutunSil: v => { const t = ui.duzen.tablolar[0]; if (t.sutunlar.length < 2) return; t.sutunlar.splice(+v, 1); t.satirlar.forEach(r => r.splice(+v, 1)); cizHoca(); },
  foyKaydet: async () => { const f = ui.duzen; if (!f.ad.trim() || !f.tablolar[0].satirlar.length) return bildir('Deney adı ve en az bir tablo satırı gerekli.', { tur: 'hata' }); const i = V.foyler.findIndex(x => x.id === f.id); if (i >= 0) { const eski = V.foyler[i]; if (V.oturumlar[f.id] && JSON.stringify(eski.tablolar) !== JSON.stringify(f.tablolar)) { if (!await pencere('Tablo değişti', '<p>Bu föyde yarım kalan tablo ölçümleri silinir. Net ölçümleri, görüntüler ve kaydedilmiş raporlar kalır.</p>', 'Yine de kaydet')) return; Object.assign(V.oturumlar[f.id], { satirlar: yeniOturum(f).satirlar, tablo: 0, satir: 0 }); } f.benzetim = eski.benzetim; V.foyler[i] = f; } else V.foyler.push(f); ui.duzen = null; sakla(); cizHoca(); cizDefter(); cizDeney(); bildir('Föy kaydedildi ve yayında.'); },
  foySil: async () => { const f = ui.duzen; if (!await pencere('Föy silinsin mi?', `<p>“${esc(f.ad)}” föyü ve yarım kalan ölçümleri silinir. Kaydedilmiş raporlar kalır.</p>`, 'Föyü sil')) return; V.foyler = V.foyler.filter(x => x.id !== f.id); delete V.oturumlar[f.id]; if (V.aktif === f.id) V.aktif = 'serbest'; ui.duzen = null; sakla(); cizHoca(); cizDefter(); cizDeney(); },
};
const degisim = {
  frek: (_, e) => { const v = parseSayi(e.value), b = +$('select', e.parentElement).value; e.blur(); v > 0 ? frekansAyarla(v * b) : cizGen(); }, birim: (_, e) => { const v = parseSayi($('input', e.parentElement).value); if (v > 0) frekansAyarla(v * +e.value); }, kaydir: (_, e) => frekansAyarla(10 ** +e.value),
  kanalNet: (v, e) => { S.net[v] = e.value.trim() || 'CH' + v; cizOsiloKumanda(); cizDefter(); }, metreNet: (_, e) => { metre.net = e.value.trim(); }, dedTur: (_, e) => { ded.tur = e.value; const d = $('#dDeger'); d.value = ded.deger = { R: '10k', C: '100n', L: '10m', '': '' }[e.value]; d.disabled = !e.value; cizDedSonuc(); }, dedDeger: (_, e) => { ded.deger = e.value; cizDedSonuc(); },
  aktif: (_, e) => etkinlestir(e.value), olcumNet: (v, e) => { oturum().olcumler.find(m => m.id === v).net = e.value.trim() || '—'; sakla(); },
  hucre: (v, e) => { const [k, i, j] = v.split(',').map(Number), o = oturum(), n = parseSayi(e.value); if (e.value.trim() && n == null) { bildir('Hücreye sayı yaz.', { tur: 'hata' }); e.value = hucre(o.satirlar[k][i][j]); return; } o.satirlar[k][i][j] = n; sakla(); const t = foyBul(V.aktif).tablolar[k], d = satirDeger(t, o.satirlar[k][i]); t.sutunlar.forEach((s, c) => { if (s.tur === 'hesap') e.closest('tr').children[c].textContent = hucre(d[c]); }); cizDefter(); },
  adim: (v, e) => { oturum(ui.foyAcik).adim[v] = e.checked; sakla(); }, cevap: (v, e) => { oturum(ui.foyAcik).cevap[v] = e.value; sakla(); }, not: (_, e) => { oturum(ui.foyAcik).not = e.value; sakla(); }, hocaNot: (v, e) => { V.raporlar.find(r => r.id === v).hocaNot = e.value; sakla(); },
  fd: (v, e) => { const f = ui.duzen, l = e.value.split('\n').map(s => s.trim()).filter(Boolean); if (v === 'tad') f.tablolar[0].ad = e.value; else if (v === 'satirlar') f.tablolar[0].satirlar = satirCoz(f.tablolar[0], e.value); else f[v] = ['malzeme', 'adimlar', 'sorular'].includes(v) ? l : e.value; },
  fs: (v, e) => { const [i, k] = v.split(','), s = ui.duzen.tablolar[0].sutunlar[i]; s[k] = e.value; if (k === 'tur') { if (e.value === 'olcum') s.kaynak ||= 'ch1.vpp'; ui.duzen.tablolar[0].satirlar.forEach(r => { if (['olcum', 'hesap'].includes(e.value)) r[i] = null; }); cizHoca(); } if (k === 'formul' && e.value && !/^[-+*/^().,\dA-Za-z\s]+$/.test(e.value)) bildir('Formülde yalnızca sütun harfleri, sayılar, + − * / ^ ve log10, sqrt, abs, atan kullan.', { tur: 'hata' }); },
};
document.addEventListener('click', e => { const b = e.target.closest('[data-a]'); if (!b || b.disabled) return; if (b.tagName === 'TR' && e.target.tagName === 'INPUT') { eylem.satirSec(b.dataset.v); return; } eylem[b.dataset.a](b.dataset.v, b); });
document.addEventListener('change', e => { const b = e.target.closest('[data-d]'); if (b) degisim[b.dataset.d](b.dataset.v, e.target); });
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches('input[data-d]')) e.target.blur(); });

// ---- Kabuk ----
const SIMGE = { osilo: 'M3 12h3l2-7 4 14 3-10 2 3h4', metre: 'M4 17a8 8 0 1 1 16 0M12 17l4-6', dedektif: 'M10.5 4a6.5 6.5 0 1 0 0 13a6.5 6.5 0 0 0 0-13M15.5 15.5L21 21', jen: 'M3 12c2-8 5-8 9 0s7 8 9 0', deney: 'M6 3h12v18H6zM9 8h6M9 12h6M9 16h3', hoca: 'M3 5h18v11H3zM8 21h8M12 16v5' };
const SAYFALAR = [['osilo', 'Osiloskop'], ['metre', 'Multimetre'], ['dedektif', 'Dedektif'], ['jen', 'Jeneratör'], ['deney', 'Deneyler'], ['hoca', 'Hoca ekranı']];
$('#uyg').innerHTML = `<header id="ust"><strong>Deney Seti</strong><button class="durumRozet" data-a="hat" id="rozet"></button><span id="hiz"></span><span class="bosluk"></span><button class="d kucuk" data-a="hocaGiris" id="hocaBtn"></button></header>
  <nav id="gezinme" aria-label="Bölümler">${SAYFALAR.map(([k, ad]) => `<button data-a="sayfa" data-v="${k}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${SIMGE[k]}"/></svg><span>${ad}</span></button>`).join('')}</nav>
  <main>${SAYFALAR.map(([k]) => `<section class="sayfa" id="s-${k}" hidden>${{ osilo: osiloSayfa, metre: metreSayfa, dedektif: dedSayfa, jen: genSayfa }[k]?.() || ''}</section>`).join('')}</main>
  <aside id="defter" aria-label="Ölçüm defteri"></aside><div id="hap"></div><datalist id="netler"></datalist>`;
function cizKimlik() { $('#hocaBtn').textContent = ui.hoca ? 'Hocadan çık' : 'Hoca girişi'; $('#uyg').classList.toggle('hoca', ui.hoca); }
function git(s) {
  ui.sayfa = s; $$('.sayfa').forEach(e => e.hidden = e.id !== 's-' + s); $$('#gezinme button').forEach(b => b.setAttribute('aria-current', b.dataset.v === s ? 'page' : 'false'));
  const u = $('#uyg'); u.dataset.sayfa = s; u.classList.toggle('defterAcik', ui.defterAcik); $('main').scrollTop = 0;
  cizGen(); cizOsiloKumanda(); cizMetre(); cizBode(); cizDeney(); cizHoca(); cizEkran();
}
const bodeCv = $('#bode'); bodeCv.addEventListener('pointermove', e => { ded.fareX = e.clientX - bodeCv.getBoundingClientRect().left; cizBode(); }); bodeCv.addEventListener('pointerleave', () => { ded.fareX = null; cizBode(); });
new ResizeObserver(() => { cizEkran(); cizBode(); }).observe($('main'));
ekranHareketleri(); cizKimlik();
if (V.aktif !== 'serbest' && !foyBul(V.aktif)) V.aktif = 'serbest';
etkinlestir(V.aktif); git('osilo'); cizHat();
if (kart.demo) { gen.out = true; kart.send('OUT:1'); cizGen(); otoAyar(); }
