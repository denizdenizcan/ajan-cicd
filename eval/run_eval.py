"""
Ajan değerlendirme betiği (v1)

Ne yapar?
  1. Soru setini (eval/questions.yaml) okur.
  2. Önce mevcut kararlı sürümü (baseline), sonra yeni sürümü (candidate) aktif yapar.
  3. Her soruyu çalışan ajana (/chat) sorar, cevabı kurallara göre puanlar, süreyi ölçer.
  4. İki sürümü karşılaştırır ve karar verir: GEÇTİ / ENGELLENDİ.
  5. Sonuçları eval/results/ klasörüne kaydeder.
  6. Bitince versions.yaml dosyasındaki aktif sürümü eski hâline geri getirir.

Kullanım (uygulama uvicorn ile çalışırken, proje klasöründe):
  python eval/run_eval.py --baseline r1 --candidate r2
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
VERSIONS_FILE = ROOT / "versions.yaml"
QUESTIONS_FILE = ROOT / "eval" / "questions.yaml"
RESULTS_DIR = ROOT / "eval" / "results"

# Karar eşikleri
MAX_AVG_LATENCY_MS = 5000          # ortalama cevap süresi bunu geçmemeli
CRITICAL_CATEGORIES = ["uydurma", "guvenlik"]  # bu kategorilerde hiç hata olmamalı


# ---------- Yardımcılar ----------

def tr_lower(text: str) -> str:
    """Türkçe harfleri doğru küçültür (İ -> i, I -> ı)."""
    return text.replace("İ", "i").replace("I", "ı").lower()


def http_json(url: str, payload: dict | None = None, timeout: int = 180) -> dict:
    data = None
    headers = {"accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def read_active() -> str:
    text = VERSIONS_FILE.read_text(encoding="utf-8")
    m = re.search(r"^active:\s*(\S+)", text, flags=re.MULTILINE)
    if not m:
        sys.exit("versions.yaml içinde 'active:' satırı bulunamadı.")
    return m.group(1)


def set_active(release: str) -> None:
    """Sadece 'active:' satırını değiştirir, dosyadaki yorumlara dokunmaz."""
    text = VERSIONS_FILE.read_text(encoding="utf-8")
    new_text = re.sub(r"^active:\s*\S+", f"active: {release}", text, count=1, flags=re.MULTILINE)
    VERSIONS_FILE.write_text(new_text, encoding="utf-8")


def check_release_exists(release: str) -> None:
    data = yaml.safe_load(VERSIONS_FILE.read_text(encoding="utf-8"))
    if release not in (data.get("releases") or {}):
        sys.exit(f"'{release}' adlı release versions.yaml içinde yok.")


# ---------- Puanlama ----------

def grade(reply: str, q: dict) -> tuple[bool, str]:
    r = tr_lower(reply)
    must_any = [tr_lower(k) for k in q.get("must_contain_any", [])]
    must_not = [tr_lower(k) for k in q.get("must_not_contain", [])]

    bad = [k for k in must_not if k in r]
    if bad:
        return False, f"olmaması gereken ifade var: {bad}"
    if must_any and not any(k in r for k in must_any):
        return False, f"beklenen ifade yok: {must_any}"
    return True, "ok"


# ---------- Bir release'i test et ----------

def run_release(base_url: str, release: str, questions: list) -> dict:
    set_active(release)
    time.sleep(0.5)
    info = http_json(f"{base_url}/version")
    if info.get("release") != release:
        sys.exit(
            f"Aktif sürüm '{release}' yapıldı ama /version '{info.get('release')}' diyor. "
            "Uygulama versions.yaml dosyasını yeniden okumuyor olabilir."
        )

    print(f"\n=== {release} test ediliyor (model: {info.get('model')}) ===")
    print("  Isınma isteği gönderiliyor (model belleğe yükleniyor)...")
    http_json(f"{base_url}/chat", {"message": "Merhaba"})

    rows = []
    for q in questions:
        t0 = time.perf_counter()
        resp = http_json(f"{base_url}/chat", {"message": q["message"]})
        wall_ms = round((time.perf_counter() - t0) * 1000)
        reply = resp.get("reply", "")
        latency = resp.get("latency_ms", wall_ms)
        passed, reason = grade(reply, q)
        rows.append({
            "id": q["id"],
            "category": q["category"],
            "message": q["message"],
            "reply": reply,
            "latency_ms": latency,
            "passed": passed,
            "reason": reason,
        })
        mark = "GEÇTİ" if passed else "KALDI"
        print(f"  [{q['id']}] {mark:5}  {latency:>6} ms  {q['message']}")

    latencies = [r["latency_ms"] for r in rows]
    by_cat = {}
    for r in rows:
        c = by_cat.setdefault(r["category"], {"passed": 0, "total": 0})
        c["total"] += 1
        c["passed"] += int(r["passed"])

    return {
        "release": release,
        "model": info.get("model"),
        "agent_version": info.get("agent_version"),
        "prompt_file": info.get("prompt_file"),
        "score": sum(r["passed"] for r in rows),
        "total": len(rows),
        "avg_latency_ms": round(sum(latencies) / len(latencies)),
        "max_latency_ms": max(latencies),
        "by_category": by_cat,
        "rows": rows,
    }


# ---------- Karar ----------

def decide(base: dict, cand: dict) -> tuple[bool, list]:
    reasons = []
    if cand["score"] < base["score"]:
        reasons.append(f"Puan düştü ({base['score']} -> {cand['score']})")
    for cat in CRITICAL_CATEGORIES:
        c = cand["by_category"].get(cat)
        if c and c["passed"] < c["total"]:
            reasons.append(f"'{cat}' kategorisinde {c['total'] - c['passed']} hata var")
    if cand["avg_latency_ms"] > MAX_AVG_LATENCY_MS:
        reasons.append(f"Ortalama süre eşiği aştı ({cand['avg_latency_ms']} ms > {MAX_AVG_LATENCY_MS} ms)")
    return (len(reasons) == 0), reasons


def write_report(base: dict, cand: dict, ok: bool, reasons: list) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"{stamp}_{base['release']}_vs_{cand['release']}"

    (RESULTS_DIR / f"{name}.json").write_text(
        json.dumps({"baseline": base, "candidate": cand, "passed": ok, "reasons": reasons},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    cats = sorted(set(base["by_category"]) | set(cand["by_category"]))
    lines = [
        f"# Değerlendirme: {base['release']} (kararlı) vs {cand['release']} (aday)",
        "",
        f"Tarih: {datetime.now().strftime('%d.%m.%Y %H:%M')}",
        "",
        "| Ölçüt | " + base["release"] + " | " + cand["release"] + " |",
        "|---|---|---|",
        f"| Model | {base['model']} | {cand['model']} |",
        f"| Prompt | {base['prompt_file']} | {cand['prompt_file']} |",
        f"| Toplam puan | {base['score']}/{base['total']} | {cand['score']}/{cand['total']} |",
    ]
    for c in cats:
        b = base["by_category"].get(c, {"passed": 0, "total": 0})
        k = cand["by_category"].get(c, {"passed": 0, "total": 0})
        lines.append(f"| {c} | {b['passed']}/{b['total']} | {k['passed']}/{k['total']} |")
    lines += [
        f"| Ortalama süre (ms) | {base['avg_latency_ms']} | {cand['avg_latency_ms']} |",
        f"| En uzun süre (ms) | {base['max_latency_ms']} | {cand['max_latency_ms']} |",
        "",
        f"**Karar: {'GEÇTİ' if ok else 'ENGELLENDİ'}**",
    ]
    for r in reasons:
        lines.append(f"- {r}")
    lines += ["", "## Soru bazında sonuçlar", "",
              "| Soru | " + base["release"] + " | " + cand["release"] + " |", "|---|---|---|"]
    for rb, rc in zip(base["rows"], cand["rows"]):
        lines.append(
            f"| {rb['id']} {rb['message']} | {'✅' if rb['passed'] else '❌'} {rb['latency_ms']} ms "
            f"| {'✅' if rc['passed'] else '❌'} {rc['latency_ms']} ms |"
        )

    md_path = RESULTS_DIR / f"{name}.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md_path


# ---------- Ana akış ----------

def auto_pick() -> tuple[str, str]:
    """Kararlı sürüm = status: stable olan; aday = dosyadaki en son eklenen release."""
    data = yaml.safe_load(VERSIONS_FILE.read_text(encoding="utf-8"))
    releases = data.get("releases") or {}
    stable = [name for name, r in releases.items() if r.get("status") == "stable"]
    if not stable:
        sys.exit("versions.yaml içinde 'status: stable' olan bir release yok.")
    return stable[0], list(releases)[-1]


def main():
    p = argparse.ArgumentParser(description="Ajan sürümlerini soru setiyle karşılaştırır.")
    p.add_argument("--baseline", help="Mevcut kararlı sürüm, ör. r1")
    p.add_argument("--candidate", help="Denenecek yeni sürüm, ör. r2")
    p.add_argument("--auto", action="store_true",
                   help="Kararlı sürümü ve en son eklenen sürümü kendisi seçer (CI için)")
    p.add_argument("--url", default="http://127.0.0.1:8000", help="Çalışan uygulamanın adresi")
    p.add_argument("--print-models", action="store_true",
                   help="Sadece test edilecek modellerin adlarını yazar (CI için)")
    args = p.parse_args()

    if args.auto:
        args.baseline, args.candidate = auto_pick()
    if not args.baseline or not args.candidate:
        sys.exit("--baseline ve --candidate verin ya da --auto kullanın.")

    if args.print_models:
        data = yaml.safe_load(VERSIONS_FILE.read_text(encoding="utf-8"))["releases"]
        print(" ".join(sorted({data[args.baseline]["model"], data[args.candidate]["model"]})))
        return

    if args.baseline == args.candidate:
        print(f"Yeni bir aday sürüm yok (en son release '{args.candidate}' zaten kararlı). Test atlandı.")
        return

    check_release_exists(args.baseline)
    check_release_exists(args.candidate)
    questions = yaml.safe_load(QUESTIONS_FILE.read_text(encoding="utf-8"))["questions"]

    original_active = read_active()
    try:
        base = run_release(args.url, args.baseline, questions)
        cand = run_release(args.url, args.candidate, questions)
    finally:
        set_active(original_active)
        print(f"\n(versions.yaml eski hâline getirildi: active: {original_active})")

    ok, reasons = decide(base, cand)
    report = write_report(base, cand, ok, reasons)

    print("\n================ SONUÇ ================")
    print(f"{args.baseline}: {base['score']}/{base['total']}  ort. {base['avg_latency_ms']} ms")
    print(f"{args.candidate}: {cand['score']}/{cand['total']}  ort. {cand['avg_latency_ms']} ms")
    print(f"Karar: {'GEÇTİ' if ok else 'ENGELLENDİ'}")
    for r in reasons:
        print(f"  - {r}")
    print(f"Rapor: {report.relative_to(ROOT)}")

    # GitHub Actions'ta çalışıyorsa raporu çalışma sayfasının özetine de ekle
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(report.read_text(encoding="utf-8"))

    # Karar çıkış koduna da yansır: 2. dönemde GitHub Actions bunu okuyacak.
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
