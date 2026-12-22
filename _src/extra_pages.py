"""Ek sayfa grupları. build.py çağırır; tek başına çalıştırılmaz.

1) "Vize X, final kaç?" sayfaları     /<fin_slug>/<slug>/             metin: _src/vize/<dil>.json
2) Not dönüşüm sayfaları              (adresler metin dosyasında)     metin: _src/donusum/<dil>.json, veri: _src/donusum/*.json
3) Üniversite sayfaları (yalnız TR)   /universite/...                 metin ve veri: _src/universities/tr.json

Hangi dilin metin dosyası varsa o dilin sayfası üretilir; hreflang ve dil menüsü yalnız o sayfanın karşılığı olan
dillerle kurulur. Yeni dil eklemek için ilgili klasöre <dil>.json koymak yeterlidir (anahtarlar en.json ile aynı olmalı).

Sayfadaki bütün sayılar burada, assets/app.js ile aynı kuralla hesaplanır ve HTML'e statik yazılır (JavaScript'siz
okunabilsin diye). Not sistemleri app.js içindeki SCALES / ROUND / PASS listelerinden okunur; yuvarlama ve "gereken
final" kuralının Python karşılığı aşağıdadır. app.js'teki kural değişirse build durur (RULES_SHA), sessizce ayrışmaz.
Doğrulama: node _src/check_pages.mjs
"""
import hashlib
import json
import math
import os
import re
import sys
import urllib.parse

# app.js'teki RND, need(), letter() ve ortalama satırının parmak izi. Bunlar değişirse aşağıdaki Python karşılıklarını
# (_esik, _rnd, need, average) aynı şekilde güncelle, node _src/check_pages.mjs ile doğrula, sonra bu değeri yenile.
RULES_SHA = 'ee89d3c5627b05b1'

CUR = ' aria-current="page"'
ARR = '<span class="arr" aria-hidden="true">›</span>'
ALLOWED_TAGS = re.compile(r'</?(b|em|br)\s*/?>')


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


# ---------------------------------------------------------------- app.js kuralları

def load_rules(root):
    """SCALES, ROUND ve PASS listelerini assets/app.js'ten okur; hesap kuralının değişmediğini denetler."""
    src = read(os.path.join(root, 'assets', 'app.js'))

    def obj(name):
        m = re.search(r'var %s=(\{.*?\});' % name, src, re.S)
        if not m:
            sys.exit(f'assets/app.js: {name} bulunamadı')
        js = m.group(1).replace("'", '"')
        js = re.sub(r'([{,]\s*)([A-Za-z_]\w*)\s*:', r'\1"\2":', js)      # anahtarlar tırnak içine
        js = re.sub(r'(?<![\d\w"])\.(\d)', r'0.\1', js)                    # .5 → 0.5
        try:
            return json.loads(js)
        except ValueError as ex:
            sys.exit(f'assets/app.js: {name} okunamadı ({ex})')

    parts = [re.search(p, src, re.S) for p in (r'var RND=\{.*?\n\};', r'function need\(.*?\n\}',
                                               r'function letter\([^\n]*', r'var exact=[^\n]*')]
    if not all(parts):
        sys.exit('assets/app.js: hesap kuralları (RND, need, letter, ortalama) bulunamadı')
    sha = hashlib.sha256('\n'.join(p.group(0) for p in parts).encode('utf-8')).hexdigest()[:16]
    if sha != RULES_SHA:
        sys.exit('assets/app.js içindeki hesap kuralı değişmiş (RND / need / letter / ortalama).\n'
                 '  _src/extra_pages.py içindeki _esik, _rnd, need ve average fonksiyonlarını aynı şekilde güncelle,\n'
                 f'  node _src/check_pages.mjs ile doğrula ve RULES_SHA değerini {sha!r} yap.')
    return obj('SCALES'), obj('ROUND'), obj('PASS')


def _esik(rk, m):
    """Yuvarlanmış ortalamanın m'ye ulaşması için ham ortalamanın en küçük değeri (app.js: RND[rk].esik)."""
    if rk == 'down':
        return math.ceil(m - 1e-9)
    if rk == 'near':
        return math.ceil(m - 1e-9) - .5
    if rk == 'up':
        return math.ceil(m - 1e-9) - 1 + 2e-9
    return math.ceil(m * 100 - 1e-7) / 100


def _rnd(rk, x):
    """Ortalamayı seçilen kurala göre yuvarlar (app.js: RND[rk].f)."""
    if rk == 'down':
        return math.floor(x + 1e-9)
    if rk == 'near':
        return math.floor(x + .5 + 1e-9)
    if rk == 'up':
        return math.ceil(x - 1e-9)
    return math.floor(x * 100 + 1e-7) / 100


def need(target, mw, mid, minf=0, rk='down', hw=0, hww=0):
    """Gereken final notu (app.js: need). mw, hww: vize ve ödev ağırlığı (%); sonuç 100'den büyükse ulaşılamaz."""
    fw = 100 - mw - hww
    pay = _esik(rk, target) * 100 - mid * mw - hw * hww
    if fw <= 0:
        n = 0 if pay <= 0 else math.inf
    else:
        n = 0 if pay <= 0 else math.ceil(pay / fw - 1e-9)
    if n <= 100 and minf > n:
        n = minf
    return n


def average(scale, mw, mid, final, rk, hw=0, hww=0):
    """Ders ortalaması ve harf notu (app.js: calcs.avg ve letter). Dönen: (yuvarlanmış ortalama, harf)."""
    fw = 100 - mw - hww
    exact = mid * mw / 100 + hw * hww / 100 + final * fw / 100
    a = _rnd(rk, exact)
    for g in scale:
        if a >= g[1]:
            return a, g[0]
    return a, scale[-1][0]


def show(n):
    return '>100' if n > 100 else str(int(n))


# ---------------------------------------------------------------- metin dosyaları

# Yalnız bazı dillerde bulunan anahtarlar (ortalamayı yuvarlayan ölçek kullanan diller: tr, ku)
GRID = ['grid_h2', 'grid_p', 'grid_th', 'grid_note']   # ana sayfadaki tam tablo (yalnız bu metni olan dillerde)
OPTIONAL = {'vize': ['lead_round', 'fact_alt', 'ab_round'] + GRID, 'butunleme': ['lead_round', 'fact_alt', 'ab_round'] + GRID}


def load_texts(src, folder, codes, req, html_keys=(), lists=None):
    """_src/<folder>/<dil>.json dosyalarını okur ve en.json'daki anahtarlarla karşılaştırır."""
    out = {}
    for code in codes:
        p = os.path.join(src, folder, f'{code}.json')
        if not os.path.exists(p):
            continue
        t = json.loads(read(p))
        errs = [f'eksik: {k}' for k in req if k not in t]
        extra = set(t) - set(req) - {'_note'} - set(OPTIONAL.get(folder, ()))
        if extra:
            errs.append(f'bilinmeyen anahtar: {sorted(extra)}')
        for k, v in t.items():
            if k == '_note':
                continue
            if lists and k in lists:
                n = lists[k]
                if not (isinstance(v, list) and len(v) == n):
                    errs.append(f'{k}: {n} öğeli liste olmalı')
                continue
            if not isinstance(v, str) or not v.strip():
                errs.append(f'{k}: boş olmayan metin olmalı')
            elif '<' in v:
                if k not in html_keys and not k.endswith('_html'):
                    errs.append(f'{k}: HTML etiketi olamaz')
                elif ALLOWED_TAGS.sub('', v).count('<'):
                    errs.append(f'{k}: yalnızca <b>, <em>, <br> kullanılabilir')
        if errs:
            sys.exit(f'{folder}/{code}.json hatalı:\n  ' + '\n  '.join(errs))
        out[code] = t
    return out


def dec(x, sep, places=1):
    """Tam sayıysa tam, değilse verilen basamakla; ondalık ayırıcı dile göre."""
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f'{x:.{places}f}'.replace('.', sep)


# ---------------------------------------------------------------- 1) Vize X, final kaç?

VS = list(range(0, 101, 5))
# Tek tek "vize X" / "vize X bütünleme" sayfaları kullanıcı için yayında kalır ama noindex taşır, site haritasına girmez
# (22.12.2026: Google bunları kalıp sayfa sayıp dizinden attı; arama için ana sayfalardaki tam tablo kullanılır).
X_LISTED = False
WEIGHTS = (30, 40, 50, 60)
FLOOR = 50
# Not sistemine göre tablo satırları (hedef ortalamalar), özet kutuları ve "en yüksek harf" sorusunun harfi.
VIZE_CFG = {
    'aa': {'targets': [45, 50, 55, 60, 65, 70, 75, 80, 85, 90], 'facts': [50, 60, 70], 'top': 'AA'},
    'us': {'targets': [50, 60, 63, 67, 70, 73, 77, 80, 83, 87, 90, 93, 97], 'facts': [60, 70, 80], 'top': 'A'},
}
VIZE_REQ = ['dec', 'slug', 'name', 'chip', 'title', 'desc', 'h1_html', 'lead', 'facts_cap', 'fact_label', 't1_h2', 't1_p',
            'th_target', 'th_w', 'th_fw', 'legend_round', 'legend_no', 'legend_done', 't2_h2', 't2_p', 'legend_floor',
            'calc_h2', 'calc_p', 'back_link', 'how_h2', 'how_p_html', 'ex_h2', 'ex_ok_html', 'ex_ok_exact_html',
            'best_h2', 'best_p', 'best_row', 'imp_some', 'imp_none', 'others_h2', 'others_p', 'hub_h2', 'hub_p',
            's_ok', 's_no', 's_done', 'w_ok', 'w_no', 'w_done', 'faq_pass_q', 'faq_pass_a', 'faq_w30_q', 'faq_w30_a', 'faq_top_q', 'faq_top_a', 'faq_top_a_no',
            'faq_floor_q', 'faq_floor_a_some', 'faq_floor_a_zero', 'faq_floor_a_none',
            'faq_round_q', 'faq_round_a_diff', 'faq_round_a_same']
# Bütünleme sayfaları (yalnız TR): vize metinleri + ana sayfa (hub_*) + hesaplayıcı etiketleri (c_* → i18n anahtarının yerine)
BUT_CALC = ['tab_need', 'f_final_w', 'f_min_final', 'out_need', 'msg_impossible', 'msg_already', 'msg_baraj', 'th_need']
BUT_REQ = VIZE_REQ + ['hub_path', 'hub_name', 'hub_title', 'hub_desc', 'hub_h1_html', 'hub_lead', 'hub_card', 'hub_how_h2', 'hub_how_html',
                      'hub_faq_q1', 'hub_faq_a1', 'hub_faq_q2', 'hub_faq_a2', 'hub_faq_q3', 'hub_faq_a3'] + ['c_' + k for k in BUT_CALC]


