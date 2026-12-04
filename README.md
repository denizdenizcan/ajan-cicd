# Yapay Zekâ Ajanları için CI/CD — İlk Prototip

E-ticaret müşteri destek ajanı. Yerelde Ollama ile çalışan bir dil modeli kullanır.
Model, prompt ve ajan sürümleri `versions.yaml` içinde birlikte tutulur.

## Kurulum

1. Ollama'yı kur: https://ollama.com/download
2. İki küçük model indir:
   ```
   ollama pull qwen2.5:0.5b
   ollama pull llama3.2:1b
   ```
3. Python bağımlılıkları:
   ```
   python -m venv .venv
   .venv\Scripts\activate        # Windows
   source .venv/bin/activate     # Mac/Linux
   pip install -r requirements.txt
   ```

## Çalıştırma

```
uvicorn app.main:app --reload
```

Tarayıcıda http://localhost:8000/docs adresini aç, `/chat` ile dene:
`{"message": "1001 numaralı siparişim nerede?"}`

## Model değiştirme ve geri alma

`versions.yaml` içinde `active: r1` ↔ `active: r2` yaparak release değiştir,
uygulamayı yeniden başlat, `/version` ile hangi sürümün çalıştığını kontrol et.

## Testler

```
pytest -v
```
GitHub'a push edildiğinde aynı testler GitHub Actions'ta otomatik çalışır.
