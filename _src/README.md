# Site kaynağı

Bütün sayfalar (`index.html`, `<dil>/index.html`, hesaplayıcı sayfaları, `privacy.html`, `support.html`) bu klasördeki dosyalardan üretilir. **Üretilen HTML dosyalarını elle düzenleme**; değişikliği burada yap, sonra scripti çalıştır.

```
python3 _src/build.py
```

## Dosyalar

| Dosya | Ne işe yarar |
|---|---|
| `build.py` | Sayfaları, `sitemap.xml` ve `llms.txt` dosyasını üretir; dil dosyalarını denetler |
| `page.html` | Bütün sayfaların ortak iskeleti |
| `i18n/<dil>.json` | Sayfa metinleri. Hangi dilin dosyası varsa o dil üretilir. Kaynak `en.json`, ana dil `tr.json` |
| `legal/<dil>.json` | Gizlilik politikası ve destek sayfası metinleri. Dosyası olmayan dil İngilizce sayfalara bağlanır |
| `og.html` | Paylaşım görseli `assets/img/og.jpg` için kaynak |
| `../assets/app.js` | Tema, dil menüsü ve üç hesaplayıcı (gereken final, ortalama, GANO) |
| `extra_pages.py` | Ek sayfa grupları: "vize X, final kaç?" tabloları, not dönüşüm sayfaları, üniversite sayfaları. `build.py` çağırır |
| `universities/gpa_<dil>.json` | en, ko, ru üniversite not ortalaması sayfaları (`extra_pages.py` → `UniGpa`). Yalnız okulun kendi sayfasından doğrulanan puanlar; kaynak ve `checked` tarihi zorunlu |
| `vize/<dil>.json` | "Vize X, final kaç?" sayfalarının metinleri (X = 0, 5 … 100). Dosyası olan dilde 21 sayfa üretilir |
| `donusum/<dil>.json` | Not dönüşüm sayfalarının metinleri (YÖK 4'lük → 100'lük tablosu, harf notu karşılıkları) |
| `donusum/yok_4_100.json` | YÖK'ün resmî dönüşüm tablosu (301 değer), kaynak bağlantıları ve son kontrol tarihi |
| `universities/tr.json` | Üniversite sayfalarının metinleri ve verileri: her bilgi madde numarası, kaynak bağlantısı ve kontrol tarihiyle |
| `check_pages.mjs` | Sayfalara yazılan sayıları `assets/app.js`'teki gerçek hesap koduyla karşılaştırır: `node _src/check_pages.mjs` |
| `../assets/style.css` | Bütün sayfaların stili |

Ekran görüntüleri `assets/img/ss/<dil>_<ekran>.jpg` (560 px genişlik), uygulamanın 4.0 tasarımı. Kaynak: NotHesaplayici_Local `kopru/araclar/ekran_goruntusu.sh iphone <klasör>` ham çekimleri (1_home, 2_hedef, 4_derslerim, 5_gano, 6_notturu → home, calc, courses, gpa, settings).

## Hesap kuralları

Uygulamayla (iOS 4.0, Android 2.0) aynıdır: ortalama seçilen kurala göre yuvarlanır (Aşağı / En yakın / Yukarı / Yok; Türkiye skalalarında varsayılan en yakın, diğerlerinde yuvarlama yok) ve harf notu yuvarlanmış ortalamaya göre belirlenir. Gereken final notu yukarı yuvarlanır ve final barajından düşük olamaz. Not sistemleri (AA–FF, A1–F1, A–F, ABD A+/A−…F, 5…2) `assets/app.js` içindeki `SCALES`, varsayılan yuvarlamalar `ROUND` listesindedir.

Hesaplayıcılar adresle doldurulabilir: `?mid=55&midw=40&hw=&hww=&final=&minf=&target=CC&scale=aa&round=near`. Bu biçim `llms.txt` içinde yapay zekâ asistanlarına da anlatılıyor.

## Ek sayfa grupları

`extra_pages.py` üç grup üretir; hepsi `sitemap.xml` ve `llms.txt` içine kendiliğinden girer.

