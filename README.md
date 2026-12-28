# Futbol Merkezi V2 — Çift model · GitHub Pages

**Kurulum paketi, 29 Aralık 2026.** Önce siteyi kuruyoruz; geçmişe dönük test laboratuvarını daha sonra ele alacağız. Eski özel Analiz projesine dokunulmaz. Kodlar GitHub'a kullanıcı tarafından yüklenecektir. Bu paket henüz yayımlanmamıştır ve gerçek API tokenıyla sınanmamıştır.

## 1. Değişen ana mantık (V2)

**Birinci ve asıl seçim:** Bzzoiro'nun [halka açık yüksek güvenli tahmin listesinde](https://sports.bzzoiro.com/predictions/) gerçekten gösterdiği birinci seçim. REST V2 API yalnızca olasılıkları verir; resmi açıklamasına göre `recommendations` boolean alanları false'tur. Bu yüzden ana seçim API olasılığından tahmin edilmez.

- `official_calls.py` resmi kamuya açık listeyi (haftalık sayfalar, en fazla 5 sayfa/saat) okur; maç kimliğini BSD API'den gelen kesin ID ile eşleştirir, listede görünen market ve güven yüzdesini alır. Site biçimi değişirse, robot kuralları/erişim engel olursa veya kayıt tanınmazsa asıl seçim **doğrulanamadı** görünür. Ücretli/giriş gerektiren endpoint veya erişim atlatma yoktur.
- Bzzoiro listesi maç başına **en güçlü bir seçimi** ve varsa "+N more" sayısını gösterir. Diğer seçimlerin ismi orada görünmüyorsa uydurulmaz. Ana seçim performansı bu tek güçlü seçim üzerinden ölçülür; sağlayıcının bütün seçimleri kapsayan %87,6 raporuyla birebir aynı örneklem değildir.
- API'deki normal maç sonucu, beklenen goller, alt/üst, KG, korner ve skor olasılıkları bunlardan ayrı olarak detayda görünür.
- Sitenin HTML yapısı canlı token/iş akışı çalıştırmasında henüz doğrulanmamıştır. Parser halka açık sayfanın belgelenmiş satır biçimine göre uygulanmış ve sentetik satırlarda sınanmıştır. Kurulum denetimi gerçek sayfaya erişim ve ID eşleşme sayısını ayrıca yazacaktır.

**İkinci seçim:** Futbol Merkezi (FM) modelinin kendi olasılık dağılımının temel grubundaki tepe noktası.
- Zaman ağırlıklı maç sonuçları, lig ortalaması, ev/deplasman gücü, son beş formu, ölçülmüş xG (mevcutsa) kullanılıyor.
- Güç tahminleri küçük örneklerde lig ortalamasına yaklaştırılıyor. Prototipte 180 gün yarılanma süresi, 5 ağırlıklı maçlık başlangıç önseli, 25% ölçülmüş xG karışımı ve sabit düşük skor Dixon-Coles rho=-0.07 kullanılıyor. Bu ayarlar **henüz backtest ile optimize veya kalibre edilmemiştir**; doğruluk/kazanç garantisi değildir.
- Poisson + Dixon-Coles skor matrisiyle MS 1X2, 2.5 Alt/Üst, KG Var/Yok hesaplanır. En yüksek olasılık bu temel gruptan seçilir.
- Ek gol kategorisi: 0.5/1.5/3.5 Alt/Üst. Yarı/takım kategorisi: ilk/ikinci yarı 1X2, 0.5/1.5 Alt/Üst, KG ve takım golü 0.5/1.5. Birleşik kategori: MS ve KG, MS ve 1.5/2.5/3.5 Alt/Üst, İY/MS. Doğru skor ayrı. İlk/ikinci yarı için yeterli yarı skorları yoksa yarı tahmini üretilmez. Ortak skor matrisi üzerinden koşullu olasılık kullanıldığından "1 ve Var" hesabında bağımsız iki sonucu basitçe çarpmaz.
- Her kategori kendi tepe noktasını gösterir. Böylece çok yüksek olasılıklı 0.5 üst gibi seçenekler temel marketteki FM seçimini boğmaz.
- Piyasa oranı **bağımsız model olasılığının girdisi değildir**; sadece karşılaştırma amacıyla kaydedilir. 1X2, alt/üst ve KG için tamamı fiyatlanmış ayrık marketlerden marjı arındırılmış piyasa olasılığı hesaplanır. Piyasa DC olasılığı 1X2'den türetilir. Birleşik marketin oranı mevcut ücretsiz feed'de yoksa boş bırakılır.
- Lig içinde en az 20 önceki bitmiş maç ve her takım için en az 3 maç şartı var. Kapsam eksikliğinde tahmin uydurulmaz. Önümüzdeki 14 günden uzaktaki maçlarda henüz FM tahmini üretilmez. 2026/27 önce, isteğe bağlı eski sezonlar sonra.

## 2. İlk kurulum