class Vize:
    """Bir dil için "vize X" sayfalarının hesapları ve HTML'i."""

    kind = 'vize'

    def __init__(self, X, code, L=None):
        self.X, self.B, self.code, self.L = X, X.B, code, X.V[code] if L is None else L
        self.t = X.T[code]
        self.sk = self.B.LANG[code][5]
        if self.sk not in VIZE_CFG:
            sys.exit(f'vize/{code}.json: {self.sk} not sistemi için VIZE_CFG tanımı yok')
        self.cfg, self.scale = VIZE_CFG[self.sk], X.SCALES[self.sk]
        self.rk = X.ROUND[self.sk]
        self.alt = 'none' if self.rk == 'near' else 'near'
        pass_min = next(g[1] for g in self.scale if g[0] == X.PASS[self.sk])
        self.letters = {g[1]: g[0] for g in self.scale if g[1] >= pass_min}    # geçer notların harfi gösterilir
        self.top_t = next(g[1] for g in self.scale if g[0] == self.cfg['top'])
        if not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', self.L['slug'].format(v=0)) or '{v}' not in self.L['slug']:
            sys.exit(f'vize/{code}.json: slug küçük harf, rakam ve tire olmalı ve {{v}} içermeli')
        for v in VS:
            if len(self.L['title'].format(v=v)) > 65:
                sys.exit(f'vize/{code}.json: title {v} için 65 karakterden uzun')

    def slug(self, v):
        return self.L['slug'].format(v=v)

    def dir(self):
        return self.t['fin_slug']

    def tv(self):
        """Sayfadaki hesaplayıcının ve ortak bölümlerin metinleri."""
        return self.t

    def parent(self):
        return self.t['fin_name'], self.B.tool_url(self.code, self.X.T, 'fin')

    def group(self):
        return self.X.vize

    def url(self, v):
        return self.B.home_url(self.code) + self.dir() + '/' + self.slug(v) + '/'

    def tt(self, t):
        return f'{t} ({self.letters[t]})' if t in self.letters else str(t)

    def n(self, v, w, t, minf=0, rk=None):
        return need(t, w, v, minf, rk or self.rk)

    def sentence(self, v, w, t, kind='s'):
        """Hazır cümle: s_* hedefi anar (ağırlık bağlamdan belli), w_* ağırlığı anar (hedef bağlamdan belli)."""
        n = self.n(v, w, t)
        key = kind + ('_no' if n > 100 else '_done' if n == 0 else '_ok')
        return self.L[key].format(v=v, w=w, fw=100 - w, tt=self.tt(t), n=show(n))

    def table(self, v, minf):
        e, L = self.B.e, self.L
        head = ''.join(f'<th scope="col" data-w="{w}">{e(L["th_w"].format(w=w))}<small>{e(L["th_fw"].format(fw=100 - w))}</small></th>'
                       for w in WEIGHTS)
        rows, flags = '', set()
        for t in self.cfg['targets']:
            letter = f'<small>{e(self.letters[t])}</small>' if t in self.letters else ''
            cells = ''
            for w in WEIGHTS:
                n, a = self.n(v, w, t, minf), self.n(v, w, t, minf, self.alt)
                floor = bool(minf) and n == minf and self.n(v, w, t) < minf
                cls = 'na' if n > 100 else 'bj' if floor else 'ok' if n == 0 else ''
                flags.add(cls)
                main = f'<span dir="ltr">{e(show(n))}</span>' if n > 100 else show(n)
                small = f'<small dir="ltr">{e(show(a))}</small>' if show(a) != show(n) else ''
                cells += f'<td{(" class=" + chr(34) + cls + chr(34)) if cls else ""}>{main}{small}</td>'
            rows += f'<tr data-t="{t}"><th scope="row">{t}{letter}</th>{cells}</tr>'
        # data-*: node _src/check_pages.mjs bu değerlerle app.js'teki need() sonucunu görünen sayılarla karşılaştırır
        html = (f'<div class="tscroll"><table class="mtable" data-check="need" data-mid="{v}" data-minf="{minf}" data-scale="{self.sk}" '
                f'data-round="{self.rk}" data-alt="{self.alt}"><thead><tr><th scope="col">{e(L["th_target"])}</th>{head}</tr></thead>'
                f'<tbody>{rows}</tbody></table></div>')
        return html, flags

    def faq(self, v):
        L, f = self.L, self.cfg['facts']
        S = self.sentence
        tl, tops = self.cfg['top'], (30, 40, 50)
        if all(self.n(v, w, self.top_t) > 100 for w in tops):
            top_a = L['faq_top_a_no'].format(v=v, tl=tl, t=self.top_t)
        else:
            top_a = L['faq_top_a'].format(v=v, s=' '.join(S(v, w, self.top_t, 'w') for w in tops), tl=tl, t=self.top_t)
        items = [
            [L['faq_pass_q'].format(v=v), L['faq_pass_a'].format(v=v, s=S(v, 40, f[0]) + ' ' + S(v, 40, f[1]))],
            [L['faq_w30_q'].format(v=v), L['faq_w30_a'].format(v=v, s=' '.join(S(v, 30, t) for t in f))],
            [L['faq_top_q'].format(v=v, tl=tl), top_a],
        ]
        # baraj: ortalamanın 50'den azını istediği ilk durum (önce 0 < n < 50, yoksa garantili olan)
        order = [(w, t) for w in (40, 50, 30, 60) for t in self.cfg['targets']]
        low = [(w, t) for w, t in order if 0 < self.n(v, w, t) < FLOOR] or [(w, t) for w, t in order if self.n(v, w, t) == 0]
        if low:
            w, t = low[0]
            n0 = self.n(v, w, t)
            key = 'faq_floor_a_some' if n0 > 0 else 'faq_floor_a_zero'
            a = L[key].format(v=v, w=w, tt=self.tt(t), n0=show(n0), n=show(self.n(v, w, t, FLOOR)))
        else:
            a = L['faq_floor_a_none'].format(v=v)
        items.append([L['faq_floor_q'].format(v=v), a])
        # yuvarlama: iki kuralın farklı sonuç verdiği ilk durum
        diff = [(w, t) for w, t in [(40, f[0])] + order if show(self.n(v, w, t)) != show(self.n(v, w, t, 0, self.alt))
                and self.n(v, w, t) <= 100 and self.n(v, w, t, 0, self.alt) <= 100]
        if diff:
            w, t = diff[0]
            a = L['faq_round_a_diff'].format(v=v, w=w, tt=self.tt(t), n=show(self.n(v, w, t)), m=show(self.n(v, w, t, 0, self.alt)))
        else:
            a = L['faq_round_a_same'].format(v=v)
        items.append([L['faq_round_q'].format(v=v), a])
        return items

    def example(self, v):
        """Vize %40 ve ilk özet hedefi için adım adım hesap; sonuç 1–100 arasında değilse örnek yazılmaz."""
        L, t = self.L, self.cfg['facts'][0]
        n = self.n(v, 40, t)
        if not 0 < n <= 100:
            return ''
        th = _esik(self.rk, t)
        c, sep = v * 40 / 100, L['dec']
        r, x = th - c, (th * 100 - v * 40) / 60
        key = 'ex_ok_exact_html' if abs(x - round(x)) < 1e-9 else 'ex_ok_html'
        body = L[key].format(v=v, t=t, th=dec(th, sep), c=dec(c, sep), r=dec(r, sep), x=dec(x, sep), n=show(n))
        return f'<h2>{self.B.e(L["ex_h2"].format(v=v))}</h2><p>{body}</p>'

    def chips(self, rel, cur=None):
        e = self.B.e
        return '<div class="nums">' + ''.join(
            f'<a href="{rel}{self.slug(k)}/"{CUR if k == cur else ""}>{e(self.L["chip"].format(v=k))}</a>' for k in VS) + '</div>'

    def grid(self):
        """Ana sayfadaki tam tablo: satır = vize 0–100, sütun = hedef ortalama, vize %40 / final %60, baraj yok.
        Metni (grid_h2, grid_p, grid_th) olmayan dilde boş döner."""
        L, e = self.L, self.B.e
        if 'grid_h2' not in L:
            return ''
        f = self.cfg
        tg = [t for t in f['targets'] if t in set(f['facts']) | {80, self.top_t}]
        head = ''.join(f'<th scope="col" data-t="{t}">{t}' + (f'<small>{e(self.letters[t])}</small>' if t in self.letters else '') + '</th>' for t in tg)
        rows = ''
        for v in VS:
            cells = ''
            for t in tg:
                n = self.n(v, 40, t)
                cls = 'na' if n > 100 else 'ok' if n == 0 else ''
                main = f'<span dir="ltr">{e(show(n))}</span>' if n > 100 else show(n)
                cells += f'<td{(" class=" + chr(34) + cls + chr(34)) if cls else ""}>{main}</td>'
            rows += f'<tr data-mid="{v}"><th scope="row"><a href="{self.slug(v)}/">{v}</a></th>{cells}</tr>'
        return (f'<h2>{e(L["grid_h2"])}</h2><p>{e(L["grid_p"])}</p>'
                f'<div class="tscroll"><table class="mtable" data-check="need2" data-w="40" data-minf="0" data-round="{self.rk}"><thead><tr>'
                f'<th scope="col">{e(L["grid_th"])}</th>{head}</tr></thead><tbody>{rows}</tbody></table></div>'
                f'<p class="tnote">{"<br>".join(e(x) for x in [L["grid_note"], L["legend_no"]])}</p>')

    def hub(self):
        """Ana final hesaplayıcı sayfasına eklenen tam tablo ve liste."""
        e = self.B.e
        return (f'\n<section class="sec"><div class="wrap prose">{self.grid()}<h2>{e(self.L["hub_h2"])}</h2><p>{e(self.L["hub_p"])}</p>'
                f'{self.chips("")}</div></section>')

    def fact_alt(self, v, x):
        """Özet kutusunda, ortalama yuvarlanmıyorsa gereken not (yalnız sonuç değişiyorsa)."""
        n, m = self.n(v, 40, x), self.n(v, 40, x, 0, self.alt)
        return f'<br><small>{self.B.e(self.L["fact_alt"].format(m=show(m)))}</small>' if 'fact_alt' in self.L and m != n else ''

    def build(self, v, codes, tpl):
        B, L, t, e, code = self.B, self.L, self.tv(), self.B.e, self.code
        c = B.Ctx(code, self.X.T, self.X.built, self.X.legal_built, 2)
        c.t = t
        pname, purl = self.parent()
        f = self.cfg['facts']
        lead_n = self.n(v, 40, f[0])
        if not 0 < lead_n <= 100:
            sys.exit(f'vize/{code}.json: giriş cümlesi için vize {v}, %40, hedef {f[0]} sonucu 1–100 arasında olmalı')
        lead_m = self.n(v, 40, f[0], 0, self.alt)
        lead = L['lead_round' if 'lead_round' in L and lead_m != lead_n else 'lead'].format(v=v, t=f[0], a=show(lead_n), b=show(lead_m))
        # açıklamada cevap: {t} hedef ortalama, {ab} gereken not (yuvarlama sonucu değiştiriyorsa iki değer)
        ab = L['ab_round'].format(a=show(lead_n), b=show(lead_m)) if 'ab_round' in L and lead_m != lead_n else show(lead_n)
        title, desc, name = L['title'].format(v=v), L['desc'].format(v=v, t=f[0], ab=ab, a=show(lead_n)), L['name'].format(v=v)
        facts = ''.join(
            f'<li data-check="fact" data-mid="{v}" data-w="40" data-t="{x}" data-round="{self.rk}"><b dir="ltr">{e(show(self.n(v, 40, x)))}</b><span>{e(L["fact_label"].format(tt=self.tt(x)))}{self.fact_alt(v, x)}</span></li>' for x in f)
        t1, fl1 = self.table(v, 0)
        t2, fl2 = self.table(v, FLOOR)
        leg1 = [L['legend_round']] + ([L['legend_no']] if 'na' in fl1 else []) + ([L['legend_done']] if 'ok' in fl1 else [])
        leg2 = ([L['legend_floor']] if 'bj' in fl2 else []) + ([L['legend_no']] if 'na' in fl2 else [])
        best = ''
        for w in WEIGHTS:
            a, letter = average(self.scale, w, v, 100, self.rk)
            best += (f'<li data-check="best" data-mid="{v}" data-w="{w}" data-scale="{self.sk}" data-round="{self.rk}" data-avg="{dec(a, ".", 2)}" '
                     f'data-letter="{e(letter)}">{e(L["best_row"].format(w=w, fw=100 - w, avg=dec(a, L["dec"], 2), letter=letter))}</li>')
        q = urllib.parse.urlencode({'mid': v, 'midw': 40, 'minf': 0, 'target': self.X.PASS[self.sk].replace('−', '-'),
                                    'scale': self.sk, 'round': self.rk})
        calc = B.calc_need(t, True, mid=v)
        others = ''.join(f'<a class="tool" href="{h}"><b>{B.TOOL_ICONS[x]} {e(n)}</b><span>{e(t[f"{x}_card"])}</span>'
                         f'<i aria-hidden="true">→</i></a>' for x, (n, h) in zip(B.TOOLS, c.tools))
        faq = self.faq(v)
        pos = f'{self.kind}-{v}'
        main = f'''<main id="main">
<section class="thero"><div class="wrap">
<p class="crumbs"><a href="{c.home}">{e(t["brand"])}</a> {ARR} <a href="../">{e(pname)}</a> {ARR} {e(name)}</p>
<h1>{L["h1_html"].format(v=v)}</h1>
<p class="lead">{e(lead)}</p>
</div></section>
<section class="sec" style="padding-top:20px"><div class="wrap prose">
<p class="fcap">{e(L["facts_cap"].format(v=v))}</p><ul class="facts">{facts}</ul>
<h2>{e(L["t1_h2"].format(v=v))}</h2><p>{e(L["t1_p"])}</p>
{t1}
<p class="tnote">{"<br>".join(e(x) for x in leg1)}</p>
<h2>{e(L["t2_h2"])}</h2><p>{e(L["t2_p"])}</p>
{t2}
{("<p class=" + chr(34) + "tnote" + chr(34) + ">" + "<br>".join(e(x) for x in leg2) + "</p>") if leg2 else ""}
</div></section>
<section class="sec"><div class="wrap"><div class="head"><h2>{e(L["calc_h2"])}</h2><p>{e(L["calc_p"].format(v=v))}</p></div>
<div class="demo calc">{calc}</div>
<p class="scale-note">{e(t["scale_note"])} <a data-goatcounter-click="nh/{code.lower()}/{pos}-hesaplayici" href="../?{e(q)}">{e(L["back_link"])}</a></p></div></section>
<section class="sec"><div class="wrap prose"><h2>{e(L["how_h2"])}</h2><p>{L["how_p_html"]}</p>{self.example(v)}
<h2>{e(L["best_h2"].format(v=v))}</h2><p>{e(L["best_p"])}</p><ul class="plain">{best}</ul>
<p>{e(L["imp_some"] if "na" in fl1 else L["imp_none"])}</p></div></section>
<section class="sec"><div class="wrap prose"><h2>{e(L["others_h2"])}</h2><p>{e(L["others_p"])}</p>{self.chips("../", v)}</div></section>
<section class="sec"><div class="wrap"><div class="tcta reveal"><img src="{c.base}assets/img/logo.png" alt="" width="96" height="96">
<div><h2>{e(t["tool_cta_title"])}</h2><p>{e(t["tool_cta_text"])}</p>{B.stores(code, t, c.base, pos)}</div></div></div></section>
<section class="sec"><div class="wrap"><div class="head"><h2>{e(t["other_tools"])}</h2></div><div class="tools">{others}</div></div></section>
{B.faq_html(t["faq_h2"], faq)}
</main>'''
        url_of = lambda x: self.group()[x].url(v)
        url = url_of(code)
        graph = [
            B.org(),
            {'@type': 'WebPage', '@id': url + '#page', 'url': url, 'name': title, 'description': desc, 'inLanguage': code,
             'isPartOf': {'@id': B.SITE + '#website'}, 'publisher': {'@id': B.ORG}},
            {'@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': t['brand'], 'item': B.home_url(code)},
                {'@type': 'ListItem', 'position': 2, 'name': pname, 'item': purl},
                {'@type': 'ListItem', 'position': 3, 'name': name, 'item': url}]},
            B.faq_ld(faq, url),
        ]
        B.page(tpl, c, codes, title, desc, url, url_of, main, graph, f'{self.dir()}/{self.slug(v)}/index.html', listed=B.listed(codes) if X_LISTED else [])


