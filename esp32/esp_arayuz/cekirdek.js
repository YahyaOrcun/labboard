/* Ortak yardımcılar, osiloskop matematiği ve çizimler.
   Matematik python_arayüz/osiloskop.py dosyasından birebir aktarıldı. */
'use strict';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const uid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 6);

// ---- Sayı yazımı (Türkçe ondalık virgül) ----
const trSayi = s => String(s).replace('.', ',').replace(/^-/, '−');
function parseSayi(t) {
  const s = String(t).trim().replace('−', '-').replace(',', '.');
  if (s === '' || !/^[-+]?\d*\.?\d*(e[-+]?\d+)?$/i.test(s)) return null;
  const v = Number(s);
  return Number.isFinite(v) ? v : null;
}
function anlamli(v, d = 3) {
  let s = Number(v).toPrecision(d);
  if (s.includes('e')) s = String(Math.round(v));
  if (s.includes('.')) s = s.replace(/\.?0+$/, '');
  return trSayi(s);
}
function eng(v, birim, d = 3) {
  if (v == null || !Number.isFinite(v)) return '—';
  if (v === 0) return `0 ${birim}`;
  const kat = [[1e6, 'M'], [1e3, 'k'], [1, ''], [1e-3, 'm'], [1e-6, 'µ'], [1e-9, 'n'], [1e-12, 'p']];
  const [s, on] = kat.find(([s]) => Math.abs(v) >= s * 0.9995) || kat[kat.length - 1];
  return `${anlamli(v / s, d)} ${on}${birim}`;
}
/** Ölçülen değeri birimine göre yazar: canlı göstergeler titremesin diye basamak sabittir. */
function degerYaz(v, birim) {
  if (v == null) return '—';
  if (!Number.isFinite(v)) return 'OL';
  const sabit = n => { const s = v.toFixed(n); return trSayi(Number(s) === 0 ? s.replace('-', '') : s); };
  if (birim === 'V') return `${sabit(Math.abs(v) < 1 ? 3 : 2)} V`;
  if (birim === 'A') return `${trSayi((v * 1000).toFixed(2))} mA`;
  if (birim === 'Hz') return eng(v, 'Hz', 4);
  if (birim === 'Ω') return eng(v, 'Ω', 4);
  if (birim === 'F' || birim === 'H') return eng(v, birim);
  if (birim === '°') return `${sabit(1)}°`;
  if (birim === 'dB') return `${sabit(2)} dB`;
  return trSayi(v.toFixed(3)) + (birim ? ` ${birim}` : '');
}

// ---- Föydeki hesap sütunları: "20*log10(C/B)" ----
function hesapla(ifade, degisken) {
  const tk = String(ifade).replace(/,/g, '.').match(/\d+\.?\d*|[a-z][a-z0-9]*|[A-Z]|[-+*/^()]/g) || [];
  const fn = { log10: Math.log10, sqrt: Math.sqrt, abs: Math.abs, atan: x => Math.atan(x) * 180 / Math.PI };
  let i = 0;
  const topla = () => { let v = carp(); while (tk[i] === '+' || tk[i] === '-') v = tk[i++] === '+' ? v + carp() : v - carp(); return v; };
  const carp = () => { let v = us(); while (tk[i] === '*' || tk[i] === '/') v = tk[i++] === '*' ? v * us() : v / us(); return v; };
  const us = () => { if (tk[i] === '-') { i++; return -us(); } const v = atom(); if (tk[i] === '^') { i++; return Math.pow(v, us()); } return v; };
  const atom = () => {
    const t = tk[i++];
    if (t === undefined) return NaN;
    if (t === '(') { const v = topla(); if (tk[i++] !== ')') return NaN; return v; }
    if (/^\d/.test(t)) return Number(t);
    if (t === 'pi') return Math.PI;
    if (fn[t]) { if (tk[i++] !== '(') return NaN; const v = topla(); if (tk[i++] !== ')') return NaN; return fn[t](v); }
    if (/^[A-Z]$/.test(t)) { const v = degisken[t]; return v == null || v === '' ? NaN : Number(v); }
    return NaN;
  };
  const v = topla();
  return i === tk.length && Number.isFinite(v) ? v : null;
}

