# Skye

Windows için masaüstü asistanı. Ekranda imlecin yanında duran küçük bir karakter; sohbet eder, uygulama açar,
ekrana bakıp anlatır, fareyi ve klavyeyi kullanarak uygulamalarda iş yapar, hatırlatma kurar ve öğretileni öğrenir.
Dil modeli bilgisayarın kendisinde çalışır (Ollama), sohbetler ve ekran görüntüleri dışarı gönderilmez.

## Özellikler

- Sohbet penceresi (HTML/CSS, pywebview): Aero, Dark Aero, Glacier, XP, Vista, Chrome ve Gloss temaları, gündüz/gece modu, renk seçimi
- Türkçe ve İngilizce arayüz
- Ekranı görme ve anlama, uygulamalarda adım adım iş yapma (tıklama, yazma, kısayollar)
- Öğretilen cevaplar, komutlar ve takma adlar; kullanıcı hakkında bilgiler
- Hatırlatmalar, dosya okuma (yazı, Word, Excel, PDF, resim), güncel sorular için Vikipedi / hava / döviz

## Kurulum

1. Python 3 kur, sonra gerekli paketleri yükle:
   ```
   pip install -r requirements.txt
   ```
2. `Install Skye AI.bat` dosyasını çalıştır: Ollama'yı ve yerel dil modelini (qwen3-vl:8b-instruct, ~6 GB) kurar.
3. `Start Skye.bat` ile başlat.

## Klasörler

Skye'ın bütün kodu ve dosyaları `app` klasöründe. Kökte sadece kurulum (`Install Skye AI.bat`) ve başlatma (`Start Skye.bat`) dosyaları var.

## Gizlilik

Ayarlar, hesaplar, sohbet geçmişi, öğrendikleri ve kişisel bilgiler yalnızca bu bilgisayarda tutulur ve
`.gitignore` ile depoya alınmaz. Hesap şifreleri Windows'un kendi şifrelemesiyle (DPAPI) saklanır.

## Arka plan resimleri

`app\textures` klasöründeki bazı resimler başkalarına aittir ve yalnızca kişisel kullanım içindir
(ayrıntı: `app/textures/SOURCE.txt`). Aurora ve Chrome/Gloss/Dark Aero/Glacier arka planlarını Skye kendisi üretir.