class But(Vize):
    """Bir dil için "vize X, bütünlemeden kaç?" sayfaları ve /butunleme-notu-hesaplama/ ana sayfası.
    Hesap vize sayfalarıyla aynıdır: bütünleme notu finalin yerine geçer."""
    kind = 'but'

    def __init__(self, X, code):
        super().__init__(X, code, X.BUTL[code])
        self._tv = dict(self.t, **{k: self.L['c_' + k] for k in BUT_CALC})

    def dir(self):
        return self.L['hub_path']

    def tv(self):
        return self._tv

    def parent(self):
        return self.L['hub_name'], self.hub_url()

    def group(self):
        return self.X.but

    def hub_url(self):
        return self.B.home_url(self.code) + self.dir() + '/'

    def card(self, rel):
        e = self.B.e
        return (f'<a class="tool" href="{rel}{self.dir()}/"><b>{self.B.TOOL_ICONS["fin"]} {e(self.L["hub_name"])}</b>'
                f'<span>{e(self.L["hub_card"])}</span><i aria-hidden="true">→</i></a>')

    def build_hub(self, codes, tpl):
        B, L, t, e, code = self.B, self.L, self.tv(), self.B.e, self.code
        c = B.Ctx(code, self.X.T, self.X.built, self.X.legal_built, 1)
        c.t = t
        others = ''.join(f'<a class="tool" href="{h}"><b>{B.TOOL_ICONS[x]} {e(n)}</b><span>{e(t[f"{x}_card"])}</span>'
                         f'<i aria-hidden="true">→</i></a>' for x, (n, h) in zip(B.TOOLS, c.tools))
        faq = [[L[f'hub_faq_q{i}'], L[f'hub_faq_a{i}']] for i in (1, 2, 3)]
        main = f'''<main id="main">
<section class="thero"><div class="wrap">
<p class="crumbs"><a href="{c.home}">{e(t["brand"])}</a> {ARR} {e(L["hub_name"])}</p>
<h1>{L["hub_h1_html"]}</h1>
<p class="lead">{e(L["hub_lead"])}</p>
</div></section>
<section class="sec" style="padding-top:20px"><div class="wrap"><div class="demo calc">{B.calc_need(t, True)}</div>
<p class="scale-note">{e(t["scale_note"])}</p></div></section>
<section class="sec"><div class="wrap prose">{self.grid()}<h2>{e(L["hub_h2"])}</h2><p>{e(L["hub_p"])}</p>{self.chips("")}</div></section>
<section class="sec"><div class="wrap prose"><h2>{e(L["hub_how_h2"])}</h2><p>{L["hub_how_html"]}</p></div></section>
<section class="sec"><div class="wrap"><div class="tcta reveal"><img src="{c.base}assets/img/logo.png" alt="" width="96" height="96">
<div><h2>{e(t["tool_cta_title"])}</h2><p>{e(t["tool_cta_text"])}</p>{B.stores(code, t, c.base, "but")}</div></div></div></section>
<section class="sec"><div class="wrap"><div class="head"><h2>{e(t["other_tools"])}</h2></div><div class="tools">{others}</div></div></section>
{B.faq_html(t["faq_h2"], faq)}
</main>'''
        url_of = lambda x: self.X.but[x].hub_url()
        url = url_of(code)
        graph = [
            B.org(),
            {'@type': 'WebApplication', '@id': url + '#app', 'name': L['hub_name'], 'url': url, 'description': L['hub_desc'], 'inLanguage': code,
             'applicationCategory': 'EducationalApplication', 'operatingSystem': 'Any', 'offers': {'@type': 'Offer', 'price': '0', 'priceCurrency': 'USD'},
             'isPartOf': {'@id': B.SITE + '#website'}, 'publisher': {'@id': B.ORG}},
            {'@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': t['brand'], 'item': B.home_url(code)},
                {'@type': 'ListItem', 'position': 2, 'name': L['hub_name'], 'item': url}]},
            B.faq_ld(faq, url),
        ]
        B.page(tpl, c, codes, L['hub_title'], L['hub_desc'], url, url_of, main, graph, f'{self.dir()}/index.html', listed=B.listed(codes))


# ---------------------------------------------------------------- 2) Not dönüşüm sayfaları

