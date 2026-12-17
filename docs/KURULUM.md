# Kurulum ve ilk çalıştırma

Bu rehber Sağlama'yı kendi bilgisayarında (ya da bir bulut makinesinde) PLE geliştirme görevlerinde çalıştırmak için gereken her adımı sırayla anlatır. Komutlar macOS/Linux terminali içindir.

## 0. Önce şunu bil: donanım

PLE görevleri Docker içinde çalışır ve ağırdır:

- Her görev konteyneri **2–4 CPU ve 4–12 GB bellek** kullanıyor. Yanında harness ve proxy için **2 CPU ve 4,25 GB** daha gerekiyor.
- Bütün geliştirme seti için Docker Desktop'a (Settings → Resources) en az **6 CPU ve 16,25 GB bellek** vermen gerekiyor.
- 29 görevin 12'si (MCP ile belge, e-posta ve tablo uygulaması sunan "rubric" görevleri) yaklaşık **17 GB'lık** imajlar kullanıyor. Bunların ilk derlenmesi uzun sürüyor.
- Apple Silicon (M1/M2/M3) Mac'lerde konteynerler `linux/amd64` emülasyonuyla çalışır. Bu yavaştır ve süre ölçülen değerlendirmelerde puanı düşürebilir.

Pratik öneri:
1. İlk denemeleri kendi Mac'inde, **küçük bir görev alt kümesiyle** yap (aşağıdaki 7. bölüm).
2. Bütün 29 görevi çalıştıracağın zaman bir **x86 Linux bulut makinesi** (örneğin 8 vCPU / 32 GB) kiralamak daha sağlıklı olur. Bu ücretlidir, kapatmayı unutma.

## 1. Araçları kur

```bash
# Docker Desktop: https://docs.docker.com/desktop/ (kurduktan sonra çalıştır)
# uv (Python paket yöneticisi)
curl -LsSf https://astral.sh/uv/install.sh | sh
# Harbor: geliştirme görevlerini çalıştıran araç (sürümü sabit olmalı)
uv tool install harbor==0.20.0 --with websockets
```

## 2. Depoları yan yana klonla

Yarışma kiti, senin girdinin **ayrı bir git deposunda** ve PLE deposunun **yanında** durmasını istiyor:

```bash
mkdir -p ~/ple-yarisma && cd ~/ple-yarisma
git clone https://github.com/google-research/ple.git
git clone https://github.com/ilaydagurocak/saglama.git
```

## 3. Geliştirme görevlerine erişim (Hugging Face)

Görevler erişime kapalı (gated) bir Hugging Face veri setinde duruyor:

1. https://huggingface.co/datasets/google/physical-engineerings-last-exam sayfasında giriş yap ve koşulları kabul et.
2. https://huggingface.co/settings/tokens adresinden bir **read** token oluştur.
3. Token'ı birazdan oluşturacağın `local.env` dosyasına yazacaksın. **Hiçbir zaman** sohbete, koda ya da git'e koyma.

## 4. Model ve hakem (judge) seçimi

Harness bir modelle çalışır. Rubric ile puanlanan görevler için bir de **hakem modeli** gerekir. İki yol var:

**A) Google Cloud modelleri (yarışmanın kendi modelleri).** Kendi Google Cloud projen ve Vertex AI faturalandırması gerekir. Çağrılar senin projene faturalanır.

```bash
gcloud auth application-default login
export VERTEXAI_PROJECT=<gcp-proje-id>
export MODEL_PROXY_KEY=$(openssl rand -hex 24)
cd ~/ple-yarisma/ple && kit/model_proxy/start.sh &
```

**B) Kendi Gemini API anahtarınla, sadece yerel denemeler için.** `submission.yaml` içinde `model_api: gemini/gemini-3.8-flash` yaz ve anahtarı `local.env`'e koy. Kaggle sayfası, artifacts'ı yerelde kişisel bir modelle üretip commit etmeden önce `model_api`'yi bir `google-cloud/<id>` modeline çevirmenin diskalifiye sebebi olmadığını söylüyor. Bunu yaparsan Writeup'ta hangi modeli ve hakemi kullandığını açıkça yaz. Ödülü hedeflemediğin için B yolu en ucuz başlangıçtır.