1. ZIP dosyasını bilgisayarında aç. GitHub'da **yeni ayrı** bir repository kullan (örneğin `futbol-merkezi`; mevcut Analiz reposu değil). GitHub Free'de Pages için public repository kullanılabilir.
2. ZIP'ten çıkan dosyaları repo **köküne** yükle. Özellikle gizli `.github/workflows/` klasörü dahil olmalı. Repo kökünde `sync.py`, `model.py`, `official_calls.py`, `markets.py`, `assets/`, `tests/` ve `.github/workflows/update.yml` görünmeli.
3. **Settings → Secrets and variables → Actions → New repository secret**:
   - Name: `BZZOIRO_TOKEN`
   - Secret: kendi BSD API tokenın.
   - Önerilen ikinci secret: `STATE_KEY` (güçlü rastgele parola, ayrı sakla). Durum arşivi şifrelenir. Bu anahtarı sonradan değiştirmemelisin; arşiv açılmaz. Token değişikliği için STATE_KEY bağımsız olmalı.
4. **Settings → Pages → Build and deployment → Source = GitHub Actions**.
5. **Actions → BSD API · ilk doğrulama → Run workflow**. Loglar 24 lig eşleşmesi, sezon/maç sayısı, BSD açık listeye erişim ve eşleşen ana seçim sayısını gösterir. Herhangi bir gerçek seçim eşleşmezse bugün gerçekten seçim olup olmadığını BSD sayfasından kontrol et. HTTP 403/429 veya robots kısıtı durumunda zorlanmaz.
6. **Actions → Futbol Merkezi V2 · veri ve yayın → Run workflow**. İlk seferde bootstrap=true, history=false. Güncel sezonla başla. İlk çalışmada bazı ayrıntılar ve oranlar henüz gelmemiş olabilir.
7. Deploy yeşil olunca **Settings → Pages** bölümünde GitHub tarafından belirlenen bağlantıyı aç.
8. İş akışı UTC her saatin 7. ve 37. dakikası planlıdır. Ücretsiz GitHub Pages statik olduğundan canlı skor, gerçek zamanlı WebSocket değil, son yayımlanan güncellemedir. BSD açık liste en fazla saatlik okunur; kaynak sayfanın gecikmesi veya GitHub Actions yoğunluğu halinde daha geç yansıyabilir.

### Git ile yükleme

ZIP'i açtığın dizinde, yeni ve boş repo oluşturduktan sonra:

```bash
git init
git add .
git commit -m "Futbol Merkezi V2"
git branch -M main
git remote add origin https://github.com/KULLANICI_ADI/futbol-merkezi.git
git push -u origin main
```

Var olan depoya yükleyeceksen eski dosyaları doğrula. Tokenı HTML/JS/README veya public repoya koyma.

## 3. Maç ekranı ve sonuç takibi

- Günlük bülten: 24 lig, tarih, lig filtresi, takım arama, canlı / başlamadı / biten filtreleri; skor ve 1-X-2 konsensüs oranları.
- Her maç satırında üstte **BSD · Ana**, hemen altta **FM · İkinci**. Ana seçim bulunamazsa gri; FM yeterli veri bulduysa ikinci seçimi gösterir. Oran ve olasılık her iki satırda bulunur.
- Maça tıklanınca: aynı sezon ve organizasyonda maç öncesindeki gol atma/yeme ortalaması, G/B/M form renkleri, genel son 5, ev sahibi evinde son 5, deplasman deplasmanda son 5, son 10, mevcut bütün H2H, kadro, eksikler, hakem, xG, şut, korner, kart, gol dakikaları, puan tablosu ve fikstür yoğunluğu.
- Oranlar sekmesi: ücretsiz API'nin döndürdüğü tüm marketler, açılış/önceki/son/kapanış fiyatı, son fark, gözlenen değişim serisi. Ana seçim ilgili markette yeşil çerçeve, FM mavi çerçeve. Bulunmayan oran boş.
- Maç detayının sonunda önce gerçek BSD asıl seçim, sonra FM bağımsız model, sonra BSD API'nin tamamlayıcı olasılıkları; her modelin kaynağı ve yöntemi açık.
- Maç öncesinde son gözlenen seçim, olasılık, maç öncesi oran ve zaman damgası saklanır. Başlama anından sonra kayıt değiştirilmez; skor ve istatistik ayrı güncellenir.
- Maç sırasında kesinleşmemiş durum bekliyor; örneğin FT 1.5 üst için iki gol olunca geçici gerçekleşti yazabilir. Maç tamamlanınca 90 dakikaya göre doğru yeşil, yanlış kırmızı. İptal, ertelenmiş, belirsiz veya eksik HT skoru gri.
- Sonradan görülen BSD arşiv seçimleri "arşiv" olarak işaretlenir ve bağımsız maç öncesi başarıyla karıştırılmaz. FM geçmişte oynanmış maç için sonradan tahmin oluşturmaz.
- Performans sayfası: iki model ayrı ayrı, günlük/haftalık/aylık, lig/sezon, market bazında; FM kategorileri ve iki modelin aynı/farklı seçtiği maçlar. Henüz test laboratuvarı veya geçmişe dönük başarı testi yok.

## 4. 24 organizasyon

