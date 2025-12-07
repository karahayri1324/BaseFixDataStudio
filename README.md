# Qwen3-VL + FixDataStudio - RunPod Deployment

Dataset `<region>` etiketlerini Qwen3-VL 235B modeli ile otomatik düzeltme aracı.

## Gereksinimler

- **GPU:** NVIDIA A100 80GB, H100 80GB veya B200 (önerilir)
- **VRAM:** ~60-70GB (IQ4_XS quantization)
- **Disk:** ~100GB boş alan (model + llama.cpp)
- **RAM:** 32GB+ önerilir

## Hızlı Başlangıç (Tek Komut)

### 1. Repo'yu Klonla
```bash
git clone https://github.com/KULLANICI/runpod-qwen3vl-fixdata
cd runpod-qwen3vl-fixdata
```

### 2. Kurulumu Başlat (TEK KOMUT - HER ŞEYİ YAPAR)
```bash
chmod +x *.sh && ./setup.sh
```

Bu komut **otomatik olarak**:
- ✅ Sistem paketlerini kurar (cmake, build-essential, curl, ninja-build)
- ✅ llama.cpp'yi derler (CUDA destekli, Ninja ile hızlı derleme)
- ✅ Python ortamını hazırlar (venv + gerekli paketler)
- ✅ Qwen3-VL 235B IQ4_XS modelini indirir (~60GB) + vision projector

**⏱️ Tahmini Süreler:**
- Paket kurulumu: 2-3 dakika
- llama.cpp derleme: 5-10 dakika
- Model indirme: 30-60 dakika (bağlantı hızına göre)

### 3. Dataset'i Yükle
```bash
# Dataset.json ve images/ klasörünü data/ içine kopyala
cp /path/to/dataset.json ./data/
cp -r /path/to/images/ ./data/
```

### 4. Uygulamayı Başlat
```bash
./start.sh
```

### 5. Tarayıcıda Aç
```
http://localhost:8501
```

RunPod'da IP adresini kullanın:
```
http://POD_IP:8501
```

## Klasör Yapısı

```
runpod-qwen3vl-fixdata/
├── setup.sh              # Ana kurulum scripti
├── start.sh              # Uygulama başlatma
├── stop.sh               # Servisleri durdurma
├── download_model.sh     # Model indirme
├── requirements.txt      # Python bağımlılıkları
├── README.md             # Bu dosya
│
├── app/                  # Streamlit uygulaması
│   ├── app.py
│   ├── dataset_handler.py
│   ├── local_batch_processor.py
│   ├── prompt_builder.py
│   ├── progress_tracker.py
│   └── batch_processor.py
│
├── data/                 # Dataset klasörü
│   ├── dataset.json      # (kullanıcı yükler)
│   └── images/           # (kullanıcı yükler)
│
├── models/               # Model dosyaları (otomatik indirilir)
│   ├── Qwen3-VL-235B-A22B-Instruct-IQ4_XS.gguf
│   └── mmproj-Qwen3-VL-235B-A22B-Instruct-Q8_0.gguf
│
├── state/                # İlerleme durumu (otomatik)
│   └── outputs/          # Ara sonuçlar
│
└── llama.cpp/            # llama.cpp kaynak kodu (otomatik)
```

## Kullanım

1. **Streamlit UI'ı açın:** `http://localhost:8501`

2. **"Yerel Model (Qwen3-VL)" sekmesine gidin**

3. **Server bağlantısını kontrol edin**

4. **Dataset yolunu girin:**
   ```
   /workspace/runpod-qwen3vl-fixdata/data/dataset.json
   ```

5. **"Başlat" butonuna tıklayın**

6. **İşlem tamamlandığında JSON indirin**

## Ayarlar

Sidebar'dan ayarlayabilirsiniz:

| Ayar | Varsayılan | Açıklama |
|------|------------|----------|
| Server URL | http://localhost:8080 | llama.cpp API adresi |
| Max Tokens | 8000 | Maksimum çıktı token sayısı |
| Temperature | 0.7 | Model yaratıcılık seviyesi |
| Timeout | 300s | İstek zaman aşımı |
| Auto-save | 10 | Her N item'da otomatik kayıt |

## Komutlar

```bash
# Kurulum
./setup.sh

# Başlat
./start.sh

# Durdur
./stop.sh

# Sadece model indir
./download_model.sh
```

## Log Dosyaları

```bash
# llama.cpp server logları
tail -f llama_server.log

# Streamlit logları
tail -f streamlit.log
```

## Sorun Giderme

### Model yüklenmiyor
```bash
# Log kontrol
tail -100 llama_server.log

# GPU bellek kontrol
nvidia-smi
```

### Streamlit açılmıyor
```bash
# Port kontrol
netstat -tlnp | grep 8501

# Manuel başlat
source venv/bin/activate
cd app && streamlit run app.py
```

### CUDA hatası
```bash
# CUDA version kontrol
nvidia-smi

# llama.cpp yeniden derle
cd llama.cpp/build
cmake .. -DGGML_CUDA=ON
cmake --build . --config Release -j
```

## Tahmini Süreler

- **Model indirme:** 30-60 dakika
- **llama.cpp derleme:** 5-10 dakika
- **Model yükleme:** 2-3 dakika
- **Her item işleme:** 15-30 saniye
- **469 item toplam:** 4-6 saat

## RunPod Önerileri

### Önerilen Pod Türü
- **GPU:** A100 80GB PCIe veya H100 80GB
- **vCPU:** 8+
- **RAM:** 32GB+
- **Disk:** 100GB+ (Network Volume önerilir)

### Network Volume Kullanımı
Model dosyalarını Network Volume'a kaydetmek, yeniden indirme süresini ortadan kaldırır:

```bash
# Network volume'a model taşı
mv models/* /workspace/network_volume/models/

# Symlink oluştur
ln -s /workspace/network_volume/models ./models
```

## Lisans

MIT License

## Katkıda Bulunma

Pull request'ler kabul edilir!
