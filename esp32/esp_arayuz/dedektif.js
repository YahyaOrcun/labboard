/* Devre dedektifinin hesap kısmı. python_arayüz/dedektif_analiz.py ile aynı yöntem: sinüs oturtma, sekiz model, eleman değerleri. */
'use strict';

const YUK_R = R_IN + 1 / (1 / R_UP + 1 / R_DOWN);        // Osiloskop kartının devreye bindirdiği yük
const DED = { sizinti: .01, taban: .003, zayif: .004, ch1: .1, enCok: 6, ek: 24 };
const ln = Math.log, ex = Math.exp, PI2 = 2 * Math.PI;

// ---- Karmaşık sayı: [gerçel, sanal] ----
const kCarp = (a, b) => [a[0] * b[0] - a[1] * b[1], a[0] * b[1] + a[1] * b[0]];
const kBol = (a, b) => { const m = b[0] * b[0] + b[1] * b[1]; return [(a[0] * b[0] + a[1] * b[1]) / m, (a[1] * b[0] - a[0] * b[1]) / m]; };
const kBoy = a => Math.hypot(a[0], a[1]), kFaz = a => Math.atan2(a[1], a[0]) * 180 / Math.PI;

/** Küçük doğrusal denklem takımı; tekilse null. */
function coz(A, b) {
  const n = b.length, m = A.map((r, i) => [...r, b[i]]), x = new Array(n).fill(0);
  for (let c = 0; c < n; c++) {
    let p = c; for (let r = c + 1; r < n; r++) if (Math.abs(m[r][c]) > Math.abs(m[p][c])) p = r;
    if (Math.abs(m[p][c]) < 1e-14) return null;
    [m[c], m[p]] = [m[p], m[c]];
    for (let r = c + 1; r < n; r++) { const k = m[r][c] / m[c][c]; for (let j = c; j <= n; j++) m[r][j] -= k * m[c][j]; }
  }
  for (let r = n - 1; r >= 0; r--) { let t = m[r][n]; for (let j = r + 1; j < n; j++) t -= m[r][j] * x[j]; x[r] = t / m[r][r]; }
  return x;
}
/** Bilinen frekansta sinüs + DC + yavaş kayma oturtur: { tepe: karmaşık, kalan: RMS } */
function sinusOturt(v, t, f) {
  const n = v.length, span = t[n - 1] - t[0], orta = (t[n - 1] + t[0]) / 2, w = PI2 * f;
  const s = t.map(x => [Math.cos(w * x), Math.sin(w * x), 1, (x - orta) / span]), A = [0, 1, 2, 3].map(() => [0, 0, 0, 0]), b = [0, 0, 0, 0];
  for (let k = 0; k < n; k++) for (let i = 0; i < 4; i++) { b[i] += s[k][i] * v[k]; for (let j = 0; j < 4; j++) A[i][j] += s[k][i] * s[k][j]; }
  const x = coz(A, b); if (!x) return { tepe: [0, 0], kalan: 0 };
  let k2 = 0; for (let k = 0; k < n; k++) { let y = v[k]; for (let i = 0; i < 4; i++) y -= x[i] * s[k][i]; k2 += y * y; }
  return { tepe: [x[0], -x[1]], kalan: Math.sqrt(k2 / n) };
}
/** Bir nokta için örnekleme aralığı; kanalların karıştığı kısa aralıklara inmez, harmoniklerin sinüsün üstüne katlandığı aralıkları atlar. */
function taramaAraligi(f) {
  let t = Math.round((f < 20 ? 2.2 : 4.2) / f / SAMPLES * CLOCK_HZ); if (t >= TEMIZ_TICKS) return Math.min(t, 720000);
  for (t = TEMIZ_TICKS; f * t / CLOCK_HZ > .1; t++) { let r = f * t / CLOCK_HZ % 1; r = Math.min(r, 1 - r); if (r >= .1 && r <= .4 && [1 / 6, 1 / 4, 1 / 3].every(k => Math.abs(r - k) > .02)) break; }
  return t;
}
/** AD9833'ün gerçekte ürettiği frekans (adım 0,093 Hz). */
const ddsHz = f => Math.round(f * 2 ** 28 / 25e6) * 25e6 / 2 ** 28;
/** Tek görüntüden CH1 ve CH2 sinüsleri. */
function dedOku(kare, f) {
  const d = [1, 2].map(ch => sinusOturt(kare.raw[ch].map(r => r * LSB_V), kare.raw[ch].map((_, i) => zamani(kare, i, ch)), f));
  const v1 = kBoy(d[0].tepe), v2 = kBoy(d[1].tepe);
  return { v1, v2, kalan: d[0].kalan, h: v1 > 1e-6 ? kBol(d[1].tepe, d[0].tepe) : [0, 0], tasti: [1, 2].some(ch => kare.raw[ch].some(r => r <= 1 || r >= ADC_MAX - 1)) };
}
/** İki görüntü aynı sonucu veriyorsa devre yerleşmiştir. */
const dedUyar = (a, b) => Math.hypot(a.h[0] - b.h[0], a.h[1] - b.h[1]) <= .015 * kBoy(a.h) + DED.taban / Math.max(a.v1, 1e-6);
const dedNokta = (f, h, v1, v2, oturdu = true) => ({ f, h, v1, v2, oturdu, zayif: v2 < DED.zayif, db: 20 * Math.log10(Math.max(kBoy(h), 1e-6)), faz: kFaz(h) });

