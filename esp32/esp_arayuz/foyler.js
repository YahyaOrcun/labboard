/* Hazır deney föyleri ve devre çizimleri.
   Sütun türleri: net | freq | wave | sabit | olcum (kaynak) | hesap (formül; sütunlar A, B, C...) */
'use strict';

const KAYNAKLAR = {
  'ch1.vpp': ['CH1 Vpp', 'V'], 'ch1.rms': ['CH1 Vrms', 'V'], 'ch1.mean': ['CH1 ortalama', 'V'], 'ch1.vmax': ['CH1 en yüksek', 'V'], 'ch1.vmin': ['CH1 en düşük', 'V'], 'ch1.freq': ['CH1 frekans', 'Hz'],
  'ch2.vpp': ['CH2 Vpp', 'V'], 'ch2.rms': ['CH2 Vrms', 'V'], 'ch2.mean': ['CH2 ortalama', 'V'], 'ch2.vmax': ['CH2 en yüksek', 'V'], 'ch2.vmin': ['CH2 en düşük', 'V'], 'ch2.freq': ['CH2 frekans', 'Hz'],
  'oran.gain': ['CH2/CH1 kazanç', ''], 'oran.db': ['CH2/CH1 kazanç', 'dB'], 'oran.phase': ['CH2/CH1 faz', '°'],
  'dmm.V': ['Multimetre gerilim', 'V'], 'dmm.I': ['Multimetre akım', 'A'], 'dmm.R': ['Multimetre direnç', 'Ω'],
};
const TURLER = { net: 'Net (düğüm adı)', freq: 'Jeneratör frekansı', wave: 'Dalga biçimi', sabit: 'Sabit değer', olcum: 'Ölçüm', hesap: 'Hesap' };