BLOCK_REQ = {
    'conv': ['label_g', 'label_p', 'out', 'out_rev', 'msg_range', 'msg_range_p', 'msg_exact', 'msg_between', 'note'],
    'quick': ['h2', 'label', 'values'],
    'yoktable': ['h2', 'p', 'th_g', 'th_p'],
    'scale': ['scale', 'h2', 'p', 'th_letter', 'th_range', 'th_coef'],
    'prose': ['h2', 'html'],
    'sources': ['h2', 'checked', 'items'],
    'links': ['h2', 'items'],
}
PAGE_REQ = ['path', 'name', 'card', 'title', 'desc', 'h1_html', 'lead', 'blocks', 'faq']
TOKEN = re.compile(r'\[(yok|g|n_yok|range|min|max|coef|gpa|checked)(?::([^\]]*))?\]')
YOK_GROUPS = [(0, 50), (50, 100), (100, 150), (150, 200), (200, 250), (250, 301)]
CONV_JS = ("(function(){var D=document,B=D.getElementById('conv'),T=JSON.parse(B.dataset.t),"
           "R=[].map.call(D.querySelectorAll('tr[data-g]'),function(r){return{g:+r.dataset.g,p:+r.dataset.p,gs:r.cells[0].textContent,ps:r.cells[1].textContent}}),"
           "g=D.getElementById('cg'),p=D.getElementById('cp'),o=D.getElementById('co'),l=D.getElementById('cl'),m=D.getElementById('cm');"
           "function num(e){var v=parseFloat(String(e.value).replace(',','.'));return isNaN(v)?null:v}"
           "function f(s,a){return s.replace(/\\{(\\w+)\\}/g,function(_,k){return a[k]})}"
           "g.addEventListener('input',function(){var v=num(g);if(v===null)return;p.value='';var k=Math.round(v*100),r=R.filter(function(x){return x.g===k})[0];"
           "if(!r){o.textContent='\\u2014';l.textContent=f(T.out,{g:String(g.value).trim()});m.textContent=T.range;return}o.textContent=r.ps;l.textContent=f(T.out,{g:r.gs});m.textContent=T.note});"
           "p.addEventListener('input',function(){var v=num(p);if(v===null)return;g.value='';var lo=null,hi=null;"
           "R.forEach(function(x){if(x.p<=v&&(!lo||x.p>lo.p))lo=x;if(x.p>=v&&(!hi||x.p<hi.p))hi=x});l.textContent=T.rev;"
           "if(!lo||!hi){o.textContent='\\u2014';m.textContent=T.rangep;return}"
           "if(lo===hi){o.textContent=lo.gs;m.textContent=f(T.exact,{p:lo.ps,g:lo.gs})}"
           "else{o.textContent=lo.gs+' \\u2013 '+hi.gs;m.textContent=f(T.between,{p:String(p.value).trim(),g1:lo.gs,p1:lo.ps,g2:hi.gs,p2:hi.ps})}});})();")


def scale_rows(scale):
    """(harf, en düşük, en yüksek, katsayı) satırları; en yüksek = bir üst harfin alt sınırı − 1."""
    return [(g[0], g[1], 100 if i == 0 else scale[i - 1][1] - 1, g[2]) for i, g in enumerate(scale)]


class Tokens:
    """Metinlerdeki [yer tutucu]ları tablo değerleriyle değiştirir; bilinmeyen değer build'i durdurur."""

    def __init__(self, X, name, sep, months, date_fmt):
        self.X, self.name, self.sep, self.months, self.date_fmt = X, name, sep, months, date_fmt

    def num(self, x, places=2):
        return f'{x:.{places}f}'.replace('.', self.sep)

    def date(self, iso):
        y, mo, d = (int(x) for x in iso.split('-'))
        return self.date_fmt.format(d=d, month=self.months[mo - 1], y=y)

    def row(self, arg):
        sk, _, letter = arg.partition(':')
        for r in scale_rows(self.X.SCALES.get(sk, [])):
            if r[0] == letter:
                return r
        sys.exit(f'{self.name}: [{arg}] not sistemi ya da harf bulunamadı')

    def sub(self, m):
        kind, arg = m.group(1), m.group(2) or ''
        Y = self.X.yok
        if kind == 'n_yok':
            return str(len(Y['values']))
        if kind == 'checked':
            return self.date(Y['checked'])
        if kind in ('yok', 'g'):
            try:
                k = round(float(arg) * 100)
                v = self.X.yok_by[k]
            except (ValueError, KeyError):
                sys.exit(f'{self.name}: [{kind}:{arg}] YÖK tablosunda yok')
            return v.replace('.', self.sep) if kind == 'yok' else self.num(k / 100)
        if kind == 'gpa':
            sk, _, rest = arg.partition(':')
            tot = k = 0
            for part in rest.split(','):
                letter, _, cr = part.partition('=')
                tot += self.row(f'{sk}:{letter}')[3] * float(cr)
                k += float(cr)
            return self.num(tot / k)
        r = self.row(arg)
        return {'range': f'{r[1]}–{r[2]}', 'min': str(r[1]), 'max': str(r[2]), 'coef': self.num(r[3])}[kind]

    def __call__(self, s):
        out = TOKEN.sub(self.sub, s)
        if re.search(r'\[[a-z_]+(:[^\]]*)?\]', out):
            sys.exit(f'{self.name}: tanınmayan yer tutucu: {out[:120]}')
        return out


def html_ok(s, name):
    if ALLOWED_TAGS.sub('', s).count('<'):
        sys.exit(f'{name}: yalnızca <b>, <em>, <br> kullanılabilir')
    return s


def scale_table(e, tk, scale_key, scale, th):
    rows = ''.join(
        f'<tr data-letter="{e(l)}" data-min="{lo}" data-max="{hi}" data-coef="{c:g}"><th scope="row">{e(l)}</th>'
        f'<td dir="ltr">{lo}–{hi}</td><td dir="ltr">{tk.num(c)}</td></tr>' for l, lo, hi, c in scale_rows(scale))
    return (f'<div class="tscroll"><table class="mtable" data-check="scale" data-scale="{scale_key}"><thead><tr>'
            f'<th scope="col">{e(th[0])}</th><th scope="col">{e(th[1])}</th><th scope="col">{e(th[2])}</th></tr></thead><tbody>{rows}</tbody></table></div>')


def paragraphs(html):
    return ''.join(f'<p>{x}</p>' for x in html.split('<br><br>'))


def host(url):
    return urllib.parse.urlparse(url).netloc.replace('www.', '')