// ---- Osiloskop giriş katı ----
const R_IN = 1e6, R_UP = 3e5, R_DOWN = 4.1e5, ADC_REF = 3.3, ADC_MAX = 4095;
const G_SUM = 1 / R_IN + 1 / R_UP + 1 / R_DOWN;
const LSB_V = ADC_REF / ADC_MAX * R_IN * G_SUM;
const ZERO_RAW = ADC_MAX / R_UP / G_SUM;
const CLOCK_HZ = 72e6, SAMPLES = 500, MIN_TICKS = 36;
/** İki kanalda CH2, CH1'den bu kadar saniye sonra örneklenir; eşikler main.c ile aynıdır. */
const TEMIZ_TICKS = 400, ch2Kayma = dt => { const t = Math.round(dt * CLOCK_HZ); return (t >= TEMIZ_TICKS ? 194 : t >= 160 ? 74 : 32) / CLOCK_HZ; };
const VOLT_STEPS = [0.05, 0.1, 0.2, 0.5, 1, 2, 5];
const TIME_STEPS = [5e-6, 1e-5, 2e-5, 5e-5, 1e-4, 2e-4, 5e-4, 1e-3, 2e-3, 5e-3, 1e-2, 2e-2, 5e-2, 0.1];
const MIN_SIGNAL_V = 5 * LSB_V;

const zamani = (f, i, ch) => (i - f.pre + f.frac) * f.dt + (ch === 2 && f.mask === 3 ? ch2Kayma(f.dt) : 0);
const sirasi = (f, t, ch) => (t - (ch === 2 && f.mask === 3 ? ch2Kayma(f.dt) : 0)) / f.dt + f.pre - f.frac;

function hizala(f, kaynak, seviye) {
  f.frac = 0;
  const s = f.raw[kaynak];
  if (!f.trig || !s) return;
  const a = s[f.pre - 1], b = s[f.pre];
  if (a !== b) f.frac = clamp((b - seviye) / (b - a), 0, 1);
}
function kesisimler(v) {
  let hi = -Infinity, lo = Infinity;
  for (const x of v) { if (x > hi) hi = x; if (x < lo) lo = x; }
  if (hi - lo < MIN_SIGNAL_V) return [];
  const mid = (hi + lo) / 2, hyst = (hi - lo) * 0.15, out = [];
  let armed = false, alt = 0;
  for (let i = 0; i < v.length; i++) {
    if (v[i] < mid - hyst) armed = true;
    if (v[i] < mid) alt = i;
    else if (armed && v[i] > mid + hyst) {
      out.push(alt + (mid - v[alt]) / (v[alt + 1] - v[alt]));
      armed = false;
    }
  }
  return out;
}
function olc(v, dt) {
  const c = kesisimler(v);
  let w = v, freq = null;
  if (c.length >= 2) {
    freq = (c.length - 1) / ((c[c.length - 1] - c[0]) * dt);
    const p = v.slice(Math.round(c[0]), Math.round(c[c.length - 1]));
    if (p.length) w = p;
  }
  const max = Math.max(...v), min = Math.min(...v);
  return {
    vpp: max - min, vmax: max, vmin: min,
    mean: w.reduce((a, x) => a + x, 0) / w.length,
    rms: Math.sqrt(w.reduce((a, x) => a + x * x, 0) / w.length), freq, kes: c,
  };
}
function kazancFaz(f, v1, v2, m1) {
  const c = m1.kes;
  if (c.length < 2) return null;
  const a = Math.round(c[0]), b = Math.round(c[c.length - 1]), w = 2 * Math.PI * m1.freq;
  const parca = [[1, v1], [2, v2]].map(([ch, v]) => {
    let ort = 0, re = 0, im = 0;
    for (let i = a; i < b; i++) ort += v[i];
    ort /= b - a;
    for (let i = a; i < b; i++) {
      const t = w * zamani(f, i, ch);
      re += (v[i] - ort) * Math.cos(t);
      im -= (v[i] - ort) * Math.sin(t);
    }
    return [re * 2 / (b - a), im * 2 / (b - a)];
  });
  const [[r1, i1], [r2, i2]] = parca, m = r1 * r1 + i1 * i1;
  if (Math.sqrt(m) < MIN_SIGNAL_V / 2 || Math.hypot(r2, i2) < LSB_V / 2) return null;
  const re = (r2 * r1 + i2 * i1) / m, im = (i2 * r1 - r2 * i1) / m, g = Math.hypot(re, im);
  return { gain: g, db: 20 * Math.log10(g), phase: Math.atan2(im, re) * 180 / Math.PI };
}
function sincAra(v, x) {
  const taban = Math.floor(x);
  if (Math.abs(x - Math.round(x)) < 1e-9) return v[Math.round(x)];
  let t = 0, w = 0;
  for (let k = Math.max(0, taban - 7); k < Math.min(v.length, taban + 9); k++) {
    const d = x - k, q = Math.sin(Math.PI * d) / (Math.PI * d) * (0.5 + 0.5 * Math.cos(Math.PI * d / 9));
    t += v[k] * q; w += q;
  }
  return t / w;
}