function taramaNoktalari(alt, ust, dekat) {
  const n = Math.max(1, Math.round(Math.log10(ust / alt) * dekat)), out = [];
  for (let i = 0; i <= n; i++) { const f = Math.round(alt * (ust / alt) ** (i / n) * 10) / 10; if (!out.length || f > out[out.length - 1]) out.push(f); }
  return out;
}
/** Eğrinin sert kıvrıldığı yerlere (rezonans) eklenecek frekanslar. */
function siklastir(nok, enCok) {
  const ist = [];
  for (let i = 1; i < nok.length; i++) {
    const a = nok[i - 1], b = nok[i]; if (a.zayif && b.zayif) continue;
    const don = kBoy(a.h) && kBoy(b.h) ? Math.abs(kFaz(kBol(b.h, a.h))) : 0, p = Math.max(don / 28, Math.abs(a.db - b.db) / 9), o = Math.round(Math.sqrt(a.f * b.f) * 10) / 10;
    if (p > 1 && b.f / a.f > 1.015 && a.f < o && o < b.f) ist.push([p, o]);
  }
  return ist.sort((a, b) => b[0] - a[0]).slice(0, enCok).map(x => x[1]).sort((a, b) => a - b);
}
/** Kablo ayarındaki kanal farkını çıkarır. ref: [[f, gerçel, sanal], …] */
function kabloDuzelt(nok, ref) {
  if (!ref?.length) return nok;
  const ara = f => {
    if (f <= ref[0][0]) return ref[0].slice(1);
    for (let i = 1; i < ref.length; i++) if (f <= ref[i][0]) { const [a, b] = [ref[i - 1], ref[i]], k = ln(f / a[0]) / ln(b[0] / a[0]); return [a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k]; }
    return ref[ref.length - 1].slice(1);
  };
  return nok.map(n => dedNokta(n.f, kBol(n.h, ara(n.f)), n.v1, n.v2, n.oturdu));
}