class Donusum:
    def __init__(self, X):
        self.X, self.B = X, X.B
        B = self.B
        Y = json.loads(read(os.path.join(B.SRC, 'donusum', 'yok_4_100.json')))
        vals = Y.get('values', [])
        nums = [float(v) for v in vals]
        if not (len(vals) == 301 and vals[0] == '100.00' and vals[-1] == '30.00' and all(a > b for a, b in zip(nums, nums[1:]))
                and all(re.fullmatch(r'\d+\.\d\d', v) for v in vals)):
            sys.exit('donusum/yok_4_100.json: values 4.00 → 1.00 için azalan 301 değer olmalı (100.00 … 30.00)')
        if not re.fullmatch(r'\d{4}-\d\d-\d\d', Y.get('checked', '')):
            sys.exit('donusum/yok_4_100.json: checked YYYY-AA-GG biçiminde olmalı')
        X.yok, X.yok_by = Y, {400 - i: v for i, v in enumerate(vals)}
        self.L, self.tk = {}, {}
        ref = None
        for code in X.built:
            p = os.path.join(B.SRC, 'donusum', f'{code}.json')
            if not os.path.exists(p):
                continue
            t = json.loads(read(p))
            name = f'donusum/{code}.json'
            miss = [k for k in ('dec', 'months', 'date_fmt', 'more_h2', 'pages') if k not in t]
            if miss or len(t.get('months', [])) != 12:
                sys.exit(f'{name}: eksik ya da hatalı: {miss or "months (12 ay olmalı)"}')
            for key, pg in t['pages'].items():
                errs = [f'{key}: eksik {k}' for k in PAGE_REQ if k not in pg]
                for i, b in enumerate(pg.get('blocks', [])):
                    req = BLOCK_REQ.get(b.get('type'))
                    if req is None:
                        errs.append(f'{key} blok {i}: bilinmeyen tür {b.get("type")}')
                    else:
                        errs += [f'{key} blok {i} ({b["type"]}): eksik {k}' for k in req if k not in b]
                if not all(isinstance(x, list) and len(x) == 2 for x in pg.get('faq', [])) or not 4 <= len(pg.get('faq', [])) <= 6:
                    errs.append(f'{key}: faq 4–6 adet [soru, cevap] olmalı')
                if errs:
                    sys.exit(f'{name} hatalı:\n  ' + '\n  '.join(errs))
            self.L[code], self.tk[code] = t, Tokens(X, name, t['dec'], t['months'], t['date_fmt'])
            ref = ref or t
        self.keys = list(json.loads(read(os.path.join(B.SRC, 'donusum', 'en.json')))['pages']) if os.path.exists(
            os.path.join(B.SRC, 'donusum', 'en.json')) else (list(ref['pages']) if ref else [])
        for code, t in self.L.items():
            if set(t['pages']) - set(self.keys):
                sys.exit(f'donusum/{code}.json: bilinmeyen sayfa anahtarı {sorted(set(t["pages"]) - set(self.keys))}')

    def codes(self, key):
        return [c for c in self.X.built if c in self.L and key in self.L[c]['pages']]

    def path(self, code, key):
        t = self.X.T[code]
        p = self.L[code]['pages'][key]['path'].format(fin_slug=t['fin_slug'], avg_slug=t['avg_slug'], gpa_slug=t['gpa_slug'])
        if not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*(/[a-z0-9]+(-[a-z0-9]+)*)*', p):
            sys.exit(f'donusum/{code}.json: {key}.path küçük harf, rakam, tire ve / olmalı')
        return p

    def url(self, code, key):
        return self.B.home_url(code) + self.path(code, key) + '/'

    def cards(self, code, rel):
        """Sayfaların kart bağlantıları (hesaplayıcı sayfasındaki "ilgili sayfalar" bölümü için)."""
        e, out = self.B.e, ''
        for key in self.keys:
            if code in self.codes(key):
                pg = self.L[code]['pages'][key]
                out += (f'<a class="tool" href="{rel}{self.path(code, key)}/"><b>{e(pg["name"])}</b>'
                        f'<span>{e(self.tk[code](pg["card"]))}</span><i aria-hidden="true">→</i></a>')
        return out

    def target(self, code, c, up, ref):
        """Bağlantı hedefini adrese çevirir; o dilde karşılığı yoksa None."""
        kind, _, arg = ref.partition(':')
        if kind == 'tool' and arg in self.B.TOOLS:
            return c.tools[self.B.TOOLS.index(arg)][1]
        if kind == 'page':
            return f'{up}{self.path(code, arg)}/' if code in self.codes(arg) else None
        if kind == 'uni' and arg == 'hub':
            return self.X.uni_hub_rel(code, up)
        if kind == 'src':
            if arg not in self.X.yok['sources']:
                sys.exit(f'donusum/{code}.json: kaynak anahtarı yok: {arg}')
            return self.X.yok['sources'][arg]
        sys.exit(f'donusum/{code}.json: bilinmeyen bağlantı hedefi {ref}')

    def block(self, code, c, up, b, state):
        e, tk, Y = self.B.e, self.tk[code], self.X.yok
        kind = b['type']
        h2 = f'<h2>{e(tk(b["h2"]))}</h2>' if b.get('h2') else ''
        p = f'<p>{e(tk(b["p"]))}</p>' if b.get('p') else ''
        if kind == 'prose':
            return h2 + paragraphs(html_ok(tk(b['html']), f'donusum/{code}.json'))
        if kind == 'scale':
            if b['scale'] not in self.X.SCALES:
                sys.exit(f'donusum/{code}.json: bilinmeyen not sistemi {b["scale"]}')
            return h2 + p + scale_table(e, tk, b['scale'], self.X.SCALES[b['scale']], (b['th_letter'], b['th_range'], b['th_coef']))
        if kind == 'quick':
            items = ''.join(f'<li><b dir="ltr">{tk("[yok:%s]" % v)}</b><span>{e(b["label"].format(g=tk("[g:%s]" % v)))}</span></li>' for v in b['values'])
            return h2 + f'<ul class="facts">{items}</ul>'
        if kind == 'conv':
            state['conv'] = True
            T = {'out': b['out'], 'rev': b['out_rev'], 'range': b['msg_range'], 'rangep': b['msg_range_p'], 'exact': b['msg_exact'],
                 'between': b['msg_between'], 'note': b['note']}
            g0, p0 = tk('[g:3.00]'), tk('[yok:3.00]')
            return (h2 + p + f'<div class="demo calc conv" id="conv" data-t="{e(json.dumps(T, ensure_ascii=False, separators=(",", ":")))}">'
                    f'<div class="fields"><label>{e(b["label_g"])}<input id="cg" inputmode="decimal" autocomplete="off" value="{g0}"></label>'
                    f'<label>{e(b["label_p"])}<input id="cp" inputmode="decimal" autocomplete="off" placeholder="75"></label></div>'
                    f'<div class="out one"><div><small id="cl">{e(b["out"].format(g=g0))}</small><b dir="ltr" id="co">{p0}</b></div></div>'
                    f'<p class="note" id="cm" aria-live="polite">{e(b["note"])}</p></div>')
        if kind == 'yoktable':
            vals, sep = Y['values'], tk.sep
            lab = lambda i: tk.num((400 - i) / 100)
            jump = ''.join(f'<a href="#g{400 - a}">{lab(a)} – {lab(z - 1)}</a>' for a, z in YOK_GROUPS)
            out = h2 + p + f'<div class="nums">{jump}</div>'
            for a, z in YOK_GROUPS:
                rows = ''.join(f'<tr data-g="{400 - i}" data-p="{vals[i]}"><th scope="row">{lab(i)}</th><td>{vals[i].replace(".", sep)}</td></tr>'
                               for i in range(a, z))
                out += (f'<h3 id="g{400 - a}">{lab(a)} – {lab(z - 1)}</h3><table class="pairs" dir="ltr"><thead><tr><th scope="col">{e(b["th_g"])}</th>'
                        f'<th scope="col">{e(b["th_p"])}</th></tr></thead><tbody>{rows}</tbody></table>')
            return out
        if kind == 'sources':
            items = ''
            for label, ref in b['items']:
                u = self.target(code, c, up, ref)
                items += f'<li>{e(tk(label))} <a href="{e(u)}" target="_blank" rel="noopener noreferrer">{e(host(u))}</a></li>'
            return h2 + f'<ul class="plain src">{items}</ul><p class="tnote">{e(tk(b["checked"]))}</p>'
        if kind == 'links':
            items = ''
            for label, ref in b['items']:
                u = self.target(code, c, up, ref)
                if u:
                    items += f'<li><a href="{e(u)}">{e(tk(label))}</a></li>'
            return (h2 + f'<ul class="plain">{items}</ul>') if items else ''
        return ''

    def build_page(self, code, key, codes, tpl):
        B, e, tk = self.B, self.B.e, self.tk[code]
        t, pg = self.X.T[code], self.L[code]['pages'][key]
        path = self.path(code, key)
        depth = path.count('/') + 1
        c = B.Ctx(code, self.X.T, self.X.built, self.X.legal_built, depth)
        up = '../' * depth
        state = {}
        body = '\n'.join(x for x in (self.block(code, c, up, b, state) for b in pg['blocks']) if x)
        title, desc, name = tk(pg['title']), tk(pg['desc']), pg['name']
        faq = [[tk(q), tk(a)] for q, a in pg['faq']]
        gpa_name, gpa_href = c.tools[B.TOOLS.index('gpa')]
        pos = f'donusum-{key}'
        script = f'\n<script>{CONV_JS}</script>' if state.get('conv') else ''
        main = f'''<main id="main">
<section class="thero"><div class="wrap">
<p class="crumbs"><a href="{c.home}">{e(t["brand"])}</a> {ARR} <a href="{gpa_href}">{e(gpa_name)}</a> {ARR} {e(name)}</p>
<h1>{html_ok(tk(pg["h1_html"]), key)}</h1>
<p class="lead">{e(tk(pg["lead"]))}</p>
</div></section>
<section class="sec" style="padding-top:20px"><div class="wrap prose">
{body}
</div></section>
<section class="sec"><div class="wrap"><div class="tcta reveal"><img src="{c.base}assets/img/logo.png" alt="" width="96" height="96">
<div><h2>{e(t["tool_cta_title"])}</h2><p>{e(t["tool_cta_text"])}</p>{B.stores(code, t, c.base, pos)}</div></div></div></section>
{B.faq_html(t["faq_h2"], faq)}
</main>{script}'''
        url_of = lambda x: self.url(x, key)
        url = url_of(code)
        graph = [
            B.org(),
            {'@type': 'WebPage', '@id': url + '#page', 'url': url, 'name': title, 'description': desc, 'inLanguage': code,
             'isPartOf': {'@id': B.SITE + '#website'}, 'publisher': {'@id': B.ORG}},
            {'@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': t['brand'], 'item': B.home_url(code)},
                {'@type': 'ListItem', 'position': 2, 'name': gpa_name, 'item': B.tool_url(code, self.X.T, 'gpa')},
                {'@type': 'ListItem', 'position': 3, 'name': name, 'item': url}]},
            B.faq_ld(faq, url),
        ]
        scale = next((b['scale'] for b in pg['blocks'] if b['type'] == 'scale'), None)
        B.page(tpl, c, codes, title, desc, url, url_of, main, graph, f'{path}/index.html', scale)

    def build(self, tpl):
        n = 0
        for key in self.keys:
            codes = self.codes(key)
            for code in codes:
                self.build_page(code, key, codes, tpl)
                n += 1
            if codes:
                self.X.groups.append((lambda c, key=key: self.url(c, key), '0.8', codes))
        return n


# ---------------------------------------------------------------- 3) Üniversite sayfaları

UNI_TEXT_REQ = ['dec', 'months', 'hub_path', 'slug_suffix', 'hub_name', 'hub_card', 'hub_title', 'hub_desc', 'hub_h1_html', 'hub_lead',
                'hub_list_h2', 'hub_how_h2', 'hub_how_html', 'hub_missing_h2', 'hub_missing_html', 'hub_faq', 'title', 'desc', 'desc_tail', 'h1_html',
                'card', 'facts_h2', 'fact_system', 'fact_weights', 'fact_floor', 'fact_pass', 'fact_gpa', 'fact_round', 'calc_h2', 'calc_p', 'calc_p0',
                'calc_note', 'scale_h2', 'th_letter', 'th_range', 'th_coef', 'th_status', 'st_gecer', 'st_kosullu', 'st_basarisiz',
                'need_h2', 'need_p', 'need_p0', 'need_note', 'need_note0', 'round_none', 'round_near', 'th_mid', 'notes_h2', 'sources_h2', 'checked', 'disclaimer',
                'others_h2', 'all_link', 'faq_pass_q', 'faq_floor_q', 'faq_weights_q', 'faq_system_q', 'faq_gpa_q', 'faq_scale_q', 'faq_scale_a']
UNI_FACTS = ('system', 'weights', 'floor', 'pass', 'gpa', 'round')
UNI_KEY = 'uni'       # sayfaya özel not sisteminin app.js'teki anahtarı