// ---- Çizim renkleri: cihaz ekranı ve kâğıt ----
const TEMA = {
  ekran: { zemin: '#0b1114', izgara: '#1d2a30', eksen: '#35474f', yazi: '#c9d6db', soluk: '#8296a0', ch: { 1: '#ffd84a', 2: '#4fd8ff' }, tetik: '#ff9f45', imlec: '#c9a6ff', uyari: '#ff8f8a', isilti: true },
  kagit: { zemin: '#ffffff', izgara: '#dfe4e8', eksen: '#a9b4bc', yazi: '#17212b', soluk: '#5b6975', ch: { 1: '#b26a00', 2: '#1c5cab' }, tetik: '#b26a00', imlec: '#6b3fa0', uyari: '#b3261e', isilti: false },
};
const YAZI = (px, kalin) => `${kalin ? 600 : 400} ${px}px Bahnschrift, "DIN Alternate", "Roboto Condensed", system-ui, sans-serif`;

const GENIS = 280;      // Bundan dar çizimler (küçük resimler) etiketsizdir
/** Ekran, küçük resim, PNG ve rapor aynı çizimi kullanır. g = {frame, volts, ayar, durum} */
function osiloCiz(c, W, H, g, temaAdi = 'ekran') {
  const T = TEMA[temaAdi], a = g.ayar, buyuk = W > GENIS, dar = W < 480;
  const kx = buyuk ? 20 : 8, ust = buyuk ? 26 : 8, alt = buyuk ? 26 : 8;
  const X0 = kx, Y0 = ust, AW = W - 2 * kx, AH = H - ust - alt;
  const X = d => X0 + (d + 5) / 10 * AW, Y = d => Y0 + (4 - d) / 8 * AH;
  c.fillStyle = T.zemin; c.fillRect(0, 0, W, H);
  c.lineWidth = 1; c.strokeStyle = T.izgara; c.beginPath();
  for (let i = -5; i <= 5; i++) { const x = Math.round(X(i)) + .5; c.moveTo(x, Y0); c.lineTo(x, Y0 + AH); }
  for (let i = -4; i <= 4; i++) { const y = Math.round(Y(i)) + .5; c.moveTo(X0, y); c.lineTo(X0 + AW, y); }
  c.stroke();
  c.strokeStyle = T.eksen; c.beginPath();
  c.moveTo(Math.round(X(0)) + .5, Y0); c.lineTo(Math.round(X(0)) + .5, Y0 + AH);
  c.moveTo(X0, Math.round(Y(0)) + .5); c.lineTo(X0 + AW, Math.round(Y(0)) + .5);
  c.stroke();

  const tb = TIME_STEPS[a.t], f = g.frame;
  c.save(); c.beginPath(); c.rect(X0, Y0, AW, AH); c.clip();
  c.lineJoin = c.lineCap = 'round';
  for (const ch of [2, 1]) {
    const v = g.volts[ch];
    if (!f || !v || !a.on[ch]) continue;
    const ilk = sirasi(f, (-5 - a.hpos) * tb, ch), son = sirasi(f, (5 - a.hpos) * tb, ch);
    const lo = Math.max(0, Math.floor(ilk)), hi = Math.min(v.length - 1, Math.ceil(son));
    if (hi - lo < 1) continue;
    c.beginPath();
    const nokta = (i, val, bas) => {
      const x = X(zamani(f, i, ch) / tb + a.hpos), y = Y(val / VOLT_STEPS[a.v[ch]] + a.pos[ch]);
      bas ? c.moveTo(x, y) : c.lineTo(x, y);
    };
    if (son - ilk < 250) {
      const p = Math.max(0, ilk), q = Math.min(v.length - 1, son);
      for (let k = 0; k <= 500; k++) { const i = p + (q - p) * k / 500; nokta(i, sincAra(v, i), k === 0); }
    } else for (let i = lo; i <= hi; i++) nokta(i, v[i], i === lo);
    c.strokeStyle = T.ch[ch];
    if (T.isilti) { c.globalAlpha = .2; c.lineWidth = 6; c.stroke(); c.globalAlpha = 1; }
    c.lineWidth = buyuk ? 2 : 1.5; c.stroke();
  }
  c.restore();
  if (!buyuk) return { X, Y };

  c.textBaseline = 'middle';
  for (const ch of [1, 2]) {
    if (!a.on[ch]) continue;
    const y = Y(clamp(a.pos[ch], -4, 4));
    c.fillStyle = T.ch[ch]; c.beginPath();
    c.moveTo(1, y - 8); c.lineTo(11, y - 8); c.lineTo(18, y); c.lineTo(11, y + 8); c.lineTo(1, y + 8); c.fill();
    c.fillStyle = T.zemin; c.font = YAZI(11, true); c.textAlign = 'center'; c.fillText(ch, 7, y + .5);
  }
  const kaynak = tetikKaynagi(a), sev = a.level / VOLT_STEPS[a.v[kaynak]] + a.pos[kaynak], ty = Y(clamp(sev, -4, 4));
  c.fillStyle = T.tetik; c.beginPath();
  c.moveTo(X0 + AW + 2, ty); c.lineTo(W - 1, ty - 8); c.lineTo(W - 1, ty + 8); c.fill();
  const tx = X(clamp(a.hpos, -5, 5));
  c.beginPath(); c.moveTo(tx, Y0 + 8); c.lineTo(tx - 6, Y0); c.lineTo(tx + 6, Y0); c.fill();
  if (g.seviyeCizgisi) {
    c.strokeStyle = T.tetik; c.setLineDash([5, 4]); c.beginPath(); c.moveTo(X0, ty); c.lineTo(X0 + AW, ty); c.stroke(); c.setLineDash([]);
  }
  if (a.imlec) {
    c.strokeStyle = T.imlec; c.lineWidth = 1.4; c.setLineDash([6, 4]); c.beginPath();
    for (const d of a.imlecler[a.imlec]) {
      if (a.imlec === 'zaman') { c.moveTo(X(d), Y0); c.lineTo(X(d), Y0 + AH); } else { c.moveTo(X0, Y(d)); c.lineTo(X0 + AW, Y(d)); }
    }
    c.stroke(); c.setLineDash([]);
  }
  c.font = YAZI(dar ? 12 : 13, true); c.textAlign = 'left';
  const ustY = Y0 / 2, altY = H - alt / 2;
  if (g.durum) { c.fillStyle = temaAdi === 'kagit' ? T.soluk : g.durum[1]; c.fillText(g.durum[0], X0, ustY); }
  c.textAlign = 'right'; c.fillStyle = T.tetik;
  c.fillText(`Tetik CH${kaynak} ${a.dusen ? '↓' : '↑'} ${eng(a.level, 'V')}`, X0 + AW, ustY);
  c.fillStyle = T.yazi; c.fillText(`${eng(tb, 's')}/böl`, X0 + AW, altY);
  c.textAlign = 'left';
  let x = X0;
  for (const ch of [1, 2]) if (a.on[ch]) {
    const t = `${dar ? '' : (a.net[ch] || 'CH' + ch) + '  '}${eng(VOLT_STEPS[a.v[ch]], 'V')}/böl${a.ac[ch] ? ' AC' : ''}`;
    c.fillStyle = T.ch[ch]; c.fillText(t, x, altY); x += c.measureText(t).width + (dar ? 12 : 22);
  }
  if (g.tasma) { c.textAlign = 'center'; c.fillStyle = T.uyari; c.fillText('Giriş ölçüm sınırını aşıyor', W / 2, Y0 + 18); }
  return { X, Y };
}
const tetikKaynagi = a => a.on[a.kaynak] ? a.kaynak : a.on[1] ? 1 : 2;