// ---- Modeller (parametrelerin hepsi doğal logaritma) ----
const ikinci = (p, f) => { const x = f / ex(p[1]); return [x, [1 - x * x, x / ex(p[2])]]; };
const MODEL = {
  flat: [1, p => [ex(p[0]), 0]],
  lp1: [2, (p, f) => kBol([ex(p[0]), 0], [1, f / ex(p[1])])],
  hp1: [2, (p, f) => kBol([ex(p[0]), 0], [1, -ex(p[1]) / f])],
  shelf: [3, (p, f) => kBol([ex(p[0]), ex(p[0]) * f / ex(p[1])], [1, f / ex(p[2])])],
  lp2: [3, (p, f) => kBol([ex(p[0]), 0], ikinci(p, f)[1])],
  hp2: [3, (p, f) => { const [x, d] = ikinci(p, f); return kBol([-ex(p[0]) * x * x, 0], d); }],
  bp2: [3, (p, f) => { const [x, d] = ikinci(p, f); return kBol([0, ex(p[0]) * x / ex(p[2])], d); }],
  notch: [4, (p, f) => { const [x, d] = ikinci(p, f), k = ex(p[0]); return kBol([k * (1 - x * x), k * ex(p[3]) * x / ex(p[2])], d); }],
};
function kalanlar(ad, p, veri) {
  const out = [], m = MODEL[ad][1];
  for (const [f, h, s] of veri) {
    const o = kBol(m(p, f), h), b = kBoy(o);
    if (b > 0 && Number.isFinite(b)) out.push(ln(b) / s, Math.atan2(o[1], o[0]) / s); else out.push(20 / s, 20 / s);
  }
  out.push(Math.max(0, p[0] - .05) / .03);                 // Pasif devre yükseltmez
  if (ad === 'notch') out.push(Math.max(0, p[3]) / .03 + Math.max(0, -5 - p[3]));
  return out;
}
const kareTop = r => { let t = 0; for (const x of r) t += x * x; return t; };
/** Levenberg-Marquardt: verilen başlangıçtan en iyi parametrelere iner. */
function iyilestir(ad, p, veri) {
  let r = kalanlar(ad, p, veri), bedel = kareTop(r), son = 1e-2; const n = p.length;
  for (let tur = 0; tur < 40; tur++) {
    const J = p.map((_, i) => { const q = [...p]; q[i] += 1e-5; return kalanlar(ad, q, veri).map((b, k) => (b - r[k]) / 1e-5); });
    const A = J.map(a => J.map(b => a.reduce((t, x, k) => t + x * b[k], 0))), g = J.map(a => -a.reduce((t, x, k) => t + x * r[k], 0));
    let ilerledi = false;
    for (let d = 0; d < 8; d++) {
      const adim = coz(A.map((s, i) => s.map((x, j) => x + (i === j ? son * (A[i][i] + 1e-9) : 0))), g);
      if (adim && Math.max(...adim.map(Math.abs)) < 4) {
        const q = p.map((x, i) => x + adim[i]), r2 = kalanlar(ad, q, veri), b2 = kareTop(r2);
        if (b2 < bedel) { ilerledi = bedel - b2 > 1e-6 * bedel + 1e-9; p = q; r = r2; bedel = b2; son = Math.max(1e-9, son / 5); break; }
      }
      son *= 6;
    }
    if (!ilerledi) break;
  }
  return [p, bedel, n];
}
function baslangiclar(ad, veri) {
  const g = veri.map(d => ln(kBoy(d[1]))), tepe = Math.max(...g), lo = ln(veri[0][0]), hi = ln(veri[veri.length - 1][0]);
  const izgara = Array.from({ length: 15 }, (_, i) => lo - 1 + (hi - lo + 2) * i / 14); izgara.push(ln(veri[g.indexOf(tepe)][0]), ln(veri[g.indexOf(Math.min(...g))][0]));
  if (ad === 'flat') return [[tepe]];
  if (ad === 'lp1' || ad === 'hp1') return izgara.map(x => [tepe, x]);
  const seyrek = izgara.filter((_, i) => i % 2 === 0);
  if (ad === 'shelf') return seyrek.flatMap(x => seyrek.filter(y => y !== x).map(y => [g[0], x, y]));
  const out = []; for (const k of new Set([tepe, 0])) for (const x of izgara) for (const q of [.2, .45, 1, 3, 12]) out.push([Math.min(k, 0), x, ln(q), ...(ad === 'notch' ? [-3] : [])]);
  return out;
}
/** Eğriye en uygun modeli bulur; yeterli nokta yoksa null. */
function devreyiTani(nok) {
  const veri = nok.filter(n => !n.zayif && kBoy(n.h) >= 1e-6).map(n => { const s = Math.hypot(.02 + .04 * n.f / 1e5, DED.taban / n.v2, DED.sizinti / kBoy(n.h)); return [n.f, n.h, n.oturdu ? s : s * 3]; });
  if (veri.length < 5) return null;
  const say = 2 * veri.length, uyan = Object.keys(MODEL).map(ad => {
    const sirali = baslangiclar(ad, veri).map(s => [kareTop(kalanlar(ad, s, veri)), s]).sort((a, b) => a[0] - b[0]).slice(0, 4);
    const [p, chi, n] = sirali.map(s => iyilestir(ad, s[1], veri)).reduce((a, b) => b[1] < a[1] ? b : a); return { ad, p, chi, n };
  });
  const olcek = Math.max(1, Math.min(...uyan.map(u => u.chi / (say - u.n)))), u = uyan.reduce((a, b) => b.chi / olcek + 9 * b.n < a.chi / olcek + 9 * a.n ? b : a);
  const m = f => MODEL[u.ad][1](u.p, f); let ust = 0, alt = 0;
  for (const [f, h, s] of veri) { const w = 1 / s ** 2; ust += w * (20 * Math.log10(kBoy(m(f)) / kBoy(h))) ** 2; alt += w; }
  const fit = { ad: u.ad, p: u.p, k: ex(u.p[0]), f0: ex(u.p[1] ?? 0), q: ex(u.p[2] ?? 0), farkDb: Math.sqrt(ust / alt), emin: u.chi / say < 6, egri: f => { const h = m(f); return { db: 20 * Math.log10(kBoy(h)), faz: kFaz(h) }; } };
  fit.kose = u.ad === 'flat' ? [] : u.ad === 'shelf' ? [fit.f0, fit.q] : ['lp1', 'hp1', 'notch'].includes(u.ad) || fit.q > .5 ? [fit.f0]
    : (r => [fit.f0 * (1 / (2 * fit.q) - r), fit.f0 * (1 / (2 * fit.q) + r)])(Math.sqrt(Math.max(0, 1 / (4 * fit.q ** 2) - 1)));
  fit.disari = fit.kose.some(f => f < nok[0].f || f > nok[nok.length - 1].f);
  return fit;
}