class Uni:
    """Üniversiteye özel sayfalar (şimdilik yalnız TR): /universite/ ve /universite/<slug>-not-ortalamasi-hesaplama/"""

    def __init__(self, X, code='tr'):
        self.X, self.B, self.code = X, X.B, code
        p = os.path.join(X.B.SRC, 'universities', f'{code}.json')
        self.on = code in X.built and os.path.exists(p)
        if not self.on:
            return
        d = json.loads(read(p))
        self.L, self.U = d.get('texts', {}), d.get('universities', [])
        name = f'universities/{code}.json'
        errs = [f'texts: eksik {k}' for k in UNI_TEXT_REQ if k not in self.L]
        seen = set()
        for u in self.U:
            who = u.get('slug', '?')
            errs += [f'{who}: eksik {k}' for k in ('slug', 'name', 'short', 'city', 'checked', 'lead', 'scale', 'sources', *UNI_FACTS) if k not in u]
            if errs:
                continue
            if not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', u['slug']) or u['slug'] in seen:
                errs.append(f'{who}: slug küçük harf, rakam ve tire olmalı ve bir kez geçmeli')
            seen.add(u['slug'])
            if not re.fullmatch(r'\d{4}-\d\d-\d\d', u['checked']):
                errs.append(f'{who}: checked YYYY-AA-GG olmalı')
            if sum(bool(u[k]) for k in ('system', 'weights', 'floor', 'pass')) < 3:
                errs.append(f'{who}: system/weights/floor/pass alanlarından en az üçü dolu olmalı (doğrulanamıyorsa üniversiteyi listeden çıkar)')
            if not u['sources'] or not all(x.get('title') and str(x.get('url', '')).startswith('https://') for x in u['sources']):
                errs.append(f'{who}: sources en az bir {{title, url}} içermeli')
            sc = u['scale']
            rows = sc.get('rows') or []
            mins = [r[1] for r in rows]
            if not rows or mins != sorted(mins, reverse=True) or mins[-1] != 0 or any(r[3] not in ('gecer', 'kosullu', 'basarisiz') for r in rows):
                errs.append(f'{who}: scale.rows [harf, en düşük puan, katsayı, durum] olmalı; puanlar azalan sırada ve son satır 0')
            elif sc.get('builtin'):
                ref = X.SCALES.get(sc['builtin'])
                if ref is None or [[r[0], r[1], r[2]] for r in rows] != [[g[0], g[1], g[2]] for g in ref]:
                    errs.append(f'{who}: scale.rows, app.js içindeki {sc["builtin"]} ölçeğiyle birebir aynı değil; builtin alanını kaldır ya da tabloyu düzelt')
            else:
                letters = [r[0] for r in rows]
                if sc.get('round') not in ('down', 'near', 'up', 'none') or sc.get('pass') not in letters or not sc.get('label') or \
                        len(sc.get('demo', [])) != 3 or any(x not in letters for x in sc.get('demo', [])):
                    errs.append(f'{who}: özel ölçekte label, round, pass ve demo (3 harf) gerekli')
            if u.get('need') and (not u.get('calc') or any(x not in [r[0] for r in rows] for x in u['need'].get('targets', []))):
                errs.append(f'{who}: need.targets tablodaki harflerden oluşmalı ve calc (midw, minf) tanımlı olmalı')
        if errs:
            sys.exit(f'{name} hatalı:\n  ' + '\n  '.join(errs))
        self.tk = Tokens(X, name, self.L['dec'], self.L['months'], '{d} {month} {y}')

    def hub_url(self):
        return self.B.home_url(self.code) + self.L['hub_path'] + '/'

    def dir(self, u):
        return u['slug'] + self.L['slug_suffix']

    def url(self, u):
        return self.hub_url() + self.dir(u) + '/'

    def rk(self, u):
        sc = u['scale']
        return self.X.ROUND[sc['builtin']] if sc.get('builtin') else sc['round']

    def scale_html(self, u):
        e, L, sc, tk = self.B.e, self.L, u['scale'], self.tk
        key = sc.get('builtin') or UNI_KEY
        trs = ''
        for l, lo, hi, c in scale_rows([[r[0], r[1], r[2]] for r in sc['rows']]):
            st = next(r[3] for r in sc['rows'] if r[0] == l)
            trs += (f'<tr data-letter="{e(l)}" data-min="{lo}" data-max="{hi}" data-coef="{c:g}"><th scope="row">{e(l)}</th><td dir="ltr">{lo}–{hi}</td>'
                    f'<td dir="ltr">{tk.num(c)}</td><td class="st-{st}">{e(L["st_" + st])}</td></tr>')
        return (f'<div class="tscroll"><table class="mtable" data-check="scale" data-scale="{key}"><thead><tr><th scope="col">{e(L["th_letter"])}</th>'
                f'<th scope="col">{e(L["th_range"])}</th><th scope="col">{e(L["th_coef"])}</th><th scope="col">{e(L["th_status"])}</th></tr></thead>'
                f'<tbody>{trs}</tbody></table></div>')

    def need_html(self, u):
        e, L = self.B.e, self.L
        w, minf, rk = u['calc']['midw'], u['calc']['minf'], self.rk(u)
        mins = {r[0]: r[1] for r in u['scale']['rows']}
        tg = u['need']['targets']
        head = ''.join(f'<th scope="col" data-t="{mins[x]}">{e(x)}<small dir="ltr">≥ {mins[x]}</small></th>' for x in tg)
        rows = ''
        for mid in range(0, 101, 10):
            cells = ''
            for x in tg:
                n = need(mins[x], w, mid, minf, rk)
                floor = bool(minf) and n == minf and need(mins[x], w, mid, 0, rk) < minf
                cls = 'na' if n > 100 else 'bj' if floor else 'ok' if n == 0 else ''
                main = f'<span dir="ltr">{e(show(n))}</span>' if n > 100 else show(n)
                cells += f'<td{(" class=" + chr(34) + cls + chr(34)) if cls else ""}>{main}</td>'
            rows += f'<tr data-mid="{mid}"><th scope="row">{mid}</th>{cells}</tr>'
        intro = L['need_p' if minf else 'need_p0'].format(w=w, fw=100 - w, minf=minf, round=L['round_' + ('near' if rk == 'near' else 'none')])
        return (f'<h2>{e(L["need_h2"].format(short=u["short"]))}</h2><p>{e(intro)}</p>'
                f'<div class="tscroll"><table class="mtable" data-check="need2" data-w="{w}" data-minf="{minf}" data-round="{rk}"><thead><tr>'
                f'<th scope="col">{e(L["th_mid"])}</th>{head}</tr></thead><tbody>{rows}</tbody></table></div>'
                f'<p class="tnote">{e(L["need_note" if minf else "need_note0"].format(minf=minf))}</p>')

    def faq(self, u):
        L, f = self.L, {'short': u['short'], 'name': u['name']}
        out = [[L[f'faq_{k}_q'].format(**f), u[k]] for k in ('pass', 'floor', 'weights', 'system') if u.get(k)]
        sc = u['scale']
        lst = ', '.join(f'{l} {lo}–{hi} ({self.tk.num(c)})' for l, lo, hi, c in scale_rows([[r[0], r[1], r[2]] for r in sc['rows']]))
        out.append([L['faq_scale_q'].format(**f), L['faq_scale_a'].format(title=sc['title'], list=lst)])
        if u.get('gpa'):
            out.append([L['faq_gpa_q'].format(**f), u['gpa']])
        return out

    def build_uni(self, u, tpl):
        B, e, L, code = self.B, self.B.e, self.L, self.code
        t = self.X.T[code]
        c = B.Ctx(code, self.X.T, self.X.built, self.X.legal_built, 2)
        f = {'short': u['short'], 'name': u['name'], 'city': u['city']}
        sc = u['scale']
        title, desc = L['title'].format(**f), L['desc'].format(**f)
        # arama sonucundaki açıklama üniversitenin kendi kuralıyla başlar: girişten 165 karaktere sığan cümleler
        own = ''
        for s in re.split(r'(?<=\.) (?=[A-ZÇĞİÖŞÜ])', u['lead']):
            if len(own) + len(s) > 155:
                break
            own = (own + ' ' + s).strip()
        desc = own + (' ' + L['desc_tail'] if len(own) + len(L["desc_tail"]) < 155 else '') if own else desc
        if u.get('title'):            # okula özel başlık (arama sorgusuyla birebir)
            title = u['title']
        elif u['short'] == u['name'] or len(title) > 60:   # ad iki kez geçmesin; arama sonucunda kesilmesin
            title = title.split(' – ')[0]
        facts = ''.join(f'<div><dt>{e(L["fact_" + k])}</dt><dd>{e(u[k])}</dd></div>' for k in UNI_FACTS if u.get(k))
        key = sc.get('builtin') or UNI_KEY
        custom = None if sc.get('builtin') else {'key': UNI_KEY, 'scale': [[r[0], r[1], r[2]] for r in sc['rows']], 'round': sc['round'],
                                                 'pass': sc['pass'], 'demo': sc['demo']}
        extra = None if sc.get('builtin') else (UNI_KEY, sc['label'])
        w, minf = (u.get('calc') or {}).get('midw', 40), (u.get('calc') or {}).get('minf', 0)
        calc = (f'<div class="demo calc"><div class="tabs" role="tablist"><button type="button" role="tab" class="on" aria-selected="true" data-tab="a">{e(t["tab_avg"])}</button>'
                f'<button type="button" role="tab" aria-selected="false" data-tab="b">{e(t["tab_need"])}</button>'
                f'<button type="button" role="tab" aria-selected="false" data-tab="c">{e(t["tab_gpa"])}</button></div>'
                f'<div class="pane on" id="pane-a">{B.calc_avg(t, True, midw=w, extra=extra)}</div>'
                f'<div class="pane" id="pane-b">{B.calc_need(t, True, midw=w, minf=minf, extra=extra)}</div>'
                f'<div class="pane" id="pane-c">{B.calc_gpa(t, extra)}</div></div>')
        notes = ''
        if u.get('notes'):
            notes = f'<h2>{e(L["notes_h2"])}</h2><ul class="plain">' + ''.join(f'<li>{e(x)}</li>' for x in u['notes']) + '</ul>'
        srcs = ''.join(f'<li>{e(x["title"])} <a href="{e(x["url"])}" target="_blank" rel="noopener noreferrer">{e(host(x["url"]))}</a></li>' for x in u['sources'])
        others = ''.join(f'<a href="../{self.dir(o)}/"{CUR if o is u else ""}>{e(o["short"])}</a>' for o in self.U)
        faq = self.faq(u)
        pos = f'uni-{u["slug"]}'
        main = f'''<main id="main">
<section class="thero"><div class="wrap">
<p class="crumbs"><a href="{c.home}">{e(t["brand"])}</a> {ARR} <a href="../">{e(L["hub_name"])}</a> {ARR} {e(u["short"])}</p>
<h1>{html_ok(L["h1_html"].format(**{k: e(v) for k, v in f.items()}), "h1_html")}</h1>
<p class="lead">{e(u["lead"])}</p>
</div></section>
<section class="sec" style="padding-top:20px"><div class="wrap prose">
<h2>{e(L["facts_h2"].format(**f))}</h2>
<dl class="kv">{facts}</dl>
</div></section>
<section class="sec"><div class="wrap"><div class="head"><h2>{e(L["calc_h2"].format(**f))}</h2><p>{e(L["calc_p" if minf else "calc_p0"].format(w=w, minf=minf, **f))}</p></div>
{calc}
<p class="scale-note">{e(L["calc_note"])}</p></div></section>
<section class="sec"><div class="wrap prose">
<h2>{e(L["scale_h2"].format(**f))}</h2><p>{e(sc["title"])}</p>
{self.scale_html(u)}
{("<p class=" + chr(34) + "tnote" + chr(34) + ">" + e(sc["note"]) + "</p>") if sc.get("note") else ""}
{self.need_html(u) if u.get("need") else ""}
{notes}
<h2>{e(L["sources_h2"])}</h2><ul class="plain src">{srcs}</ul>
<p class="tnote">{e(L["checked"].format(date=self.tk.date(u["checked"])))}<br>{e(L["disclaimer"])}</p>
<h2>{e(L["others_h2"])}</h2><div class="nums">{others}<a href="../">{e(L["all_link"])}</a></div>
</div></section>
<section class="sec"><div class="wrap"><div class="tcta reveal"><img src="{c.base}assets/img/logo.png" alt="" width="96" height="96">
<div><h2>{e(t["tool_cta_title"])}</h2><p>{e(t["tool_cta_text"])}</p>{B.stores(code, t, c.base, pos)}</div></div></div></section>
{B.faq_html(t["faq_h2"], faq)}
</main>'''
        url = self.url(u)
        graph = [
            B.org(),
            {'@type': 'WebPage', '@id': url + '#page', 'url': url, 'name': title, 'description': desc, 'inLanguage': code,
             'isPartOf': {'@id': B.SITE + '#website'}, 'publisher': {'@id': B.ORG},
             'about': {'@type': 'CollegeOrUniversity', 'name': u['name']}, 'citation': [x['url'] for x in u['sources']]},
            {'@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': t['brand'], 'item': B.home_url(code)},
                {'@type': 'ListItem', 'position': 2, 'name': L['hub_name'], 'item': self.hub_url()},
                {'@type': 'ListItem', 'position': 3, 'name': u['name'], 'item': url}]},
            B.faq_ld(faq, url),
        ]
        B.page(tpl, c, [code], title, desc, url, lambda x: url, main, graph, f'{L["hub_path"]}/{self.dir(u)}/index.html', key, custom)

    def build_hub(self, tpl):
        B, e, L, code = self.B, self.B.e, self.L, self.code
        t = self.X.T[code]
        c = B.Ctx(code, self.X.T, self.X.built, self.X.legal_built, 1)
        cards = ''.join(f'<a class="tool" href="{self.dir(u)}/"><b>{e(u["name"])}</b><span>{e(L["card"].format(city=u["city"], short=u["short"], name=u["name"]))}</span>'
                        f'<i aria-hidden="true">→</i></a>' for u in self.U)
        tools = ''.join(f'<a class="tool" href="{h}"><b>{B.TOOL_ICONS[x]} {e(n)}</b><span>{e(t[f"{x}_card"])}</span><i aria-hidden="true">→</i></a>'
                        for x, (n, h) in zip(B.TOOLS, c.tools))
        faq = L['hub_faq']
        main = f'''<main id="main">
<section class="thero"><div class="wrap">
<p class="crumbs"><a href="{c.home}">{e(t["brand"])}</a> {ARR} {e(L["hub_name"])}</p>
<h1>{html_ok(L["hub_h1_html"], "hub_h1_html")}</h1>
<p class="lead">{e(L["hub_lead"])}</p>
</div></section>
<section class="sec" style="padding-top:20px"><div class="wrap"><div class="head"><h2>{e(L["hub_list_h2"])}</h2></div><div class="tools">{cards}</div></div></section>
<section class="sec"><div class="wrap prose"><h2>{e(L["hub_how_h2"])}</h2>{paragraphs(html_ok(L["hub_how_html"], "hub_how_html"))}
<h2>{e(L["hub_missing_h2"])}</h2>{paragraphs(html_ok(L["hub_missing_html"], "hub_missing_html"))}</div></section>
<section class="sec"><div class="wrap"><div class="tools">{tools}</div></div></section>
<section class="sec"><div class="wrap"><div class="tcta reveal"><img src="{c.base}assets/img/logo.png" alt="" width="96" height="96">
<div><h2>{e(t["tool_cta_title"])}</h2><p>{e(t["tool_cta_text"])}</p>{B.stores(code, t, c.base, "uni")}</div></div></div></section>
{B.faq_html(t["faq_h2"], faq)}
</main>'''
        url = self.hub_url()
        graph = [
            B.org(),
            {'@type': 'CollectionPage', '@id': url + '#page', 'url': url, 'name': L['hub_title'], 'description': L['hub_desc'], 'inLanguage': code,
             'isPartOf': {'@id': B.SITE + '#website'}, 'publisher': {'@id': B.ORG}, 'hasPart': [{'@type': 'WebPage', 'name': u['name'], 'url': self.url(u)} for u in self.U]},
            {'@type': 'BreadcrumbList', 'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': t['brand'], 'item': B.home_url(code)},
                {'@type': 'ListItem', 'position': 2, 'name': L['hub_name'], 'item': url}]},
            B.faq_ld(faq, url),
        ]
        B.page(tpl, c, [code], L['hub_title'], L['hub_desc'], url, lambda x: url, main, graph, f'{L["hub_path"]}/index.html')

    def build(self, tpl):
        if not self.on or not self.U:
            return 0
        self.build_hub(tpl)
        self.X.groups.append((lambda c: self.hub_url(), '0.8', [self.code]))
        for u in self.U:
            self.build_uni(u, tpl)
            self.X.groups.append((lambda c, u=u: self.url(u), '0.8', [self.code]))
        return len(self.U) + 1