1. **Vize X, final kaç?** `/<fin_slug>/<slug>/` (TR: `final-notu-hesaplama/vize-40-final-kac/`). Tablolar o dilin varsayılan not sistemi ve yuvarlama kuralıyla hesaplanır (TR: AA–FF, en yakın; EN: A+/A−…F, yuvarlama yok); diğer kuralın sonucu hücrede küçük sayıyla gösterilir. Ana final hesaplayıcı sayfasına bu sayfaların listesi eklenir.
2. **Not dönüşümü.** Adresler `donusum/<dil>.json` içindeki `path` alanındadır. Sayfalar bloklardan oluşur; tablo değerleri metne elle yazılmaz, `[yok:3.00]`, `[range:aa:CC]` gibi yer tutucularla tablodan okunur. GANO hesaplayıcı sayfasına bağlantı kartları eklenir.
3. **Üniversiteler (yalnız TR).** `/universite/` ve `/universite/<slug>-not-ortalamasi-hesaplama/`. Yeni üniversite eklemek için `universities/tr.json` içindeki listeye kayıt eklemek yeterlidir. Kural: yönetmelikten doğrulanamayan bilgi yazılmaz (alan `null` bırakılır), her cümlenin sonunda madde numarası, `sources` içinde belgenin bağlantısı ve `checked` içinde son kontrol tarihi bulunur. Harf tablosu `app.js`'teki hazır ölçeklerden biriyle birebir aynıysa `builtin` yazılır; değilse tablo hesaplayıcıya sayfaya özel ölçek olarak verilir (`window.NH.custom`), hesap kuralları değişmez.

Yeni dil eklemek için ilgili klasöre `<dil>.json` koymak yeterlidir; anahtarlar `en.json` (üniversitelerde `tr.json`) ile aynı olmalıdır. Sayfanın hreflang ve dil menüsü yalnız o sayfanın karşılığı olan dillerle kurulur; dosyası olmayan dilde sayfa üretilmez ve o dilin mevcut sayfaları değişmez.

Sayfalardaki sayılar Python'da `app.js` ile aynı kuralla hesaplanıp HTML'e statik yazılır. `app.js`'teki `RND`, `need`, `letter` ya da ortalama satırı değişirse build durur ve `extra_pages.py`'deki karşılığının güncellenmesini ister. Build'den sonra `node _src/check_pages.mjs` bütün tablo hücrelerini `app.js`'in kendi koduyla yeniden hesaplayıp karşılaştırır.

## Çeviri kuralları

- Dil dosyası `en.json` ile aynı anahtarlara ve liste uzunluklarına sahip olmalı; script farklıysa durur.
- `_html` ile biten anahtarlarda ve `fin_body`, `avg_body`, `gpa_body` metinlerinde yalnızca `<b>`, `<em>`, `<br>` kullanılır.
- `fin_slug`, `avg_slug`, `gpa_slug`: sayfa adresleri; küçük harf, rakam ve tire (ASCII). Yayındaki bir adresi değiştirme, arama motorları eski adresi kaybeder.
- `brand`: uygulamanın o dildeki adı (iOS projesindeki `CFBundleDisplayName`).
- Gizlilik metninde her bölüm kaynaktakiyle aynı HTML etiketlerini taşımalı.

## Paylaşım görseli

```
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --hide-scrollbars \
  --window-size=1200,630 --virtual-time-budget=3000 --screenshot=/tmp/og.png "file://$PWD/_src/og.html"
sips -s format jpeg -s formatOptions 86 /tmp/og.png --out assets/img/og.jpg
```

**2026-12-16:** Paylaşım görselleri artık her dilde ayrı: `assets/img/og-<dil>.jpg`. Üretim ve metinler `~/Encephala/anbertech.app_Local/kartlar/uret_diller.py`; kart başlığı ve açıklaması `_src/kart.json` (Google başlığından ayrı). `og.html` eski karttır.

## Aramaya açık diller (LISTED)

`build.py` içindeki `LISTED`, sayı sayfalarının (vize X / takım sayısı) hangi dillerde aramaya açık olduğunu söyler; şimdi `tr`, `en`, `ru`, `ko`. Diğer diller yayında kalır ama `noindex` alır, site haritasına ve hreflang'a girmez (17.12.2026). Hepsini geri açmak için `LISTED = None`.

## Ağırlıklı ortalama (satır eklenen)

Metinleri `wavg.json` içinde olan dillerin ortalama sayfasında (şimdi yalnız `en`) satır eklenen hesaplayıcı görünür; vize/final sürümü altında kalır. Yeni dil için `wavg.json`'a o dilin metnini eklemek yeterlidir.