// ---- Eleman değerleri ----
const MAKUL = { R: [.5, 20e6], C: [5e-12, 5e-2], L: [5e-7, 20] }, BIRIM = { R: 'Ω', C: 'F', L: 'H' };
const E24D = [1, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2, 2.2, 2.4, 2.7, 3, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1], E12D = [1, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2];
function standart(tur, v) { const d = 10 ** Math.floor(Math.log10(v)); return (tur === 'R' ? E24D : E12D).flatMap(s => [s * d, s * d * 10]).reduce((a, b) => Math.abs(ln(b / v)) < Math.abs(ln(a / v)) ? b : a); }
const yuklu = r => 1 / (1 / r + 1 / YUK_R), yuksuz = r => { const g = 1 / r - 1 / YUK_R; return g > 0 ? 1 / g : null; };

/** Modele uyan devreler, en olası önce. katlar: [[seri elemanlar, paralel mi, GND'ye elemanlar, paralel mi], …] */
function devreler(fit, tur, bil) {
  if (!bil) tur = '';
  const w = fit.kose.map(f => PI2 * f), P = (t, ad, v = null) => ({ tur: t, ad, v: v ?? null, bilinen: t === tur && v != null }), S = (t, ad, v = null) => ({ tur: t, ad, v: v ?? null, bilinen: false });
  const D = (ad, katlar, not = '') => ({ ad, katlar, not }), k = fit.k;
  const bul = {
    flat() {
      if (k > .97) return [D('Düz bağlantı', [], 'Kablo, küçük bir seri direnç ya da bu aralıkta etkisiz bir devre.')];
      return [D('Direnç bölücü', [[[P('R', 'R1', tur === 'R' ? bil : null)], 0, [S('R', 'R2', tur === 'R' ? yuksuz(bil * k / (1 - k)) : null)], 0]], `R1 / R2 = ${trSayi(((1 - k) / k).toFixed(2))}. Bilinen direnç seri olan R1 sayılır.`)];
    },
    lp1() {
      const w0 = w[0]; let r = null, c = null, l = null, r2 = null;
      if (k / (tur === 'R' ? YUK_R / (YUK_R + bil) : 1) < .93) {
        if (tur === 'R') { r = bil; r2 = yuksuz(r * k / (1 - k)); c = 1 / (w0 * k * r); } else if (tur === 'C') { c = bil; r = 1 / (w0 * c * k); r2 = yuksuz(r * k / (1 - k)); }
        return [D('Bölücülü RC alçak geçiren', [[[P('R', 'R1', r)], 0, [S('R', 'R2', r2), P('C', 'C', c)], 1]], 'Bilinen direnç seri olan R1 sayılır.')];
      }
      if (tur === 'R') { r = bil; c = 1 / (w0 * yuklu(bil)); l = yuklu(bil) / w0; } else if (tur === 'C') { c = bil; r = yuksuz(1 / (w0 * c)); } else if (tur === 'L') { l = bil; r = yuksuz(w0 * l); }
      return [D('RC alçak geçiren', [[[P('R', 'R', tur !== 'L' ? r : null)], 0, [P('C', 'C', c)], 0]]), D('RL alçak geçiren', [[[P('L', 'L', l)], 0, [P('R', 'R', tur !== 'C' ? r : null)], 0]])];
    },
    hp1() {
      const w0 = w[0], K = k < .93 ? k : 1; let r = null, c = null, l = null;
      if (tur === 'R') { r = bil; c = K / (w0 * yuklu(bil)); l = yuklu(bil) / w0; } else if (tur === 'C') { c = bil; r = yuksuz(K / (w0 * c)); } else if (tur === 'L') { l = bil; r = yuksuz(w0 * l); }
      if (K < 1) return [D('Bölücülü RC yüksek geçiren', [[[P('C', 'C', c), S('R', 'R1', r && tur !== 'L' ? yuklu(r) * (1 - K) / K : null)], 0, [P('R', 'R2', tur !== 'L' ? r : null)], 0]], 'Bilinen direnç GND’ye giden R2 sayılır.')];
      return [D('RC yüksek geçiren', [[[P('C', 'C', c)], 0, [P('R', 'R', tur !== 'L' ? r : null)], 0]]), D('RL yüksek geçiren', [[[P('R', 'R', tur !== 'C' ? r : null)], 0, [P('L', 'L', l)], 0]])];
    },
    shelf() {
      const [wz, wp] = w, yuksek = k * wp / wz; let r1 = null, r2 = null, c = null, lr = null, rl = null, l = null;
      if (wp > wz) {
        const o = k / Math.max(1e-9, 1 - k);
        if (tur === 'R') { r1 = lr = bil; r2 = yuksuz(r1 * o); c = 1 / (wz * r1); rl = lr * o; l = rl / wz; } else if (tur === 'C') { c = bil; r1 = 1 / (wz * c); r2 = yuksuz(r1 * o); } else if (tur === 'L') { l = bil; rl = wz * l; lr = rl / o; }
        const not = 'Bilinen direnç seri olan R1 sayılır.' + (yuksek < .8 ? ' Yüksek frekans kazancı 1’e çıkmıyor; değerler yaklaşıktır.' : '');
        return [D('RC öne geçiren (lead)', [[[P('R', 'R1', r1), P('C', 'C', c)], 1, [S('R', 'R2', r2)], 0]], not), D('RL yüksek geçiren (dirençli bobin)', [[[P('R', 'R1', lr)], 0, [P('L', 'L', l), S('R', 'Rbobin', rl)], 0]], not)];
      }
      const o = yuksek / Math.max(1e-9, k - yuksek);
      if (tur === 'R') { r1 = bil; r2 = r1 * o; c = 1 / (wz * r2); } else if (tur === 'C') { c = bil; r2 = 1 / (wz * c); r1 = r2 / o; }
      return [D('RC geciktiren (lag)', [[[P('R', 'R1', r1)], 0, [S('R', 'R2', r2), P('C', 'C', c)], 0]], 'Bilinen direnç seri olan R1 sayılır. R2, kondansatörün iç direnci de olabilir.')];
    },
    ikinci() {
      const w0 = PI2 * fit.f0, q = fit.q, bp = fit.ad === 'bp2', K = bp ? k : 1;
      const seri = tur === 'R' ? [bil, 1 / (w0 * q * bil / K), q * bil / K / w0] : tur === 'C' ? [K / (w0 * q * bil), bil, 1 / (w0 ** 2 * bil)] : tur === 'L' ? [w0 * bil / q * K, 1 / (w0 ** 2 * bil), bil] : [null, null, null];
      const par = tur === 'R' ? [bil, q / (w0 * bil * K), bil * K / (w0 * q)] : tur === 'C' ? [q / (w0 * bil) / K, bil, 1 / (w0 ** 2 * bil)] : tur === 'L' ? [w0 * bil * q / K, 1 / (w0 ** 2 * bil), bil] : [null, null, null];
      const [r, c, l] = seri.map((v, i) => P('RCL'[i], 'RCL'[i], v)), [pr, pc, pl] = par.map((v, i) => P('RCL'[i], 'RCL'[i], v)), not = 'R, bobinin iç direncini de içerir.';
      if (fit.ad === 'notch') { const d = [D('RLC çentik (seri LC, GND’ye)', [[[r], 0, [l, c], 0]]), D('RLC çentik (paralel LC, seri)', [[[pl, pc], 1, [pr], 0]])]; if (Math.abs(q - .25) < .03) d.unshift(D('Çift T çentik', [], 'Tipik çift T süzgeci: f0 = 1 / (2π·R·C).')); return d; }
      if (bp && q > .5) return [D('RLC bant geçiren (seri)', [[[l, c], 0, [r], 0]]), D('RLC bant geçiren (paralel LC)', [[[pr], 0, [pl, pc], 1]])];
      if (q > .5) return fit.ad === 'lp2' ? [D('RLC alçak geçiren', [[[r, l], 0, [c], 0]], not)] : [D('RLC yüksek geçiren', [[[r, c], 0, [l], 0]], not)];
      const esit = Math.abs(q - 1 / 3) < .025 && (!bp || Math.abs(k - 1 / 3) < .03); let rr = null, cc = null;
      if (esit && tur === 'R') { rr = bil; cc = 1 / (w0 * bil); } else if (esit && tur === 'C') { rr = 1 / (w0 * bil); cc = bil; }
      const R = [1, 2].map(i => P('R', 'R' + i, rr)), C = [1, 2].map(i => P('C', 'C' + i, cc)), n2 = esit ? 'Eğri, iki katın elemanları eşitken beklenen eğri; değerler buna göre.' : 'İki katın elemanları eşit değil; değerler tek eğriden ayrılamaz.';
      if (fit.ad === 'lp2') return [D('İki katlı RC alçak geçiren', [[[R[0]], 0, [C[0]], 0], [[R[1]], 0, [C[1]], 0]], n2)];
      if (fit.ad === 'hp2') return [D('İki katlı RC yüksek geçiren', [[[C[0]], 0, [R[0]], 0], [[C[1]], 0, [R[1]], 0]], n2)];
      if (esit) return [D('Wien tipi RC bant geçiren', [[[R[0], C[0]], 0, [R[1], C[1]], 1]], n2)];
      return [D('RC bant geçiren', [[[C[0]], 0, [R[0]], 0], [[R[1]], 0, [C[1]], 0]], n2)];
    },
  };
  const elem = d => d.katlar.flatMap(s => [...s[0], ...s[2]]), makul = d => elem(d).every(e => e.v == null || (e.v >= MAKUL[e.tur][0] && e.v <= MAKUL[e.tur][1])), cozuk = d => elem(d).every(e => e.v != null);
  return (bul[fit.ad] || bul.ikinci)().map((d, i) => ({ ...d, elemanlar: elem(d), makul: makul(d), sira: (makul(d) ? 0 : 200) + (cozuk(d) ? 0 : 100) + i })).sort((a, b) => a.sira - b.sira);
}
/** Ölçülen büyüklükler: [ad, değer, birim] */
function egriBilgisi(fit) {
  const [a, b] = fit.kose, kaz = k => [20 * Math.log10(k), 'dB'];
  if (fit.ad === 'flat') return [['Kazanç', ...kaz(fit.k)]];
  if (fit.ad === 'lp1' || fit.ad === 'hp1') return [['Kesim frekansı', a, 'Hz'], ['Geçirme kazancı', ...kaz(fit.k)]];
  if (fit.ad === 'shelf') return [['Sıfır', a, 'Hz'], ['Kutup', b, 'Hz'], ['Alçak frekans kazancı', ...kaz(fit.k)], ['Yüksek frekans kazancı', ...kaz(fit.k * b / a)]];
  if (fit.ad === 'notch') return [['Çentik frekansı', fit.f0, 'Hz'], ['Q', fit.q, '']];
  if (fit.q > .5) return [[fit.ad === 'bp2' ? 'Merkez frekansı' : 'Rezonans frekansı', fit.f0, 'Hz'], ['Q', fit.q, ''], ['Geçirme kazancı', ...kaz(fit.k)]];
  return [['Alt köşe frekansı', a, 'Hz'], ['Üst köşe frekansı', b, 'Hz'], ['Geçirme kazancı', ...kaz(fit.k)]];
}