A1, B1, D1, D2, E0, E1, E2, F1, F2, G1, I1, I2, N1, P1, SC0, SC1, SP1, SP2, SW1, T1, T2, UCL, UEL, UECL. `config.json` ülke ve lig adlarını içerir. Resmi numeric ID'ler API'den eşleştirilir. Eşleşme eksikse gerçek ID doğrulandıktan sonra `league_ids` bölümüne yazılır. 2026/27 güncel sezon, 2025/26 ve 2024/25 isteğe bağlıdır. İlk etapta history=false; sonra history=true ile fikstür ve sonuç arşivi kademeli alınabilir. 10 bin maçın eksiksiz erişildiği varsayılmamıştır; veri kapsamı ekranı gerçek alınan adetleri gösterir. Mevcut özel Analiz reposunun dosyaları buraya aktarılmamıştır.

## 5. Ücretsiz veri sınırları, lisans ve arşiv

- BSD REST V2 ücretsiz anahtar: dokümandaki 7.500 istek/gün. Yerel sınır 6.000/gün, olağan çalışma 110 istek, ilk/manual çalışma 1.300. Başka proje aynı tokenı kullanıyorsa gerçek toplam kota daha erken bitebilir. API 429 dönünce durur.
- Halka açık tahmin sayfası ile REST API birbirinden ayrı kaynaklardır. Public sayfa en çok 5 liste sayfası/saat + robots kontrolü; ücretli/gizli çağrıya geçiş, engel atlatma, sayfalararası aşırı sorgu yok. 403/429 ya da robot kuralı engeli varsa veri üretilmez.
- Ücretsiz API yalnızca konsensüs oranı verir. Şirket bazlı karşılaştırma, tam tarihsel tick, WebSocket ek ücret gerektirebilir. Geçmiş seri sistemin gördüğü son 30 farklı fiyat kaydıyla sınırlı; bütün tarihsel fiyat hareketleri değildir.
- Ham API JSON, token ve durum dosyası public repoya/yayınlanan siteye gönderilmez. HTML arayüzü kullanıcıya veri gösterir; ham veri indirme feed'i değildir. BSD lisansı: https://sports.bzzoiro.com/docs/api-license/ ve şartlar https://sports.bzzoiro.com/docs/terms/ .
- Şifreli durum kaydı Actions cache'te tutulur. Cache kalıcı veritabanı değildir; silinirse veya süresi dolarsa yerel maç öncesi tahmin kayıtları kaybolabilir. Manuel workflow şifreli yedek artifact üretir, 30 gün tutulur. Güvenilir uzun vadeli saklama için ileride özel veri depolaması gerekecektir. Şifreleme anahtarını kaybetme.
- V2 ayrı cache anahtarı kullanır. V1 kuruluysa V2 eski V1 tahminlerini yeni bağımsız tahminlermiş gibi saymaz.
- İlk yayında veri açıklığı kademeli artacaktır. GitHub Pages planlı çalışma, API, eşleştirme ve kamuya açık HTML okuma henüz gerçek kullanıcı tokenıyla test edilmemiştir.

## 6. Yerelde yalnızca örnek görünüm

Python 3.12 yeterlidir, dış Python paketi gerekmez.

```bash
python -m unittest discover -s tests -v
python demo.py
python -m http.server 8000 -d demo_site
```

http://localhost:8000 açıldığında tamamen hayalî maçlar ve model seçimleri gösterilir. Demo verisi açıkça işaretlenir, gerçek workflow demo dosyasını kullanmaz.

Gerçek token ile yerelde çalıştırmak istersen (Linux/macOS):
```bash
read -s BZZOIRO_TOKEN
export BZZOIRO_TOKEN
python check_api.py
python sync.py --bootstrap
python -m http.server 8000 -d site
```
`.state/` dizinini gizli tut; Git'e gönderme.

## 7. Dosyalar

- config.json: 24 lig, sezon, kota
- api.py / core.py: API, normalizasyon, kronoloji ve veri
- official_calls.py: BSD kamuya açık gerçek **birinci** seçim ve kimlik eşleme
- model.py: futbol istatistiklerinden bağımsız FM prototipi
- markets.py: marketler, doğru/yanlış hesap, fiyat ve marjı arındırılmış piyasa olasılığı
- sync.py: verileri toplama, iki modeli ayırma ve maç öncesi kayıt
- render.py / assets/: maç listesi ve detayları, iki seçim, renk, oran ve model performansı
- check_api.py: gerçek token/lig/sezon/ana kaynak denetimi
- demo.py: sadece hayalî yerel örnek
- tests/: çekirdek ve V2 yazılım testleri
- .github/workflows/: denetim ve güncelleme/yayın

Dokümanlar:
https://sports.bzzoiro.com/docs/football/odds-predictions/
https://sports.bzzoiro.com/predictions/
https://sports.bzzoiro.com/docs/football/events/
https://sports.bzzoiro.com/docs/football/leagues/
https://sports.bzzoiro.com/docs/football/teams-players/
https://sports.bzzoiro.com/docs/conventions/