const HAZIR_FOYLER = [
  {
    id: 'rc-alcak', ad: 'RC alçak geçiren süzgeç', alet: 'Osiloskop', sure: 30,
    amac: 'Frekans arttıkça kondansatör üzerindeki gerilimin azaldığını ölçmek ve kesim frekansını bulmak.',
    malzeme: ['10 kΩ direnç', '100 nF kondansatör', 'Bağlantı kabloları'],
    devre: { sema: 'seri-sont', seri: ['R', '10 kΩ'], sont: ['C', '100 nF'], giris: 'VOUT', cikis: 'VC', ch: true },
    netler: ['VOUT', 'VC'], kanal: { 1: 'VOUT', 2: 'VC' }, benzetim: { devre: { tur: 'lp', R: 10e3, C: 100e-9 } },
    adimlar: ['USB ve ±9 V kapalıyken devreyi kur.', 'VOUT düğümüne J1-1’i (CH1), VC düğümüne J2-1’i (CH2) bağla.', 'Beslemeyi aç, çıkışı aç ve potla yaklaşık 4 Vpp ayarla.', 'Tabloda her satır için “Ayarla ve ölç”e bas. Potu ölçüm boyunca elleme.', 'Kazancın −3 dB olduğu frekansı bul.'],
    tablolar: [{
      ad: 'Frekans cevabı', grafik: 'bode',
      sutunlar: [{ ad: 'f', birim: 'Hz', tur: 'freq' }, { ad: 'Vpp VOUT', birim: 'V', tur: 'olcum', kaynak: 'ch1.vpp' }, { ad: 'Vpp VC', birim: 'V', tur: 'olcum', kaynak: 'ch2.vpp' }, { ad: 'Faz', birim: '°', tur: 'olcum', kaynak: 'oran.phase' }, { ad: 'Kazanç', birim: 'dB', tur: 'hesap', formul: '20*log10(C/B)' }],
      satirlar: [[20], [50], [100], [159], [300], [1000], [3000]],
    }],
    sorular: ['Kesim frekansını fc = 1/(2πRC) ile hesapla. Ölçtüğün değerle farkı nedir?', 'Kesim frekansında faz farkı kaç derece çıktı?'],
  },
  {
    id: 'rc-yuksek', ad: 'RC yüksek geçiren süzgeç', alet: 'Osiloskop', sure: 30,
    amac: 'Aynı elemanların yeri değişince devrenin düşük frekansları bastırdığını göstermek.',
    malzeme: ['100 nF kondansatör', '10 kΩ direnç', 'Bağlantı kabloları'],
    devre: { sema: 'seri-sont', seri: ['C', '100 nF'], sont: ['R', '10 kΩ'], giris: 'VOUT', cikis: 'VR', ch: true },
    netler: ['VOUT', 'VR'], kanal: { 1: 'VOUT', 2: 'VR' }, benzetim: { devre: { tur: 'hp', R: 10e3, C: 100e-9 } },
    adimlar: ['USB ve ±9 V kapalıyken direnç ile kondansatörün yerini değiştir.', 'VOUT düğümüne J1-1’i (CH1), VR düğümüne J2-1’i (CH2) bağla.', 'Beslemeyi ve çıkışı aç, genliği yaklaşık 4 Vpp yap.', 'Tablonun satırlarını sırayla ölç.'],
    tablolar: [{
      ad: 'Frekans cevabı', grafik: 'bode',
      sutunlar: [{ ad: 'f', birim: 'Hz', tur: 'freq' }, { ad: 'Vpp VOUT', birim: 'V', tur: 'olcum', kaynak: 'ch1.vpp' }, { ad: 'Vpp VR', birim: 'V', tur: 'olcum', kaynak: 'ch2.vpp' }, { ad: 'Faz', birim: '°', tur: 'olcum', kaynak: 'oran.phase' }, { ad: 'Kazanç', birim: 'dB', tur: 'hesap', formul: '20*log10(C/B)' }],
      satirlar: [[20], [50], [100], [159], [300], [1000], [3000]],
    }],
    sorular: ['Alçak geçiren devreyle kesim frekansları aynı mı? Neden?'],
  },
  {
    id: 'ohm', ad: 'Ohm kanunu', alet: 'Multimetre', sure: 20,
    amac: 'Bir direncin gerilimi ile akımı arasındaki doğrusal ilişkiyi ölçerek göstermek.',
    malzeme: ['1 kΩ direnç', 'Ayarlı DC güç kaynağı', 'Bağlantı kabloları'],
    devre: { sema: 'seri-sont', seri: ['A', 'Akım uçları'], sont: ['R', '1 kΩ'], giris: 'VDC', cikis: 'VR' },
    netler: ['VDC', 'VR'], dmm: 'VR',
    adimlar: ['Güç kaynağı kapalıyken akım uçlarını dirence seri bağla. Kaynağa paralel bağlama.', 'V ucunu VR düğümüne, COM’u ortak GND’ye bağla.', 'Kaynağı tablodaki değere ayarla ve “Ölç ve yaz”a bas.', 'Beş satırı da tamamla.'],
    tablolar: [{
      ad: 'Gerilim ve akım',
      sutunlar: [{ ad: 'Kaynak', birim: 'V', tur: 'sabit' }, { ad: 'VR', birim: 'V', tur: 'olcum', kaynak: 'dmm.V' }, { ad: 'Akım', birim: 'mA', tur: 'olcum', kaynak: 'dmm.I' }, { ad: 'R = V/I', birim: 'kΩ', tur: 'hesap', formul: 'B/C' }],
      satirlar: [[1], [2], [3], [4], [5]],
    }],
    benzetim: { satir: r => ({ V: r[0] * .9985, I: r[0] * .9985 / 994, R: 994 }) },
    sorular: ['Hesaplanan direnç her satırda aynı mı?', 'Direncin üzerindeki değerle farkı tolerans içinde mi?'],
  },
  {
    id: 'bolucu', ad: 'Gerilim bölücü', alet: 'Multimetre', sure: 20,
    amac: 'Seri dirençlerde gerilimin dirençlerle orantılı paylaşıldığını düğüm düğüm ölçmek.',
    malzeme: ['1 kΩ direnç', '2,2 kΩ direnç', '3,3 kΩ direnç', '5 V DC kaynak'],
    devre: { sema: 'merdiven', elemanlar: [['R1', '1 kΩ'], ['R2', '2,2 kΩ'], ['R3', '3,3 kΩ']], dugumler: ['VIN', 'N1', 'N2'] },
    netler: ['VIN', 'N1', 'N2'], dmm: 'VIN',
    adimlar: ['Üç direnci seri bağla, uçlarına 5 V ver.', 'COM’u GND’ye bağla.', 'V ucunu tablodaki düğüme değdir ve “Ölç ve yaz”a bas.'],
    tablolar: [{
      ad: 'Düğüm gerilimleri',
      sutunlar: [{ ad: 'Net', birim: '', tur: 'net' }, { ad: 'Hesaplanan', birim: 'V', tur: 'sabit' }, { ad: 'Ölçülen', birim: 'V', tur: 'olcum', kaynak: 'dmm.V' }, { ad: 'Fark', birim: 'V', tur: 'hesap', formul: 'C-B' }],
      satirlar: [['VIN', 5], ['N1', 4.23], ['N2', 2.54]],
    }],
    benzetim: { satir: r => ({ V: { VIN: 5.004, N1: 4.241, N2: 2.533 }[r[0]] ?? 0, I: 0, R: 6470 }) },
    sorular: ['R2 üzerindeki gerilim kaç volttur? Düğüm gerilimlerinden bul.'],
  },
  {
    id: 'dalga', ad: 'Dalga biçimleri ve etkin değer', alet: 'Osiloskop', sure: 25,
    amac: 'Aynı tepe değerli sinüs, üçgen ve kare dalganın etkin değerlerini karşılaştırmak.',
    malzeme: ['Bağlantı kabloları'],
    devre: { sema: 'dogrudan', giris: 'VOUT' },
    netler: ['VOUT'], kanal: { 1: 'VOUT' }, benzetim: { devre: { tur: 'duz', K: 1 } },
    adimlar: ['VOUT düğümünü J1-1’e (CH1) bağla.', 'Kareye geçmeden önce potu %30’un altına kıs. Kare dalga çok daha yüksek genlikli gelir.', 'Her dalga biçiminde satırı ölç ve ekran görüntüsünü deftere ekle.'],
    tablolar: [{
      ad: '1 kHz ölçümleri',
      sutunlar: [{ ad: 'Dalga', birim: '', tur: 'wave' }, { ad: 'Vpp', birim: 'V', tur: 'olcum', kaynak: 'ch1.vpp' }, { ad: 'Vrms', birim: 'V', tur: 'olcum', kaynak: 'ch1.rms' }, { ad: 'Vtepe/Vrms', birim: '', tur: 'hesap', formul: 'B/2/C' }],
      satirlar: [['Sinüs'], ['Üçgen'], ['Kare']],
    }],
    sorular: ['Sinüste oran neden √2 çıkar?', 'Kare dalgada tepe değeri ile etkin değer neden eşittir?'],
  },
];