/** Bulunan devrenin şeması; kat sayısı ve elemanlar değişkendir. */
function devreCiz(d, giris, cikis) {
  if (!d.katlar.length) return '';
  const Y = 78, par = []; let x = 40, enAlt = 0;
  const yol = s => par.push(`<path d="${s}"/>`), yazi = (a, b, t, s = '', h = 'middle') => par.push(`<text x="${a}" y="${b}" text-anchor="${h}" class="${s}">${esc(t)}</text>`), nokta = (a, b) => par.push(`<circle cx="${a}" cy="${b}" r="3.2" class="n"/>`);
  const deger = e => e.v == null ? '?' : (e.bilinen ? '' : '≈ ') + eng(e.v, BIRIM[e.tur]);
  const yatay = (a, y, e) => { // 76 genişlik
    if (e.tur === 'C') yol(`M${a} ${y}H${a + 34}M${a + 34} ${y - 12}V${y + 12}M${a + 42} ${y - 12}V${y + 12}M${a + 42} ${y}H${a + 76}`);
    else if (e.tur === 'L') yol(`M${a} ${y}H${a + 14}${'a6 6 0 0 1 12 0'.repeat(4)}H${a + 76}`);
    else yol(`M${a} ${y}H${a + 14}M${a + 62} ${y}H${a + 76}M${a + 14} ${y - 8}h48v16h-48z`);
    yazi(a + 38, y - 18, `${e.ad} ${deger(e)}`);
  };
  const dikey = (a, y, e) => { // 58 yükseklik
    if (e.tur === 'C') yol(`M${a} ${y}V${y + 25}M${a - 12} ${y + 25}H${a + 12}M${a - 12} ${y + 33}H${a + 12}M${a} ${y + 33}V${y + 58}`);
    else if (e.tur === 'L') yol(`M${a} ${y}V${y + 9}${'a5 5 0 0 1 0 10'.repeat(4)}V${y + 58}`);
    else yol(`M${a} ${y}V${y + 7}M${a} ${y + 51}V${y + 58}M${a - 8} ${y + 7}h16v44h-16z`);
    yazi(a + 16, y + 26, e.ad, 'k', 'start'); yazi(a + 16, y + 42, deger(e), '', 'start');
  };
  nokta(x, Y); yazi(x, Y - 14, giris, 'net'); yazi(x, Y + 20, 'CH1', 'ch'); yol(`M${x} ${Y}h18`); x += 18;
  for (const [seri, sp, sont, pp] of d.katlar) {
    if (sp) { yol(`M${x} ${Y}h12M${x + 12} ${Y}v-48M${x + 88} ${Y}v-48M${x + 88} ${Y}h12`); seri.forEach((e, i) => yatay(x + 12, Y - 48 * i, e)); x += 100; } else for (const e of seri) { yatay(x, Y, e); x += 88; yol(`M${x - 12} ${Y}h12`); }
    const kol = pp ? sont.map(e => [e]) : [sont];
    kol.forEach((k, i) => { x += i ? 92 : 14; yol(`M${x - (i ? 92 : 14)} ${Y}H${x}`); nokta(x, Y); k.forEach((e, j) => dikey(x, Y + 58 * j, e)); const a = Y + 58 * k.length; yol(`M${x - 11} ${a}h22M${x - 7} ${a + 5}h14M${x - 3} ${a + 10}h6`); enAlt = Math.max(enAlt, a + 14); });
    yol(`M${x} ${Y}h86`); x += 86;
  }
  nokta(x, Y); yazi(x, Y - 14, cikis, 'net'); yazi(x, Y + 20, 'CH2', 'ch');
  const ust = d.katlar.some(s => s[1]) ? 0 : 40;
  return `<svg viewBox="0 ${ust} ${x + 40} ${enAlt - ust}" style="max-width:${x + 40}px" class="sema" role="img" aria-label="Bulunan devre: ${esc(d.ad)}">${par.join('')}</svg>`;
}
