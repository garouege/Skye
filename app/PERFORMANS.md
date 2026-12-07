# Skye – performans ve yapay zekâ raporu (07.12.2026)

Donanım: AMD RX 580 8 GB (Vulkan), Intel i7-7700, 64 GB RAM.
Model: `qwen3-vl:8b-instruct` (sohbet, araç kullanma ve görüntü için tek model), Ollama 0.40.21.

## 1. İnceleme: mevcut mimari ve darboğazlar

- **Çıkarım zaten verimli kurulu.** Ollama Vulkan arka ucunu kullanıyor (`OLLAMA_VULKAN=true`). Modelin 37 katmanının 37'si ekran kartında çalışıyor, bağlam 4096 (model + bağlam 8 GB'a sığsın diye). CUDA ya da ROCm bağımlılığı yok. Bu kısım değiştirilmedi.
- **Tek model, tek kilit.** Sohbet, ajan ve görüntü aynı modelle çalışıyor ve `_model_kilit` iki ağır işin aynı anda yapılmasını engelliyor. Aynı anda iki model yüklenmiyor.
- **Darboğaz 1, talimat önbelleğinin bozulması:** Sistem talimatında dakikada bir değişen saat ve ekran izleyicinin güncellediği ekran durumu vardı. Talimat değişince Ollama talimatı, araç listesini ve bütün geçmişi baştan işliyor. RX 580 önbelleksiz istemi ~175 parça/sn hızla işliyor, yani 3.700 parçalık bir konuşmada ~21 sn bekleme oluyordu. Bir dakikadan uzun aradan sonra gelen her mesaj bu bedeli ödüyordu.
- **Darboğaz 2, görüntü maliyeti:** Ollama her ekran görüntüsünü boyutundan bağımsız olarak ~1050 parçaya çeviriyor ve RX 580 bunları ~65 parça/sn hızla işliyor. Her yeni ekran görüntüsü ekran kartını ~17 sn tam yükte tutuyor. Görüntüyü küçültmek bir şey değiştirmiyor (ölçüldü). Ekran izleyici bunu en çok 2 dakikada bir yapıyordu.
- **Darboğaz 3, VRAM:** Model son kullanımdan sonra 2 saat bellekte tutuluyordu (`keep_alive 2h`). Bu süre boyunca ~5,5 GB VRAM doluydu ve oyunlara ~600 MB kalıyordu.
- **Boştaki işlemci ve RAM kullanımı zaten düşük:** Skye'ın 9 süreci (Python + sohbet penceresi) boşta %0,2–0,3 işlemci ve ~630 MB RAM kullanıyor. Ana döngü 30 Hz mantık ve ~60 FPS çizimle çalışıyor; ölçümde bir sorun görünmedi, dokunulmadı.
- **Mikrofon ya da ses tanıma kodu projede yok.** Optimize edilecek bir mikrofon sistemi bulunmadı.

## 2. Uygulanan mimari

| Parça | Ne yapıldı | Dosya |
|---|---|---|
| Önbellek dostu talimat | Saat, ekran durumu ve soruyla ilgili eski konuşma, sistem talimatından çıkarıldı ve kullanıcı mesajının başına `[Skye notu: …]` olarak eklendi. Talimat sabit kalıyor, geçmiş önbellekten okunuyor. | `skye_llm.py` (`_soru_notu`, `_sistem_aracli`) |
| Görüntü yalnızca gerektiğinde | Arka plan ekran izleyici artık pencere başlığından anlıyor (~1–2 sn, ekran görüntüsü yok). Görüntülü izleme Ayarlar'dan açılabilir: "İzlerken ekran görüntüsüne de baksın" (varsayılan kapalı). Kullanıcı "ekranıma bak" deyince görüntü modeli eskisi gibi çalışıyor. | `skye.py` (`watch_screen`), `skye_llm.py` (`ekrani_anla_hafif`) |
| Model yükleme ve boşaltma | `keep_alive` 2 sa → 30 dk. Önde 60 sn'den uzun tam ekran bir uygulama (oyun, tam ekran video) olursa model hemen ekran kartından boşaltılıyor; sonraki soruda kendiliğinden yükleniyor (~17–20 sn). | `skye_llm.py` (`bosalt`, `TUT`), `skye.py` (`_free_gpu_if_fullscreen`) |
| Araç seçimi ve çok adımlı istekler | Araç açıklamaları netleştirildi ("sadece aç" ile "içinde iş yap" ayrımı, dosya açma). "aç ve yaz", "sonra", "bir de" gibi isteklerde model ilk işten sonra kalan işleri çağırması için bir tur daha alıyor. | `skye_llm.py` (`ARACLAR`, `sor_aracli`) |
| Arayüz ajanı | Mevcut döngü korundu: oku → tek adım seç → yap → kontrol et → doğrula (`_verified`) → hata olursa geri bildirimle yeniden dene. Eklenenler: (1) Mesaj ve arama metni görevdeki gibi aynen yazılır. (2) Riskli öğeler (sil, satın al, öde, çıkış yap, şifre, sıfırla, hesap…) görevde istenmemişse tıklanmaz ve ajan kullanıcıya sorar. | `skye_agent.py` (`RISKY`, `_check`), `skye_llm.py` (`AJAN_ISTEMI`) |
| Hafıza | Yeni `skye_memory.py`. Kısa süreli hafıza eskisi gibi son 30 mesaj. Uzun süreli hafıza üç parça: (1) **Tercihler:** `hafizaya_kaydet` aracı ve "bundan sonra/unutma" gibi cümleler için yedek kural. (2) **Özet:** geçmişten düşen mesajlar model boştayken birkaç cümlelik bir özete katılıyor. (3) **İlgili eski konuşma:** kayıtlı sohbetlerde ortak kelimeye göre arama; yalnızca gerçekten ilgiliyse o soruya ekleniyor. Bütün konuşmalar modele yığılmıyor. | `skye_memory.py` (`skye_memory.json`, depoya girmez) |

