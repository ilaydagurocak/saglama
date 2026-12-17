# Ablation deneyleri

Writeup'ta "X'i ekledik, skor A'dan B'ye çıktı" türü kontrollü karşılaştırmalar en çok puan getiren kısım. Bu deneylerde aynı harness'ı farklı bayraklarla çalıştırırsın, böylece fark sadece o guard'dan gelir.

## Varyantlar (`scripts/ablate.py --variant ...`)

| Varyant | Açık olanlar | Soru |
|---|---|---|
| `baseline` | hiçbiri (PLE `minimal` döngüsü) | Kontrol grubu |
| `deliv` | teslim dosyası kontrolü | Eksik ya da bozuk dosya yüzünden kaybedilen puan ne kadar? |
| `draft` | yarı zamanda taslak hatırlatması | Ajanlar geç mi başlıyor? |
| `review` | kontrol listesi incelemesi | Unutulan gereksinimler skoru ne kadar düşürüyor? |
| `calc` | birim hesap makinesi | Birim hataları gerçekten ne kadar sık? |
| `mcp` | MCP araçları | MCP gerektiren 12 rubric görevinde fark ne? (alt kümeye bu görevlerden ekle) |
| `summary` | son mesaj özeti | Rubric hakemi dosya listesinden etkileniyor mu? |
| `full` | hepsi | Toplam etki |
| `full-no-review` | review hariç hepsi | Pahalı bir adım olan review'ün maliyete değer mi? |

## Çalıştırma

```bash
cd ~/ple-yarisma/saglama
ALT=lv-cable-sizing,wind-diaphragm-shear,roof-deck-design,heat-rejection-life-cycle-cost,mv-conveyance-study,foundation-strategy
for v in baseline deliv review calc full; do
  python scripts/ablate.py --ple ../ple --env-file ../ple/local.env --variant $v --tasks $ALT
done
# ikinci model:
python scripts/ablate.py --ple ../ple --env-file ../ple/local.env --variant full --model google-cloud/gemma-4-26b --tasks $ALT
```

Script `submission.yaml` dosyasının `env:` bölümünü geçici olarak değiştirir, `eval/run.py --no-export` çalıştırır ve dosyayı eski haline getirir. Senin `artifacts/` klasörüne dokunmaz. Sonuçlar `runs/<varyant>-<model>-<zaman>/` altına yazılır, git bu klasörü görmez.

## Analiz

```bash
cp analysis/prices.example.csv analysis/prices.csv   # fiyatları Vertex AI fiyat sayfasından doldur
python analysis/summarize.py runs/* --dev-set ../ple/eval/dev_set.yaml --prices analysis/prices.csv
python analysis/guard_events.py runs/full-*        # hangi guard nerede devreye girdi
uv run --with matplotlib python analysis/plots.py runs/* --prices analysis/prices.csv --failures notes/failures.csv
```

Çıktılar `analysis/out/` altında:

| Dosya | Ne |
|---|---|
| `summary.md`, `summary.csv` | Her koşu için skor, disiplin bazında skor, token ve tahmini maliyet |
| `per_task.csv` | Görev × varyant tablosu. "Bu değişiklik hangi görevde işe yaradı?" sorusu için |
| `guards-<koşu>.csv` | Görev başına guard olayları: kaç kez geri gönderdi, kalan sorunlar |
| `score_vs_cost.png` | Writeup'taki 2. zorunlu grafik |
| `failures.png` | Writeup'taki 3. zorunlu grafik (etiketli hata dağılımı) |

## Dikkat edilecekler

- **Gürültü:** LLM'ler ve hakem her koşuda biraz farklı sonuç verir. Küçük farkları (birkaç puan) tek koşuyla yorumlama. Mümkünse önemli varyantları iki kez çalıştır, ya da farkı "görev başına" incele.
- **Adil karşılaştırma:** Aynı alt küme, aynı model, aynı hakem.
- **Maliyet:** Review ve düzeltme turları ek model çağrısı demek. Skor–maliyet grafiği bunun karşılığını gösterir.
