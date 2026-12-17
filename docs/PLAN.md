# 19 günlük plan (17 Aralık 2026 – 5 Ocak 2027)

Amaç ödül değil, **ölçülmüş, açık kaynak bir ajan projesi**. Bu projenin değeri her guard'ın etkisini sayıyla gösterebilmekte, ve neden işe yaradığını ya da yaramadığını açıklayabilmekte.

Son teslim **5 Ocak 2027, 23:59 UTC**. Türkiye saatiyle bu 6 Ocak 02:59 demek. Teslime yetişmesen bile repo, grafikler ve analiz portfolyoda kalır.

## 1. hafta: altyapı ve baseline

- [ ] **17–18 Ara:** Docker, uv ve Harbor'ı kur. Hugging Face erişimini al, model yolunu seç (A ya da B), `local.env`'i hazırla ([KURULUM.md](KURULUM.md)).
- [ ] **18 Ara:** `pytest` testlerini çalıştır, sonra `kit check ../saglama`. Hepsi yeşil olmalı.
- [ ] **19 Ara:** Tek bir görevde `baseline` ve `full` koşusu yap. Token ve süreyi not et ve buna göre bir bütçe planı çıkar.
- [ ] **20–21 Ara:** 6 görevlik alt kümede `baseline` koşusu. Logları oku ve ilk hata örneklerini `notes/failures.csv` dosyasına yaz ([FAILURE_TAXONOMY.md](FAILURE_TAXONOMY.md)).
- [ ] **22–23 Ara:** Kaynak yetiyorsa 29 görevin hepsinde `baseline`. Yetmiyorsa alt kümeyle devam et ve Writeup'ta bunu açıkça belirt.

## 2. hafta: ablation

- [ ] **24–26 Ara:** Aynı alt kümede `deliv`, `review`, `calc`, `mcp` (MCP görevleri için alt kümeye bir rubric görevi ekle) ve `full` koşuları ([ABLATIONS.md](ABLATIONS.md)).
- [ ] **27 Ara:** `guard_events.py` ile hangi guard'ın hangi görevde devreye girdiğine ve skoru değiştirip değiştirmediğine bak.
- [ ] **28–29 Ara:** **İkinci model** (çapraz model kriteri 15 puan). `full` ve `baseline` koşularını farklı ailelerden bir modelle tekrarla. Örneğin `google-cloud/gemma-4-26b` ya da `gpt-oss-120b`, ya da B yolundaysan başka bir kişisel model.
- [ ] **30 Ara:** Sonuçlara göre en fazla bir ya da iki küçük iyileştirme yap. Örneğin işe yaramayan bir guard'ı kapat ya da eşikleri ayarla. Her değişikliği ölç.

## 3. hafta: final koşu ve yazı

- [ ] **31 Ara:** Kodu ve dokümanları dondur, commit et. `scripts/final_run.sh` ile 29 görevlik final koşuyu yap, artifacts'ı commit et ve push et.
- [ ] **1–2 Oca:** Grafikleri üret (`plots.py`): mimari, skor–maliyet ve hata dağılımı. Hata kategorilerini elle etiketle.
- [ ] **2–4 Oca:** Writeup'ı yaz ([WRITEUP_TEMPLATE.md](WRITEUP_TEMPLATE.md), en fazla 2.000 kelime). Bir geliştirme görevini adım adım anlat: ajan ne yaptı, bir mühendis ne yapardı.
- [ ] **5 Oca:** Kaggle'da gönder: SHA en üstte, repo linki Project Links'te. Sonra portfolyo sitesine kart ekle.

## Bütçe disiplini

- Her yeni fikri önce 1–2 görevde dene, sonra alt kümeye taşı.
- API sağlayıcında bir harcama limiti ayarla.
- Her koşudan sonra `analysis/summarize.py` çalıştır. Token sayıları Writeup'ın "verimlilik" bölümü için ham veri.