Değerlendirilip uygulanmayanlar:

- **Ayrı kod ya da görüntü modeli:** 8 GB'a iki 7–8B model birlikte sığmıyor. Model değiştirmek her seferinde ~17–20 sn yükleme demek. Tek görüntü+araç modeli bu kartta en verimli seçenek. Model yönlendirmesi yalnızca kurulu modele göre yapılıyor (`model_bul`, `KONUM_MODELLERI`).
- **`OLLAMA_FLASH_ATTENTION` / `OLLAMA_KV_CACHE_TYPE=q8_0`:** Bağlamı 8192'ye çıkarabilir. Ancak bunlar sistem genelinde Ollama ayarı ve RX 580'de (GCN4, Vulkan) hızı doğrulanmadı. Kullanıcı onayı olmadan değiştirilmedi.
- **API tabanlı hibrit model:** Eklenmedi. Yeni bağımlılık, hesap ve anahtar ister, ayrıca konuşmalar bilgisayardan çıkar. İstenirse `skye_llm._istek` tek bir giriş noktası olduğu için oraya eklenebilir.

## 3. Ölçümler (önce → sonra)

Betikler: `bench/bench_idle.ps1` (60 sn boşta) ve `bench/bench_llm.py` (Skye'ın gerçek araç döngüsüyle). Araçlar ölçümde **çalıştırılmadı**: iş araçları yalnızca kaydedildi, internet araçları sahte cevap döndü.

| Ölçüm | Önce | Sonra |
|---|---|---|
| Skye boşta işlemci (9 süreç) | %0,21 | %0,34 (ölçüm gürültüsü sınırında) |
| Skye RAM | 638 MB | 631 MB |
| Boştayken VRAM (model yüklü) | 7.580 MB | 7.584 MB (30 dk içinde aynı) |
| Model boşaltılınca VRAM | – (2 saat dolu kalıyordu) | 886 MB (**6,9 GB** boşaldı; 30 dk boşta kalınca ya da tam ekranda 60 sn sonra) |
| Model yükleme (soğuk) | 20,3 sn | 17,3–19,0 sn (değişiklik yok, ölçüm farkı) |
| İlk token, soğuk | 30,6 sn | 27,5–29,1 sn |
| İlk token, sıcak | 0,3–1,6 sn | 0,3–0,6 sn |
| Üretim hızı | 17,3–18,3 parça/sn | 17,1–18,3 parça/sn (aynı) |
| **1 dk aradan sonra gelen mesajın hazırlığı** (16 mesajlık geçmiş) | **21,5 sn** | **0,3 sn** |
| **Ekran izleyici güncelledikten sonraki mesajın hazırlığı** | **21,4 sn** | **0,8 sn** |
| Bir ekran izleme bakışı | ~17–20 sn ekran kartı tam yükte (görüntü) | ~1–2 sn (başlıktan) |
| Araç seçimi (16 istek) | 12/16 | 16/16 (iki ayrı çalıştırmada) |
| Arayüz ajanı adım seçimi (6 durum) | 4/6 | 6/6 (iki ayrı çalıştırmada) |

Ek doğrulamalar:

- Saat ve ekran notu cevaba sızmıyor (3/3 denemede).
- "bundan sonra bana hep kısa cevap ver" tercihlere kaydedildi.
- Riskli tıklama koruması "Satın al" düğmesini engelledi; görevde satın alma istendiğinde engellemedi.

## 4. Sınırlar ve doğrulanmayanlar

- **Ajan başarı oranı gerçek ekranda ölçülmedi.** Ajan kullanıcının gerçek faresini ve klavyesini kullanıyor; test sırasında buna izin yoktu. Ölçülen, modelin doğru aracı ya da adımı seçip seçmediği. Her durum bir kez denendi ve sıcaklık 0,6; örnek küçük.
- **Tam ekran tespiti gerçek bir oyunla denenmedi.** Pencere ekranı tamamen kaplıyorsa ve başlık çubuğu yoksa tam ekran sayılıyor. Boşaltma fonksiyonunun kendisi doğrulandı.
- **Riskli tıklama koruması** ad ile tıklanan öğeler için geçerli. Ekran görüntüsünden konumla tıklama yolunda (`_vision_loop`) öğe adı olmadığı için uygulanmıyor.
- Tercihler ya da özet değiştiğinde sistem talimatı bir kez değişir ve o sonraki mesaj ~15 sn hazırlık ister (seyrek).
- Model, kullanıcının adını ve memleketini istenmeden kullanabiliyor. Bu önceden de vardı; bu çalışmada düzeltilmedi.