// ---- Devre çizimi (IEC sembolleri) ----
function devreSvg(d) {
  if (!d) return '';
  const tel = (...p) => `<path d="M${p.map(q => q.join(' ')).join('L')}"/>`;
  const nokta = (x, y) => `<circle cx="${x}" cy="${y}" r="3.2" class="n"/>`;
  const yaz = (x, y, t, s = '', a = 'middle') => `<text x="${x}" y="${y}" text-anchor="${a}" class="${s}">${esc(t)}</text>`;
  const toprak = (x, y) => `<path d="M${x - 11} ${y}H${x + 11}M${x - 7} ${y + 5}H${x + 7}M${x - 3} ${y + 10}H${x + 3}"/>`;
  const yatay = (x, y, [k, v]) => {      // 60 genişlik
    const ad = yaz(x + 30, y - 20, `${k}  ${v}`);
    if (k[0] === 'C') return `<path d="M${x} ${y}H${x + 26}M${x + 26} ${y - 13}V${y + 13}M${x + 34} ${y - 13}V${y + 13}M${x + 34} ${y}H${x + 60}"/>${ad}`;
    if (k === 'A') return `<path d="M${x} ${y}H${x + 16}M${x + 44} ${y}H${x + 60}"/><circle cx="${x + 30}" cy="${y}" r="14"/>${yaz(x + 30, y + 5, 'A', 'k')}${yaz(x + 30, y - 22, v)}`;
    return `<rect x="${x + 6}" y="${y - 8}" width="48" height="16"/><path d="M${x} ${y}H${x + 6}M${x + 54} ${y}H${x + 60}"/>${ad}`;
  };
  const dikey = (x, y, [k, v]) => { // 60 yükseklik
    const ad = yaz(x + 18, y + 27, k, 'k', 'start') + yaz(x + 18, y + 43, v, '', 'start');
    if (k[0] === 'C') return `<path d="M${x} ${y}V${y + 26}M${x - 13} ${y + 26}H${x + 13}M${x - 13} ${y + 34}H${x + 13}M${x} ${y + 34}V${y + 60}"/>${ad}`;
    return `<rect x="${x - 8}" y="${y + 6}" width="16" height="48"/><path d="M${x} ${y}V${y + 6}M${x} ${y + 54}V${y + 60}"/>${ad}`;
  };
  if (d.sema === 'seri-sont') return `<svg viewBox="0 0 330 160" class="sema" role="img" aria-label="Devre şeması">
    ${tel([40, 50], [90, 50])}${yatay(90, 50, d.seri)}${tel([150, 50], [290, 50])}${dikey(210, 50, d.sont)}${tel([210, 110], [210, 128])}${toprak(210, 128)}
    ${nokta(40, 50)}${nokta(210, 50)}${nokta(290, 50)}
    ${yaz(40, 36, d.giris, 'net')}${yaz(262, 36, d.cikis, 'net')}${d.ch ? yaz(40, 72, 'CH1', 'ch') + yaz(290, 72, 'CH2', 'ch') : ''}</svg>`;
  if (d.sema === 'merdiven') return `<svg viewBox="0 0 330 120" class="sema" role="img" aria-label="Devre şeması">
    ${d.elemanlar.map((e, i) => { const x = 28 + i * 86; return nokta(x, 50) + yaz(x, 74, d.dugumler[i], 'net') + tel([x, 50], [x + 13, 50]) + yatay(x + 13, 50, e) + tel([x + 73, 50], [x + 86, 50]); }).join('')}
    ${tel([28 + d.elemanlar.length * 86, 50], [28 + d.elemanlar.length * 86, 88])}${toprak(28 + d.elemanlar.length * 86, 88)}</svg>`;
  return `<svg viewBox="0 0 330 90" class="sema" role="img" aria-label="Devre şeması">${tel([70, 45], [250, 45])}${nokta(70, 45)}${nokta(250, 45)}${yaz(70, 30, d.giris, 'net')}${yaz(250, 30, 'J1-1', '')}${yaz(250, 68, 'CH1', 'ch')}</svg>`;
}