class UniGpa:
    """Üniversiteye özel not ortalaması sayfaları (en, ko, ru): /<dil>/universities/ ve /<dil>/universities/<slug><ek>/
    Yalnız harf → puan tablosu ve ortalama; vize/final kuralı içermez. Veri: _src/universities/gpa_<dil>.json"""

    def __init__(self, X, code):
        self.X, self.B, self.code = X, X.B, code
        d = json.loads(read(os.path.join(X.B.SRC, 'universities', f'gpa_{code}.json')))
        self.L, self.U = d['texts'], d['universities']
        errs, seen = [], set()
        for u in self.U:
            who, pts = f'gpa_{code}.json {u.get("slug", "?")}', [r[1] for r in u['rows']]
            if not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', u['slug']) or u['slug'] in seen:
                errs.append(f'{who}: slug hatalı ya da tekrar')
            seen.add(u['slug'])
            if pts != sorted(pts, reverse=True) or len({r[0] for r in u['rows']}) != len(pts):
                errs.append(f'{who}: rows puana göre azalan sırada ve harfler tekil olmalı')
            if len(u['demo']) != 3 or any(x not in [r[0] for r in u['rows']] for x in u['demo']):
                errs.append(f'{who}: demo tablodaki 3 harften oluşmalı')
            if not u['sources'] or not all(x[1].startswith('https://') for x in u['sources']):
                errs.append(f'{who}: kaynak gerekli')
        if errs:
            sys.exit('\n  '.join(errs))

    def hub_url(self):
        return self.B.home_url(self.code) + self.L['hub_path'] + '/'

    def dir(self, u):
        return u['slug'] + self.L['slug_suffix']

    def url(self, u):
        return self.hub_url() + self.dir(u) + '/'

    def num(self, x):
        s = f'{x:.2f}'.rstrip('0')
        return (s + '0' if s.endswith('.') else s).replace('.', self.L['dec'])

    def fmt(self, u):
        return {'short': u['short'], 'name': u['name'], 'max': self.num(u['rows'][0][1])}

    def card(self, rel):
        e = self.B.e
        return (f'<a class="tool" href="{rel}{self.L["hub_path"]}/"><b>{e(self.L["hub_name"])}</b><span>{e(self.L["hub_card"])}</span>'
                f'<i aria-hidden="true">→</i></a>')

    def table(self, u):
        e, L = self.B.e, self.L
        rng, ext = len(u['rows'][0]) > 2 and u['rows'][0][2] is not None, len(u['rows'][0]) > 4
        head = [L['th_letter']] + ([L['th_range']] if rng else []) + [L['th_points']] + ([L['th_extra']] if ext else [])
        trs = ''.join(f'<tr><th scope="row" dir="ltr">{e(r[0])}</th>' + (f'<td dir="ltr">{r[2]}–{r[3]}</td>' if rng else '')
                      + f'<td dir="ltr">{self.num(r[1])}</td>' + (f'<td>{e(r[4])}</td>' if ext else '') + '</tr>' for r in u['rows'])
        return ('<div class="tscroll"><table class="mtable"><thead><tr>' + ''.join(f'<th scope="col">{e(x)}</th>' for x in head)
                + f'</tr></thead><tbody>{trs}</tbody></table></div>')

    def example(self, u):
        L, p = self.L, {r[0]: r[1] for r in u['rows']}
        it = list(zip((4, 3, 3), u['demo']))      # app.js: demoRows ile aynı krediler
        tot = sum(c * p[g] for c, g in it)
        return L['ex'].format(list=', '.join(L['ex_i'].format(c=c, g=g, p=self.num(p[g])) for c, g in it), tot=self.num(tot), cr=10, gpa=self.num(tot / 10 + 1e-9))

    def shell(self, title, desc, url, name, crumb, h1, lead, body, faq, depth, graph_page, scale=None, custom=None):
        B, e, L, code = self.B, self.B.e, self.L, self.code
        t = self.X.T[code]
        c = B.Ctx(code, self.X.T, self.X.built, self.X.legal_built, depth)
        main = f'''<main id="main">
<section class="thero"><div class="wrap">
<p class="crumbs"><a href="{c.home}">{e(t["brand"])}</a> {ARR} {crumb}</p>
<h1>{html_ok(h1, "h1_html")}</h1>
<p class="lead">{e(lead)}</p>
</div></section>
{body}
<section class="sec"><div class="wrap"><div class="tcta reveal"><img src="{c.base}assets/img/logo.png" alt="" width="96" height="96">
<div><h2>{e(t["tool_cta_title"])}</h2><p>{e(t["tool_cta_text"])}</p>{B.stores(code, t, c.base, "unigpa")}</div></div></div></section>
{B.faq_html(t["faq_h2"], faq) if faq else ""}
</main>'''
        crumbs = [{'@type': 'ListItem', 'position': 1, 'name': t['brand'], 'item': B.home_url(code)},
                  {'@type': 'ListItem', 'position': 2, 'name': L['hub_name'], 'item': self.hub_url()}]
        if url != self.hub_url():
            crumbs.append({'@type': 'ListItem', 'position': 3, 'name': crumb.rsplit('> ', 1)[-1], 'item': url})
        graph = [B.org(), {'@id': url + '#page', 'url': url, 'name': title, 'description': desc, 'inLanguage': code, 'isPartOf': {'@id': B.SITE + '#website'},
                           'publisher': {'@id': B.ORG}, **graph_page}, {'@type': 'BreadcrumbList', 'itemListElement': crumbs}] + ([B.faq_ld(faq, url)] if faq else [])
        B.page(self.X.tpl, c, [code], title, desc, url, lambda x: url, main, graph, name, scale, custom)

    def build_uni(self, u):
        B, e, L = self.B, self.B.e, self.L
        t, f, n = self.X.T[self.code], self.fmt(u), len(u['rows'])
        # tek not sistemi: seçim kutusu gizli, hesap app.js'teki ortalama hesabı
        calc = re.sub(r'<div class="fields">.*?</div>', f'<select data-k="scale" hidden><option value="{UNI_KEY}">{e(u["short"])}</option></select>', B.calc_gpa(t), count=1, flags=re.S)
        custom = {'key': UNI_KEY, 'scale': [[r[0], n - 1 - i, r[1]] for i, r in enumerate(u['rows'])], 'round': 'none', 'pass': u['rows'][-2][0], 'demo': u['demo']}
        ex, (y, mo, d) = self.example(u), u['checked'].split('-')
        others = ''.join(f'<a href="../{self.dir(o)}/"{CUR if o is u else ""}>{e(o["short"])}</a>' for o in self.U)
        lst = ', '.join(f'{r[0]} = {self.num(r[1])}' + (f' ({r[2]}–{r[3]})' if len(r) > 2 and r[2] is not None else f' ({r[4]})' if len(r) > 4 else '') for r in u['rows'])
        body = f'''<section class="sec" style="padding-top:20px"><div class="wrap"><div class="head"><h2>{e(L["calc_h2"].format(**f))}</h2><p>{e(L["calc_p"])}</p></div>
<div class="demo calc">{calc}</div></div></section>
<section class="sec"><div class="wrap prose">
<h2>{e(L["scale_h2"].format(**f))}</h2>{self.table(u)}
<h2>{e(L["how_h2"].format(**f))}</h2><p>{e(L["how"])}</p><p>{e(ex)}</p>
<h2>{e(L["notes_h2"])}</h2><ul class="plain">{"".join(f"<li>{e(x)}</li>" for x in u["notes"])}</ul>
<h2>{e(L["sources_h2"])}</h2><ul class="plain src">{"".join(f'<li>{e(a)} <a href="{e(h)}" target="_blank" rel="noopener noreferrer">{e(host(h))}</a></li>' for a, h in u["sources"])}</ul>
<p class="tnote">{e(L["checked"].format(date=L["date"].format(y=y, m=L["month"], d=int(d))))}<br>{e(L["disclaimer"].format(**f))}</p>
<h2>{e(L["others_h2"])}</h2><div class="nums">{others}<a href="../">{e(L["all_link"])}</a></div>
</div></section>'''
        desc = u['lead'] if len(u['lead']) > 130 else u['lead'] + ' ' + L['desc_tail']
        if len(desc) > 155:   # arama sonucunda kesilmesin: 155 karaktere sığan cümleler
            own = ''
            for x in re.split(r'(?<=\.) (?=[A-Z])', u['lead']):
                if len(own) + len(x) + 1 > 155:
                    break
                own = (own + ' ' + x).strip()
            desc = own or u['lead'][:152].rsplit(' ', 1)[0] + ' …'
        title = L['title'].format(**f)
        if len(title) > 60:
            title = title.split(' – ')[0]
        self.shell(title, desc, self.url(u), f'{L["hub_path"]}/{self.dir(u)}/index.html', f'<a href="../">{e(L["hub_name"])}</a> {ARR} {e(u["short"])}',
                   L['h1_html'].format(**{k: e(v) for k, v in f.items()}), u['lead'], body,
                   [[L['q_scale'].format(**f), lst + '.'], [L['q_how'].format(**f), L['how'] + ' ' + ex]], 2,
                   {'@type': 'WebPage', 'about': {'@type': 'CollegeOrUniversity', 'name': u['name']}, 'citation': [x[1] for x in u['sources']]}, UNI_KEY, custom)

    def build(self):
        e, L, t = self.B.e, self.L, self.X.T[self.code]
        cards = ''.join(f'<a class="tool" href="{self.dir(u)}/"><b>{e(u["short"])}</b><span>{e(L["card"].format(**self.fmt(u)))}</span><i aria-hidden="true">→</i></a>' for u in self.U)
        body = f'''<section class="sec" style="padding-top:20px"><div class="wrap"><div class="head"><h2>{e(L["hub_list_h2"])}</h2></div><div class="tools">{cards}</div></div></section>
<section class="sec"><div class="wrap prose"><h2>{e(L["hub_missing_h2"])}</h2><p>{e(L["hub_missing"])} <a href="../{t["gpa_slug"]}/">{e(t["gpa_name"])}</a></p></div></section>'''
        self.shell(L['hub_title'], L['hub_desc'], self.hub_url(), f'{L["hub_path"]}/index.html', e(L['hub_name']), L['hub_h1_html'], L['hub_lead'], body, None, 1,
                   {'@type': 'CollectionPage', 'hasPart': [{'@type': 'WebPage', 'name': u['name'], 'url': self.url(u)} for u in self.U]})
        self.X.groups.append((lambda c: self.hub_url(), '0.8', [self.code]))
        for u in self.U:
            self.build_uni(u)
            self.X.groups.append((lambda c, u=u: self.url(u), '0.8', [self.code]))
        return len(self.U) + 1