/** Bode: kazanç ve faz ayrı panellerde. nok = [{f, db, faz}], egri = f => {db, faz} */
function bodeCiz(c, W, H, nok, { alt = 10, ust = 1e5, egri = null, fareX = null, tema = 'ekran', fc = null } = {}) {
  const T = TEMA[tema], sol = 50, sag = 14, AW = W - sol - sag;
  c.fillStyle = T.zemin; c.fillRect(0, 0, W, H);
  const h1 = (H - 74) * .55, p1 = { y: 24, h: h1 }, p2 = { y: 24 + h1 + 26, h: (H - 74) * .45 };
  const X = f => sol + Math.log(f / alt) / Math.log(ust / alt) * AW;
  const sinir = (d, enAz, adim) => {
    if (!d.length) return enAz;
    let lo = Math.min(...d), hi = Math.max(...d);
    lo = Math.floor((lo - adim * .1) / adim) * adim; hi = Math.ceil((hi + adim * .1) / adim) * adim;
    return [Math.min(lo, enAz[1] - adim), Math.max(hi, enAz[1])];
  };
  const db = sinir(nok.map(n => n.db), [-40, 0], 10), fz = sinir(nok.map(n => n.faz), [-90, 0], 45);
  const koseler = [].concat(fc ?? []).filter(f => f > alt && f < ust);
  c.textBaseline = 'middle'; c.lineWidth = 1;
  const panel = (p, [lo, hi], adim, baslik, birim, anahtar, renk) => {
    const Y = v => p.y + p.h - (v - lo) / (hi - lo) * p.h;
    c.strokeStyle = T.izgara; c.beginPath();
    for (let d = Math.floor(Math.log10(alt)); d <= Math.log10(ust); d++) for (let k = 1; k < 10; k++) {
      const f = k * 10 ** d; if (f < alt * .999 || f > ust * 1.001 || (k > 1 && tema === 'kagit')) continue;
      c.moveTo(X(f), p.y); c.lineTo(X(f), p.y + p.h);
    }
    c.font = YAZI(11); c.fillStyle = T.soluk; c.textAlign = 'right';
    for (let v = lo; v <= hi + .01; v += adim) { c.moveTo(sol, Y(v)); c.lineTo(sol + AW, Y(v)); c.fillText(trSayi(v), sol - 7, Y(v)); }
    c.stroke();
    c.textAlign = 'left'; c.font = YAZI(12, true); c.fillStyle = T.yazi; c.fillText(`${baslik} (${birim})`, sol, p.y - 11);
    if (egri && nok.length) {
      c.strokeStyle = T.imlec; c.lineWidth = 2; c.beginPath();
      for (let i = 0; i <= 200; i++) { const f = alt * (ust / alt) ** (i / 200), y = Y(clamp(egri(f)[anahtar], lo, hi)); i ? c.lineTo(X(f), y) : c.moveTo(X(f), y); }
      c.stroke();
    }
    for (const fc of koseler) {
      c.strokeStyle = T.eksen; c.lineWidth = 1; c.setLineDash([4, 4]); c.beginPath(); c.moveTo(X(fc), p.y); c.lineTo(X(fc), p.y + p.h); c.stroke(); c.setLineDash([]);
    }
    for (const n of nok) {
      c.beginPath(); c.arc(X(n.f), Y(n[anahtar]), 4, 0, 7); c.fillStyle = renk; c.fill();
      c.lineWidth = 2; c.strokeStyle = T.zemin; c.stroke(); c.lineWidth = 1;
    }
  };
  panel(p1, db, db[1] - db[0] > 60 ? 20 : 10, 'Kazanç', 'dB', 'db', T.ch[2]);
  panel(p2, fz, 45, 'Faz', '°', 'faz', T.tetik);
  c.font = YAZI(11); c.fillStyle = T.soluk;
  for (let d = Math.ceil(Math.log10(alt)); d <= Math.log10(ust) + .001; d++) {
    c.textAlign = d === Math.round(Math.log10(ust)) ? 'right' : 'center'; c.fillText(eng(10 ** d, 'Hz'), X(10 ** d), H - 10);
  }
  c.fillStyle = T.yazi; c.font = YAZI(12, true);
  koseler.forEach((f, i) => { const sagda = X(f) > W - 100; c.textAlign = sagda ? 'right' : 'left'; c.fillText(eng(f, 'Hz'), X(f) + (sagda ? -6 : 6), p1.y + 10 + 15 * i); });
  if (fareX != null && nok.length) {
    const n = nok.reduce((a, b) => Math.abs(X(b.f) - fareX) < Math.abs(X(a.f) - fareX) ? b : a);
    c.strokeStyle = T.soluk; c.beginPath(); c.moveTo(X(n.f), p1.y); c.lineTo(X(n.f), p2.y + p2.h); c.stroke();
    const t = `${eng(n.f, 'Hz')}   ${degerYaz(n.db, 'dB')}   ${degerYaz(n.faz, '°')}`;
    c.font = YAZI(12, true); const w = c.measureText(t).width + 16, bx = clamp(X(n.f) - w / 2, sol, W - sag - w);
    c.fillStyle = T.yazi; c.beginPath(); c.roundRect(bx, p2.y - 23, w, 21, 4); c.fill();
    c.fillStyle = T.zemin; c.textAlign = 'left'; c.fillText(t, bx + 8, p2.y - 12);
  }
}

function tuvalHazirla(cv, w, h) {
  const k = Math.min(2, window.devicePixelRatio || 1);
  if (cv.width !== Math.round(w * k) || cv.height !== Math.round(h * k)) { cv.width = Math.round(w * k); cv.height = Math.round(h * k); }
  const c = cv.getContext('2d'); c.setTransform(k, 0, 0, k, 0, 0); return c;
}
/** "10k", "4k7", "100n", "2,2m" */
function elemanDegeri(t) {
  const m = String(t).trim().replace(',', '.').match(/^(\d+\.?\d*)\s*([pnuµmkM]?)(\d*)\s*(?:Ω|ohm|F|H)?$/i);
  if (!m) return null;
  const kat = { p: 1e-12, n: 1e-9, u: 1e-6, 'µ': 1e-6, m: 1e-3, '': 1, k: 1e3, K: 1e3, M: 1e6 }[m[2]] ?? null;
  const v = kat && Number(m[3] ? `${m[1]}.${m[3]}` : m[1]) * kat;
  return v > 0 ? v : null;
}