## 5. `local.env` dosyası

`~/ple-yarisma/ple/local.env` dosyasını oluştur. PLE deposunun `.gitignore`'u `*.env` dosyalarını zaten dışarıda tutuyor.

```bash
# A yolu:
MODEL_PROXY_URL=http://localhost:4000
MODEL_PROXY_KEY=<start.sh'e verdiğin anahtar>
# B yolu:
# GEMINI_API_KEY=<anahtarın>
# Her iki yolda:
HF_TOKEN=<Hugging Face read token>
# İstersen ayrı bir hakem (OpenAI uyumlu herhangi bir uç nokta):
# JUDGE_BASE_URL=https://.../v1
# JUDGE_API_KEY=...
# JUDGE_MODEL=...
```

Hakem önceliği şu sırayla: `JUDGE_BASE_URL`+`JUDGE_API_KEY`, sonra `MODEL_PROXY_URL`, sonra girdinin kendi modeli. Liderlik tablosu hakem olarak Claude Opus 5.5 kullanıyor, başka hakemler onu ancak yaklaşık olarak taklit eder. Writeup'ta hangi hakemi kullandığını belirt.

## 6. Önce çevrimdışı testler (Docker gerektirmez)

```bash
cd ~/ple-yarisma/saglama
uv venv && source .venv/bin/activate
uv pip install -r requirements.txt pytest
python -m pytest -q tests/
```

17 testin hepsi birkaç saniyede geçmeli. Bu testler sahte bir modelle ve sahte bir değerlendiriciyle harness'ın protokolü doğru konuştuğunu ve guard'ların çalıştığını gösterir.

## 7. Kit kontrolü ve ilk görev

```bash
cd ~/ple-yarisma/ple
uv run python -m kit check ../saglama --env-file local.env
```

Bu komut şunları sırayla dener: `submission.yaml`, dosyalar, derleme, model bağlantısı, dinleme, smoke görevi ve MCP. Hepsi yeşil olmalı. MCP aşaması da geçmeli, çünkü Sağlama MCP araçlarını destekliyor. Loglar `~/.cache/pele/saglama/` altına yazılır.

İlk gerçek görev için MCP dünyası gerektirmeyen, ölçülebilir küçük görevlerle başla:

```bash
uv run python eval/run.py ../saglama --env-file local.env --no-export \
  --tasks lv-cable-sizing,wind-diaphragm-shear
```

Hızlı yineleme için önerdiğim alt küme (MCP dünyası yok, her disiplinden biri var):
`lv-cable-sizing, wind-diaphragm-shear, roof-deck-design, heat-rejection-life-cycle-cost, mv-conveyance-study, foundation-strategy`

İlerlemeyi takip etmek için:

```bash
tail -f runs/<koşu>/attempt1/harbor.log
```

## 8. Sonuçları okumak

Her koşu `runs/<ad>-<zaman>/results.json` dosyasına görev bazında skor, durum ve token sayılarını yazar. Ablation ve analiz adımları [ABLATIONS.md](ABLATIONS.md) dosyasında.

## 9. Teslim (yapacaksan)

1. Kodu **ve dokümanları** son haline getir ve commit et. `artifacts/manifest.json` takip edilen bütün dosyaların özetini tutar. Sonradan README, LICENSE ve CHANGELOG dışında bir dosya değişirse kit "harness değişti" uyarısı verir.
2. `bash scripts/final_run.sh ../ple ../ple/local.env` komutunu çalıştır. Bu kit check, 29 görevlik koşu ve artifact doğrulamasını sırayla yapar.
3. `git add -A && git commit -m "Dev-set artifacts" && git push`
4. `git rev-parse HEAD` ile 40 karakterlik SHA'yı al ve Kaggle Writeup'ın en üstüne yaz. Repo adresini "Project Links" altına ekle.
5. Repo private ise **ple-submission GitHub App**'i kur (https://github.com/apps/ple-submission/installations/new) ve yarışma kapanınca repoyu public yap.
6. Son teslim: **5 Ocak 2027, 23:59 UTC**. Türkiye saatiyle bu **6 Ocak 02:59** demek.