# ---------------------------------------------------------------- hepsi

class Extra:
    def __init__(self, B, T, built, legal_built, tpl):
        self.B, self.T, self.built, self.legal_built, self.tpl = B, T, built, legal_built, tpl
        self.SCALES, self.ROUND, self.PASS = load_rules(B.ROOT)
        self.V = load_texts(B.SRC, 'vize', built, VIZE_REQ)
        self.vize = {c: Vize(self, c) for c in self.V}
        self.BUTL = load_texts(B.SRC, 'butunleme', built, BUT_REQ)
        self.but = {c: But(self, c) for c in self.BUTL}
        self.don = Donusum(self)
        self.uni = Uni(self)
        self.unigpa = {c: UniGpa(self, c) for c in built if os.path.exists(os.path.join(B.SRC, 'universities', f'gpa_{c}.json'))}
        self.groups = []       # sitemap: (url_of, öncelik, diller)
        self.count = {}

    def more(self, code, tool):
        """Mevcut hesaplayıcı sayfasına eklenecek iç bağlantı bölümü (yoksa boş)."""
        if tool == 'fin' and code in self.vize:
            out = self.vize[code].hub()
            if code in self.but:
                e = self.B.e
                out += (f'\n<section class="sec"><div class="wrap"><div class="tools">{self.but[code].card("../")}</div></div></section>')
            return out
        if tool == 'gpa' and code in self.don.L:
            cards = self.don.cards(code, '../') + self.uni_card(code, '../')
            if cards:
                e = self.B.e
                return (f'\n<section class="sec"><div class="wrap"><div class="head"><h2>{e(self.don.L[code]["more_h2"])}</h2></div>'
                        f'<div class="tools">{cards}</div></div></section>')
        return ''

    def uni_hub_rel(self, code, up):
        """Üniversite merkez sayfasının göreli adresi (o dilde yoksa None)."""
        U = self.uni
        return f'{up}{U.L["hub_path"]}/' if U.on and U.U and code == U.code else None

    def uni_card(self, code, rel):
        if code in self.unigpa:
            return self.unigpa[code].card(rel)
        U = self.uni
        if not (U.on and U.U and code == U.code):
            return ''
        e = self.B.e
        return (f'<a class="tool" href="{rel}{U.L["hub_path"]}/"><b>{e(U.L["hub_name"])}</b><span>{e(U.L["hub_card"])}</span>'
                f'<i aria-hidden="true">→</i></a>')

    def build(self):
        codes = [c for c in self.built if c in self.vize]
        for v in VS:
            for c in codes:
                self.vize[c].build(v, codes, self.tpl)
            if X_LISTED:
                self.groups.append((lambda c, v=v: self.vize[c].url(v), '0.7', self.B.listed(codes)))
        self.count['vize'] = len(VS) * len(codes)
        codes = [c for c in self.built if c in self.but]
        if codes:
            for c in codes:
                self.but[c].build_hub(codes, self.tpl)
            self.groups.append((lambda c: self.but[c].hub_url(), '0.8', self.B.listed(codes)))
            for v in VS:
                for c in codes:
                    self.but[c].build(v, codes, self.tpl)
                if X_LISTED:
                    self.groups.append((lambda c, v=v: self.but[c].url(v), '0.6', self.B.listed(codes)))
            self.count['bütünleme'] = (len(VS) + 1) * len(codes)
        self.count['dönüşüm'] = self.don.build(self.tpl)
        self.count['üniversite'] = self.uni.build(self.tpl) + sum(g.build() for g in self.unigpa.values())

    def llms(self):
        """llms.txt'ye eklenen bölümün satırları."""
        B, lines = self.B, []
        if self.vize:
            lines += ['## Ready-made tables: required final grade for a given midterm grade', '',
                      'Static pages, one per midterm grade (0, 5, 10 … 100). Each lists the final exam grade needed for midterm weights '
                      'of 30%, 40%, 50% and 60% and for every target grade, with and without a minimum final grade of 50. '
                      'Numbers are computed with the same rules as the calculator.', '']
            for c in self.vize:
                v = self.vize[c]
                lines.append(f'- {B.LANG[c][2]}: {B.tool_url(c, self.T, "fin")}{v.L["slug"]}/ (replace {{v}} with the midterm grade, e.g. {v.url(40)})')
            lines.append('')
        if self.but:
            lines += ['## Make-up exam (bütünleme) pages, in Turkish', '',
                      'In most Turkish universities the make-up exam grade replaces the final exam grade. Same tables as above, '
                      'for the make-up exam. The calculator page accepts the same URL parameters as the final grade calculator.', '']
            for c, b in self.but.items():
                lines.append(f'- {B.LANG[c][2]}: {b.hub_url()} and {b.hub_url()}{b.L["slug"]}/ (e.g. {b.url(40)})')
            lines.append('')
        D = self.don
        if D.L:
            lines += ['## Grade conversion references', '',
                      'Static reference pages with sources. The Turkish "4\'lük → 100\'lük" page (and its English counterpart) contains the complete '
                      'official table of the Council of Higher Education of Türkiye (YÖK) for converting a GPA on the 4.00 scale to the 100-point '
                      f'scale ({len(self.yok["values"])} values, 4.00 = 100 … 1.00 = 30). The letter-grade pages list percentage ranges and grade '
                      'points for the scales used by the calculators.', '']
            for key in D.keys:
                for c in D.codes(key):
                    lines.append(f'- {B.LANG[c][2]}: {D.L[c]["pages"][key]["name"]}: {D.url(c, key)}')
            lines.append('')
        U = self.uni
        if U.on and U.U:
            lines += ['## University-specific grading pages (Türkiye and Northern Cyprus, in Turkish)', '',
                      'One page per university: midterm/final weights, letter-grade ranges and grade points, passing grade, minimum final exam grade '
                      'and how the GPA is calculated. Every statement cites the article of the university\'s own regulation or senate directive, with '
                      'links to the source documents and the date they were last checked. Facts that could not be verified are left out.', '',
                      f'- Index: {U.hub_url()}']
            lines += [f'- {u["name"]} ({u["short"]}): {U.url(u)}' for u in U.U]
            lines.append('')
        if self.unigpa:
            lines += ['## University GPA calculators (United States, South Korea, Russia)', '',
                      'Each page uses the grade points published by the university itself and links to that source.', '']
            lines += [f'- {u["name"]}: {g.url(u)}' for g in self.unigpa.values() for u in g.U]
            lines.append('')
        return lines
