/* Gerçek kart: ESP32-C3'e WebSocket ile bağlanır. BenzetimKarti ile aynı send()/on() arayüzünü sunar. */
'use strict';

/** Kartın DMM: satırındaki ham değerleri çevirir (python_arayüz/multimetre.py: convert). */
function metreCevir(d, acikti) {
  const s = { V: null, I: null, R: null, bos: false }, R1 = 1e6, R2 = 47e3, RREF = 1e4, ROPEN = 3e5;
  if (d.OK & 1) {
    s.V = d.M * 1e-6 + d.D * 1e-6 * (1 + R1 / R2);
    s.bos = Math.abs(d.D) <= (acikti ? 2100 : 1500);
    if (s.bos) s.V = 0;
    const o = d.O * 1e-6, r = d.R * 1e-6;
    if (r >= 2.7) s.R = o >= r * ROPEN / (ROPEN + RREF) ? Infinity : RREF * o / (r - o);
  }
  if (d.OK & 2) s.I = Math.abs(d.S * 1e-7) >= 0.0819 ? Infinity : d.S * 1e-7 / 0.1;
  return s;
}

class KartBaglantisi {
  constructor(adres) {
    this.demo = false; this.adres = adres;
    this.dinle = { stat: [], dmm: [], frame: [], durum: [], hata: [], diag: [], bode: [] };
    this.bagli = false; this.esp = {}; this.gecikme = []; this.pingler = new Set(); this.taban = null; this.sonEsp = this.basladi = 0;
    this.baglan();
    setInterval(() => {
      const t = performance.now();
      if (this.bagli) { const p = Math.round(t); this.pingler.add(p); if (this.pingler.size > 10) this.pingler.delete(this.pingler.values().next().value); this.send('PING:' + p); }
      // ESP saniyede en az beş satır yollar; susmuşsa ya da bağlantı kurulamıyorsa tarayıcının uzun beklemesi kesilir
      if (!document.hidden && (this.bagli ? t - this.sonEsp > 4000 : this.ws && t - this.basladi > 4000)) this.kop(200);
      this.yay('durum');
    }, 1000);
    // Telefon uykudan dönünce saatlerce ölü duran bağlantı hemen yenilenir
    document.addEventListener('visibilitychange', () => { if (!document.hidden && performance.now() - this.sonEsp > 1500) this.kop(0); });
  }
  on(tur, fn) { this.dinle[tur].push(fn); }
  yay(tur, v) { for (const f of this.dinle[tur]) f(v); }
  /** Bağlantı yeni açıldı, ESP'nin ilk durum satırı daha gelmedi: STM32 için henüz bir şey söylenemez. */
  get bekliyor() { return this.bagli && this.esp.STM === undefined; }
  get stmVar() { return this.bagli && this.esp.STM === '1'; }
  /** Tarayıcı → ESP → STM32 → ESP → tarayıcı, son ölçümlerin ortancası (ms). */
  get tur() { const g = [...this.gecikme].sort((a, b) => a - b); return this.stmVar && g.length ? g[g.length >> 1] : null; }

  baglan() {
    const ws = this.ws = new WebSocket(this.adres); ws.binaryType = 'arraybuffer'; this.basladi = performance.now();
    ws.onopen = () => { this.bagli = true; this.sonEsp = performance.now(); this.gecikme = []; this.pingler.clear(); this.taban = null; this.yay('durum', 'acildi'); };
    ws.onclose = () => this.kop(1000);
    ws.onmessage = e => { this.sonEsp = performance.now(); typeof e.data === 'string' ? this.satir(e.data) : this.kare(e.data); };
  }
  /** Bağlantıyı, tarayıcının kapanış onayını beklemeden bırakır ve yeniden kurar. */
  kop(ara) {
    const ws = this.ws, vardi = this.bagli; this.ws = null; this.bagli = false; this.esp = {};
    if (ws) { ws.onopen = ws.onclose = ws.onmessage = null; ws.close(); }
    if (vardi) this.yay('durum', 'kapandi');
    clearTimeout(this.z); this.z = setTimeout(() => this.baglan(), ara);
  }
  send(s) { if (this.bagli && this.ws.readyState === 1) this.ws.send(s); }

  satir(s) {
    const [k, v] = s.split(/:(.*)/), alan = () => Object.fromEntries(v.split(',').map(p => p.split(/=(.*)/).slice(0, 2)));
    if (k === 'ESP') { const once = this.stmVar; this.esp = alan(); this.taban = this.taban && +this.esp.CRC >= this.taban.CRC && +this.esp.KAYIP >= this.taban.KAYIP ? this.taban : { CRC: +this.esp.CRC, KAYIP: +this.esp.KAYIP }; this.yay('durum', this.stmVar && !once ? 'stm' : undefined); }
    else if (k === 'BOOT') this.yay('durum', 'stm');
    // Başka cihazın yoklama cevabı da gelir; yalnızca kendi yolladığımız sayılır
    else if (k === 'PONG') { const t = performance.now() - Number(v); if (this.pingler.delete(Number(v))) { this.gecikme.push(t); if (this.gecikme.length > 7) this.gecikme.shift(); } }
    else if (k === 'STAT') { const a = alan(); this.yay('stat', { F: Number(a.F), W: a.W, OUT: +a.OUT, VPP: a.VPP_MV / 1000, WARN: +a.WARN }); }
    else if (k === 'DMM') { const d = alan(); for (const i in d) d[i] = Number(d[i]); this.son = metreCevir(d, this.son?.bos); this.yay('dmm', this.son); }
    else if (k === 'DIAG') this.yay('diag', alan());
    else if (k === 'BODE') this.yay('bode', v);
    else if (k === 'ERR') this.yay('hata', v);
  }
  /** tür, sıra, uzunluk(2) | aralık(4), ön(2), maske, tetik | 2 örnek = 3 bayt */
  kare(buf) {
    this.send('#');                                 // Onay: ESP bir sonraki görüntüyü ancak bundan sonra yollar
    const d = new DataView(buf); if (buf.byteLength < 12 || d.getUint8(0) !== 1) return;
    const ticks = d.getUint32(4, true), pre = d.getUint16(8, true), mask = d.getUint8(10), trig = d.getUint8(11) === 1, b = new Uint8Array(buf, 12), raw = {};
    const kanal = [1, 2].filter(c => mask & c); if (!kanal.length || b.length !== kanal.length * SAMPLES * 1.5 || pre < 1 || pre >= SAMPLES) return;
    kanal.forEach((ch, k) => {
      const a = raw[ch] = new Array(SAMPLES);
      for (let i = 0, j = k * SAMPLES * 1.5; i < SAMPLES; i += 2, j += 3) { a[i] = b[j] | (b[j + 1] & 15) << 8; a[i + 1] = b[j + 1] >> 4 | b[j + 2] << 4; }
      if (!trig) a[0] = a[1];
    });
    this.yay('frame', { ticks, dt: ticks / CLOCK_HZ, mask, pre, trig, raw, frac: 0 });
  }
}

/** ESP'nin sunduğu sayfa gerçek karta, bilgisayarda açılan dosya benzetime bağlanır. ?kart=192.168.4.1 ile seçilebilir. */
function kartSec() {
  const secilen = new URLSearchParams(location.search).get('kart');
  if (secilen && /^[\w.:-]+$/.test(secilen)) return new KartBaglantisi(`ws://${secilen}/ws`);
  if (location.protocol === 'http:' && !/^(localhost|127\.)/.test(location.hostname)) return new KartBaglantisi(`ws://${location.host}/ws`);
  return new BenzetimKarti();
}
