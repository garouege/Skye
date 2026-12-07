# Skye

Windows iÃ§in masaÃ¼stÃ¼ asistanÄ±. Ekranda imlecin yanÄ±nda duran kÃ¼Ã§Ã¼k bir karakter; sohbet eder, uygulama aÃ§ar,
ekrana bakÄ±p anlatÄ±r, fareyi ve klavyeyi kullanarak uygulamalarda iÅŸ yapar, hatÄ±rlatma kurar ve Ã¶ÄŸretileni Ã¶ÄŸrenir.
Dil modeli bilgisayarÄ±n kendisinde Ã§alÄ±ÅŸÄ±r (Ollama), sohbetler ve ekran gÃ¶rÃ¼ntÃ¼leri dÄ±ÅŸarÄ± gÃ¶nderilmez.

## Ã–zellikler

- Sohbet penceresi (HTML/CSS, pywebview): Aero, Dark Aero, Glacier, XP, Vista, Chrome ve Gloss temalarÄ±, gÃ¼ndÃ¼z/gece modu, renk seÃ§imi
- TÃ¼rkÃ§e ve Ä°ngilizce arayÃ¼z
- EkranÄ± gÃ¶rme ve anlama, uygulamalarda adÄ±m adÄ±m iÅŸ yapma (tÄ±klama, yazma, kÄ±sayollar)
- Ã–ÄŸretilen cevaplar, komutlar ve takma adlar; kullanÄ±cÄ± hakkÄ±nda bilgiler
- HatÄ±rlatmalar, dosya okuma (yazÄ±, Word, Excel, PDF, resim), gÃ¼ncel sorular iÃ§in Vikipedi / hava / dÃ¶viz

## Kurulum

`Kurulum.bat` dosyasÄ±nÄ± Ã§ift tÄ±kla. Kurulum yardÄ±mcÄ±sÄ± neyin kurulu olduÄŸuna bakar ve eksikleri sorarak kurar:

- Python 3.13
- Python paketleri (Pillow, pywebview, comtypes)
- Ollama (yerel yapay zekÃ¢)
- Dil modeli: qwen3-vl:8b-instruct (Ã¶nerilen, ~6 GB) ya da daha kÃ¼Ã§Ã¼k gemma3:4b (~3 GB)
- Ä°stersen masaÃ¼stÃ¼ne kÄ±sayol

Hepsi senin Windows hesabÄ±na kurulur, yÃ¶netici ÅŸifresi gerekmez. Sonra Skye'Ä± `Start Skye.bat` (ya da masaÃ¼stÃ¼ndeki kÄ±sayol) ile baÅŸlat.

## KlasÃ¶rler

Skye'Ä±n bÃ¼tÃ¼n kodu ve dosyalarÄ± `app` klasÃ¶rÃ¼nde. KÃ¶kte sadece kurulum (`Install Skye AI.bat`) ve baÅŸlatma (`Start Skye.bat`) dosyalarÄ± var.

## Gizlilik

Ayarlar, hesaplar, sohbet geÃ§miÅŸi, Ã¶ÄŸrendikleri ve kiÅŸisel bilgiler yalnÄ±zca bu bilgisayarda tutulur ve
`.gitignore` ile depoya alÄ±nmaz. Hesap ÅŸifreleri Windows'un kendi ÅŸifrelemesiyle (DPAPI) saklanÄ±r.

## Arka plan resimleri

`app\textures` klasÃ¶rÃ¼ndeki bazÄ± resimler baÅŸkalarÄ±na aittir ve yalnÄ±zca kiÅŸisel kullanÄ±m iÃ§indir
(ayrÄ±ntÄ±: `app/textures/SOURCE.txt`). Aurora ve Chrome/Gloss/Dark Aero/Glacier arka planlarÄ±nÄ± Skye kendisi Ã¼retir.
