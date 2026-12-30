/* Kart yerine geçen benzetim. STM32'deki komutları (FREQ, WAVE, OUT, SCP, DMM) aynen anlar.
   Gerçek kart bağlanınca bunun yerini aynı send()/on() arayüzünü sunan WebSocket katmanı alır. */
'use strict';

class BenzetimKarti {
  constructor() {
    this.demo = true;
    this.dinle = { stat: [], dmm: [], frame: [] };
    this.gen = { hz: 1000, wave: 'SIN', out: false, vpp: 4.1 };
    this.scp = null; this.faz = 0;
    this.sahne = { devre: { tur: 'lp', R: 10e3, C: 100e-9 }, V: 0, I: 0, R: 9950 };
    setInterval(() => this.yay('stat', { F: this.gen.hz, W: this.gen.wave, OUT: this.gen.out ? 1 : 0, VPP: this.gen.out ? this.gen.vpp * (this.gen.wave === 'SQR' ? 1.4 : 1) + this.g(.004) : 0, WARN: 0 }), 200);
    setInterval(() => { const s = this.sahne; this.yay('dmm', { V: s.V + this.g(.0012), I: s.I + this.g(6e-6), R: s.R == null ? Infinity : s.R * (1 + this.g(3e-4)) }); }, 250);
  }
  on(tur, fn) { this.dinle[tur].push(fn); }
  yay(tur, v) { for (const f of this.dinle[tur]) f(v); }
  g(s) { return s * (Math.random() + Math.random() + Math.random() - 1.5) * 1.6; }

  send(satir) {
    const [k, v] = satir.split(/:(.*)/);
    if (k === 'FREQ') this.gen.hz = Number(v);
    else if (k === 'WAVE') this.gen.wave = v;
    else if (k === 'OUT') this.gen.out = v === '1';
    else if (k === 'SCP') {
      clearTimeout(this.zaman);
      const p = v.split(',').map(Number);
      this.scp = p.length === 7 ? { mod: p[0], mask: p[1], ticks: p[2], src: p[3], dusen: p[4], sev: p[5], pre: p[6] } : null;
      if (this.scp) this.yakala();
    }
  }
  /** Devrenin aktarımı: [genlik, faz(rad)] */
  H(f) {
    const d = this.sahne.devre, w = 2 * Math.PI * f * (d.R || 0) * (d.C || 0);
    if (d.tur === 'lp') return [1 / Math.hypot(1, w), -Math.atan(w)];
    if (d.tur === 'hp') return [w / Math.hypot(1, w), Math.PI / 2 - Math.atan(w)];
    return [d.K ?? 1, 0];
  }
  sinyal() {
    const { hz, wave, out, vpp } = this.gen, A = out ? vpp / 2 * (wave === 'SQR' ? 1.4 : 1) : 0, h = [];
    if (wave === 'SIN') h.push([1, A]);
    else for (let k = 1; k < 40; k += 2) h.push([k, wave === 'SQR' ? A * 4 / Math.PI / k : A * 8 / Math.PI ** 2 / k / k * (k % 4 === 1 ? 1 : -1)]);
    const h2 = h.map(([k, a]) => { const [m, p] = this.H(k * hz); return [k, a * m, p]; });
    const w = 2 * Math.PI * hz;
    return {
      1: t => { if (wave === 'SQR') return Math.sin(w * t) >= 0 ? A : -A; if (wave === 'TRI') return A * 2 / Math.PI * Math.asin(Math.sin(w * t)); return A * Math.sin(w * t); },
      2: t => { let s = 0; for (const [k, a, p] of h2) s += a * Math.sin(k * w * t + p); return s; },
    };
  }
  yakala() {
    const s = this.scp, dt = s.ticks / CLOCK_HZ, sure = 1000 * dt * 1000;
    this.zaman = setTimeout(() => {
      if (this.scp !== s) return;
      const y = this.sinyal(), t0 = Math.random() / this.gen.hz, ham = {}, kanallar = [1, 2].filter(c => s.mask & c);
      for (const ch of kanallar) {
        const a = ham[ch] = new Array(1000), kay = ch === 2 && s.mask === 3 ? ch2Kayma(dt) : 0;
        for (let i = 0; i < 1000; i++) a[i] = clamp(Math.round(ZERO_RAW + y[ch](t0 + i * dt + kay) / LSB_V + this.g(1.1)), 0, ADC_MAX);
      }
      const tk = this.tetikBul(ham[s.src] || ham[kanallar[0]], s);
      if (tk >= 0 || s.mod === 1) {
        const ilk = tk >= 0 ? tk - s.pre : 0, raw = {};
        for (const ch of kanallar) raw[ch] = ham[ch].slice(ilk, ilk + SAMPLES);
        this.yay('frame', { ticks: s.ticks, dt, mask: s.mask, pre: s.pre, trig: tk >= 0, raw, frac: 0 });
        if (s.mod === 3) { this.scp = null; return; }
      }
      this.yakala();
    }, Math.max(40, sure));
  }
  tetikBul(a, s) {
    let armed = false;
    for (let i = 0; i <= s.pre + 500; i++) {
      const v = (a[i] - s.sev) * (s.dusen ? -1 : 1);
      if (v < -8) armed = true;
      else if (armed && v >= 0) { if (i >= s.pre) return i; armed = false; }
    }
    return -1;
  }
}
