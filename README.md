# Skye

Windows için masaüstü asistanı.

## Özellikler

- Sohbet penceresi (HTML/CSS, pywebview): Aero, Dark Aero, Glacier, XP, Vista, Chrome ve Gloss temaları, gündüz/gece modu, renk seçimi
- Türkçe ve İngilizce arayüz
- Ekranı görme ve anlama, uygulamalarda adım adım iş yapma (tıklama, yazma, kısayollar)
- Öğretilen cevaplar, komutlar ve takma adlar; kullanıcı hakkında bilgiler
- Hatırlatmalar, dosya okuma (yazı, Word, Excel, PDF, resim)

## Kurulum
- En başta indirdiğin ZIP dosyasının içindeki skye-main klasörünü masaüstü vb. bir yere çıkar sonra:
`Kurulum.bat` dosyasını çift tıkla. Kurulum yardımcısı neyin kurulu olduğuna bakar ve eksikleri sorarak kurar:

- Python 3.13
- Python paketleri (Pillow, pywebview, comtypes)
- Ollama (yerel yapay zekâ)
- Dil modeli: qwen3-vl:8b-instruct (önerilen, ~6 GB) ya da daha küçük gemma3:4b (~3 GB)

Hepsi senin Windows hesabına kurulur, yönetici şifresi gerekmez. Sonra Skye'ı `Start Skye.bat` (ya da masaüstündeki kısayol) ile başlat.

## Klasörler

Skye'ın bütün kodu ve dosyaları `app` klasöründe. Kökte sadece kurulum (`Kurulum.bat`) ve başlatma (`Start Skye.bat`) dosyaları var.

## Gizlilik

Ayarlar, hesaplar, sohbet geçmişi, öğrendikleri ve kişisel bilgiler yalnızca bu bilgisayarda tutulur ve
`.gitignore` ile depoya alınmaz. Hesap şifreleri Windows'un kendi şifrelemesiyle (DPAPI) saklanır.

## Arka plan resimleri

`app\textures` klasöründeki bazı resimler başkalarına aittir ve yalnızca kişisel kullanım içindir
(ayrıntı: `app/textures/SOURCE.txt`). Aurora ve Chrome/Gloss/Dark Aero/Glacier arka planlarını Skye kendisi üretir.
