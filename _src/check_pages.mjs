// Üretilen sayfalardaki sayıları assets/app.js'teki gerçek hesap koduyla karşılaştırır.
// Kullanım (depo kökünden, build'den sonra):  node _src/check_pages.mjs
// Sayfaya yazılan her tablo hücresi, özet kutusu ve "en yüksek ortalama" satırı için app.js'in need() / ortalama /
// harf fonksiyonları aynı girdiyle çalıştırılır; tek bir fark bile olursa hata verip durur.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const src = fs.readFileSync(path.join(ROOT, 'assets/app.js'), 'utf8');
const grab = (re, name) => { const m = src.match(re); if (!m) throw new Error('app.js: ' + name + ' bulunamadı'); return m[0]; };
const code = [
  grab(/var SCALES=\{[\s\S]*?\n\};/, 'SCALES'), grab(/var ROUND=\{[^\n]*\};/, 'ROUND'), grab(/var RND=\{[\s\S]*?\n\};/, 'RND'),
  grab(/var PASS=\{[^\n]*\};/, 'PASS'), grab(/function letter\([^\n]*/, 'letter'), grab(/function need\([\s\S]*?\n\}/, 'need'),
  'return {SCALES:SCALES,ROUND:ROUND,RND:RND,PASS:PASS,letter:letter,need:need};'].join('\n');
const A = new Function(code)();
// app.js calcs.avg içindeki ortalama satırı (aynı işlem sırası)
const avg = (mid, mw, fin, rk) => A.RND[rk].f(mid * mw / 100 + 0 * 0 / 100 + fin * (100 - mw) / 100);
const show = n => (n > 100 ? '>100' : String(n));
const unesc = s => s.replace(/&gt;/g, '>').replace(/&lt;/g, '<').replace(/&amp;/g, '&').replace(/&#x27;/g, "'").replace(/&quot;/g, '"');
const text = s => unesc(s.replace(/<[^>]+>/g, '')).trim();
const attrs = tag => Object.fromEntries([...tag.matchAll(/data-([a-z]+)="([^"]*)"/g)].map(m => [m[1], unesc(m[2])]));

function walk(dir, out = []) {
  for (const f of fs.readdirSync(dir, { withFileTypes: true })) {
    if (f.name.startsWith('.') || f.name.startsWith('_') || f.name === 'assets') continue;
    const p = path.join(dir, f.name);
    if (f.isDirectory()) walk(p, out); else if (f.name.endsWith('.html')) out.push(p);
  }
  return out;
}

let pages = 0, cells = 0, facts = 0, bests = 0, scales = 0;
const errs = [];
for (const file of walk(ROOT)) {
  const html = fs.readFileSync(file, 'utf8');
  const rel = path.relative(ROOT, file);
  let used = false;
  // gereken final tabloları
  for (const m of html.matchAll(/<table class="mtable" data-check="need"([^>]*)>([\s\S]*?)<\/table>/g)) {
    used = true;
    const a = attrs(m[1]), mid = +a.mid, minf = +a.minf;
    const ws = [...m[2].matchAll(/<th scope="col" data-w="(\d+)"/g)].map(x => +x[1]);
    for (const row of m[2].matchAll(/<tr data-t="(\d+)">([\s\S]*?)<\/tr>/g)) {
      const t = +row[1], tds = [...row[2].matchAll(/<td[^>]*>([\s\S]*?)<\/td>/g)].map(x => x[1]);
      if (tds.length !== ws.length) errs.push(`${rel}: satır ${t} hücre sayısı tutmuyor`);
      tds.forEach((td, i) => {
        const w = { mw: ws[i], hw: 0, fw: 100 - ws[i] };
        const want = show(A.need(t, w, mid, 0, minf, a.round)), wantAlt = show(A.need(t, w, mid, 0, minf, a.alt));
        const sm = td.match(/<small[^>]*>([\s\S]*?)<\/small>/);
        const got = text(td.replace(/<small[\s\S]*?<\/small>/, '')), gotAlt = sm ? text(sm[1]) : got;
        cells++;
        if (got !== want || gotAlt !== wantAlt)
          errs.push(`${rel}: vize ${mid}, vize %${ws[i]}, hedef ${t}, baraj ${minf}: sayfada ${got}/${gotAlt}, app.js ${want}/${wantAlt}`);
      });
    }
  }
  // özet kutuları
  for (const m of html.matchAll(/<li data-check="fact"([^>]*)><b[^>]*>([\s\S]*?)<\/b>/g)) {
    used = true;
    const a = attrs(m[1]), want = show(A.need(+a.t, { mw: +a.w, hw: 0, fw: 100 - a.w }, +a.mid, 0, 0, a.round));
    facts++;
    if (text(m[2]) !== want) errs.push(`${rel}: özet kutusu hedef ${a.t}: sayfada ${text(m[2])}, app.js ${want}`);
  }
  // finalden 100 alınırsa ortalama ve harf
  for (const m of html.matchAll(/<li data-check="best"([^>]*)>([\s\S]*?)<\/li>/g)) {
    used = true;
    const a = attrs(m[1]), v = avg(+a.mid, +a.w, 100, a.round), L = A.letter(A.SCALES[a.scale], v);
    const want = Math.abs(v - Math.round(v)) > 1e-9 ? v.toFixed(2) : String(v);
    bests++;
    if (a.avg !== want || a.letter !== L) errs.push(`${rel}: en yüksek ortalama vize %${a.w}: sayfada ${a.avg} ${a.letter}, app.js ${want} ${L}`);
    const shown = text(m[2]);
    if (!shown.includes(want.replace('.', ',')) && !shown.includes(want) || !shown.includes('(' + L + ')'))
      errs.push(`${rel}: en yüksek ortalama satırının metni (${shown}) ${want} (${L}) içermiyor`);
  }
  // üniversite sayfaları: vize notuna göre gereken final (satır = vize, sütun = harfin alt sınırı)
  for (const m of html.matchAll(/<table class="mtable" data-check="need2"([^>]*)>([\s\S]*?)<\/table>/g)) {
    used = true;
    const a = attrs(m[1]), w = { mw: +a.w, hw: 0, fw: 100 - a.w };
    const ts = [...m[2].matchAll(/<th scope="col" data-t="(\d+)"/g)].map(x => +x[1]);
    for (const row of m[2].matchAll(/<tr data-mid="(\d+)">([\s\S]*?)<\/tr>/g)) {
      const tds = [...row[2].matchAll(/<td[^>]*>([\s\S]*?)<\/td>/g)].map(x => text(x[1]));
      if (tds.length !== ts.length) errs.push(`${rel}: vize ${row[1]} satırı hücre sayısı tutmuyor`);
      tds.forEach((got, i) => {
        const want = show(A.need(ts[i], w, +row[1], 0, +a.minf, a.round));
        cells++;
        if (got !== want) errs.push(`${rel}: vize ${row[1]}, hedef ${ts[i]}, vize %${a.w}, baraj ${a.minf}: sayfada ${got}, app.js ${want}`);
      });
    }
  }
  // sayfaya özel not sistemi (window.NH.custom) sayfadaki tabloyla aynı olmalı
  const nh = html.match(/<script>window\.NH=(\{[\s\S]*?\});<\/script>/);
  const custom = nh ? (JSON.parse(nh[1].replace(/<\\\//g, '</')).custom || null) : null;
  // harf notu tabloları (not sistemi app.js'teki SCALES ile aynı mı)
  for (const m of html.matchAll(/<table class="mtable[^"]*" data-check="scale"([^>]*)>([\s\S]*?)<\/table>/g)) {
    used = true;
    const a = attrs(m[1]), sc = custom && custom.key === a.scale ? custom.scale : A.SCALES[a.scale];
    const rows = [...m[2].matchAll(/<tr data-letter="([^"]*)" data-min="([\d.]+)" data-max="([\d.]+)" data-coef="([\d.]+)">/g)];
    scales++;
    if (!sc || rows.length !== sc.length) { errs.push(`${rel}: ${a.scale} harf tablosu satır sayısı app.js ile tutmuyor`); continue; }
    rows.forEach((r, i) => {
      const max = i === 0 ? 100 : sc[i - 1][1] - 1;
      if (unesc(r[1]) !== sc[i][0] || +r[2] !== sc[i][1] || +r[3] !== max || +r[4] !== sc[i][2])
        errs.push(`${rel}: ${a.scale} harf tablosu ${unesc(r[1])} satırı app.js ile tutmuyor`);
    });
  }
  if (used) pages++;
}
if (errs.length) { console.error(errs.slice(0, 40).join('\n')); console.error(`\n${errs.length} FARK`); process.exit(1); }
console.log(`tamam: ${pages} sayfa; ${cells} tablo hücresi, ${facts} özet kutusu, ${bests} ortalama satırı, ${scales} harf tablosu app.js ile aynı`);
