# İlan Radarı

Ankara'daki savunma, elektrik ve elektronik firmalarının **staj, aday mühendis, yarı zamanlı ve yeni mezun** ilanlarını tek panoda toplar. Yeni bir ilan çıktığında ya da sezonluk bir programın başvurusu açıldığında telefonuna bildirim gönderir.

**Nereye bakar:**
- **Savunma Kariyer:** Savunma sanayisi firmalarının (ASELSAN, TUSAŞ, ROKETSAN, HAVELSAN, STM…) ilan sayfası. En son güncellenen ilanlar en üstte durur, her taramada yenileri yakalanır.
- **Youthall:** ASELSAN, TUSAŞ, FNSS, TEI ve Enerjisa'nın ilanları ve yetenek programları. Bu sayfalarda görünen her program sayfası **otomatik olarak izlenir**: başvurusu "henüz başlamadı" durumundan açığa geçtiğinde ya da yeni bir son başvuru tarihi göründüğünde bildirim gelir.
- **Kampüsüm:** Yalnızca takip edilen firmaların ilanları.
- **Google Haberler:** "X aday mühendislik programı başvuruları başladı" türünden duyurular.

Firmaların kendi kariyer portalları taranmıyor. ASELSAN, FNSS ve TUSAŞ'ın portalları giriş istiyor; ROKETSAN ve HAVELSAN'ınkiler ise GitHub sunucularından açılmıyor. Bu firmaların ilanları yukarıdaki sitelerde yayınlandığı için oradan yakalanıyor.

## Kurulum (GitHub, yaklaşık 10 dakika, ücretsiz)

Bilgisayarın kapalıyken de 3 saatte bir çalışır.

1. **Repo oluştur.** GitHub'da yeni bir repo aç (ör. `ilan-radar`) ve bu klasördeki her şeyi yükle (`.github` klasörü dahil).
   - Pano için GitHub Pages gerekir. Ücretsiz hesapta Pages yalnızca **public** repoda çalışır. GitHub Student Pack'in varsa repo private da olabilir.
2. **Pages'i aç.** Settings → Pages → *Deploy from a branch* → `main` dalı, `/docs` klasörü.
3. **Bildirimi kur.** İkisinden birini seçmen yeterli:
   - **ntfy (en kolay, üyelik gerektirmez):** Telefona *ntfy* uygulamasını kur. Uygulamada tahmin edilmesi zor bir konuya abone ol (ör. `ilan-radar-k3x9q7`). Repoda Settings → Secrets and variables → Actions → *New repository secret* yolunu izle ve `NTFY_TOPIC` = `ilan-radar-k3x9q7` ekle.
   - **Telegram:** @BotFather'a `/newbot` yaz ve token'ı al. Botuna bir mesaj at, sonra `https://api.telegram.org/bot<TOKEN>/getUpdates` adresini açıp `chat.id` değerini bul. Bunları `TELEGRAM_BOT_TOKEN` ve `TELEGRAM_CHAT_ID` adıyla secret olarak ekle.
4. **İlk taramayı başlat.** Actions → *ilan-radar* → **Run workflow**.
   - İlk tarama mevcut ilanları kaydeder ama **bildirim göndermez**. Sonraki taramalarda yalnızca gerçekten yeni olanlar bildirilir.
   - Pano adresi: `https://KULLANICI_ADIN.github.io/ilan-otomasyon/`. Telefonda ana ekrana eklersen uygulama gibi açılır.

> Push hatası alırsan Settings → Actions → General → *Workflow permissions* altında **Read and write** seçeneğini işaretle.

## Bilgisayarda kullanım (isteğe bağlı)

```bash
pip install -r requirements.txt
python -m playwright install chromium
python -m radar --open          # tarar ve panoyu açar (Windows'ta calistir.bat'a çift tıkla)
```

Bildirimleri bilgisayardan da almak istersen, çalıştırmadan önce `NTFY_TOPIC` ortam değişkenini ayarla.

## Pano

- **Filtreler:** Staj, Aday Müh./Program, Yarı zamanlı, Yeni mezun ve Haberler.
- **Yeni rozeti:** Son ziyaretinden beri eklenen ilanlar **YENİ** olarak işaretlenir.
- **★ işareti:** İlan EEE, RF, anten, gömülü, FPGA, haberleşme gibi alanlarla ilgili demektir. Bu liste `config.yaml` → `keywords.field` altından değiştirilebilir.
- **Son başvuru:** Tarihi yaklaşan ilanlar kırmızı görünür. Süresi geçenler otomatik gizlenir.
- **Gizleme:** İlgilenmediğin ilanı × ile gizleyebilirsin. Bu ayar yalnızca o tarayıcıda saklanır.
- **Kaynak durumu (en altta):** Okunamayan ya da birden boş gelmeye başlayan siteleri kırmızıyla gösterir. Bir kaynak 3 kez üst üste okunamazsa bildirim de gelir.

## Kaynak ekleme ve ayar

Tüm ayarlar `config.yaml` dosyasında, kod değiştirmen gerekmez:

```yaml
- {name: Yeni Firma – Kariyer, company: YeniFirma, url: "https://..."}
```

Yeni bir kaynağı denemek için şunu çalıştır:

```bash
python -m radar --debug "Yeni Firma"
```

Bu komut kaynaktan ne bulduğunu listeler ama hiçbir şeyi kaydetmez. Aynı denemeyi GitHub sunucusundan yapmak için: Actions → **radar-debug** → Run workflow.

Sistem siteye özel ayrıştırıcı kullanmaz. Sayfadaki bağlantıları ve kartları genel kurallarla toplar, sonra anahtar kelimelerle süzer. Bu yüzden siteler tasarım değiştirdiğinde genellikle bozulmaz. Bir site JavaScript ile yükleniyorsa sistem bunu fark edip otomatik olarak gerçek bir tarayıcıya (Chromium) geçer.

## Bilinen sınırlar

- **LinkedIn kazınmaz.** LinkedIn otomatik taramayı yasaklıyor ve engelliyor. Bunun yerine LinkedIn'de "stajyer" / "aday mühendis" + Ankara için iş alarmı kur ve firma sayfalarını takip et. Oradaki duyuruların çoğu zaten haber akışına düşer.
- **Bazı siteler yurt dışı IP'lerini engelleyebilir.** GitHub sunucuları ABD'de. Panoda bir firma sürekli kırmızı görünüyorsa iki seçeneğin var: o kaynağı bilgisayarından `calistir.bat` ile tara ya da `config.yaml`'da `mode: browser` dene.
- **kariyer.net varsayılan olarak kapalı.** Bot koruması kullanıyor. Denemek istersen ilgili satırda `enabled: true` yap.
