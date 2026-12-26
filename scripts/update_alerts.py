import json
import os
import re
import hashlib
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
import requests
from bs4 import BeautifulSoup
from deep_translator import GoogleTranslator

DATA_PATH = "data/alerts.json"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; AlertaHogarBot/1.0; +https://github.com)"
}

BILINGUAL_MAP = {
    "pepper": ["pimienta", "pimiento"],
    "salmonella": ["salmonela", "salmonella"],
    "listeria": ["listeria"],
    "cheese": ["queso", "lácteo"],
    "milk": ["leche", "lácteo"],
    "chicken": ["pollo", "ave"],
    "turkey": ["pavo"],
    "egg": ["huevo", "huevos"],
    "peanut": ["cacahuete", "cacahuetes", "maní"],
    "almond": ["almendra", "frutos secos"],
    "hazelnut": ["avellana", "frutos secos"],
    "nut": ["frutos secos", "nuez"],
    "pistachio": ["pistacho"],
    "chocolate": ["chocolate", "cacao"],
    "cookie": ["galleta", "galletas"],
    "biscuit": ["galleta", "galletas"],
    "yogurt": ["yogur", "yogurt"],
    "fish": ["pescado", "atún", "salmón"],
    "tuna": ["atún"],
    "salmon": ["salmón"],
    "rice": ["arroz"],
    "pasta": ["pasta", "fideos"],
    "flour": ["harina"],
    "bread": ["pan"],
    "oil": ["aceite"],
    "honey": ["miel"],
    "tea": ["té", "infusión"],
    "coffee": ["café"],
    "juice": ["zumo", "jugo"],
    "sauce": ["salsa"],
    "spice": ["especias", "pimienta", "condimento"],
    "sesame": ["sésamo", "ajonjolí"],
    "mustard": ["mostaza"],
    "gluten": ["gluten", "trigo"],
    "soy": ["soja"],
    "plastic": ["plástico"],
    "glass": ["vidrio", "cristal"],
    "metal": ["metal"],
}

STOPWORDS = {
    "de", "la", "el", "en", "con", "por", "para", "del", "los", "las", "una",
    "uno", "unos", "unas", "y", "o", "a", "al", "se", "su", "posible", "presencia",
    "alerta", "alimentaria", "producto", "productos", "varios", "lotes", "marca",
    "sobre", "ampliacion", "informacion", "procedente", "espana", "francia",
    "alemania", "italia", "from", "with", "and", "the", "for", "food", "presence",
    "undeclared", "spp", "ref", "aesan"
}


def to_spanish(text):
    if not text:
        return ""
    try:
        res = GoogleTranslator(source="en", target="es").translate(text[:480])
        return res or text
    except Exception:
        return text


def make_id(prefix, text):
    h = hashlib.md5(text.encode("utf-8")).hexdigest()[:10]
    return f"{prefix}-{h}"


def clean_html(raw):
    if not raw:
        return ""
    soup = BeautifulSoup(raw, "html.parser")
    return " ".join(soup.get_text(" ", strip=True).split())


def extract_keywords(text):
    words = re.findall(r"[a-zA-ZáéíóúüñÁÉÍÓÚÜÑ]{3,}", text.lower())
    kws = set()
    for w in words:
        if w not in STOPWORDS:
            kws.add(w)
            if w in BILINGUAL_MAP:
                kws.update(BILINGUAL_MAP[w])
    return sorted(kws)[:25]


def extract_lots(text):
    found = re.findall(r"(?:lote[s]?\s*[:\-]?\s*)([A-Z0-9\-\/]{3,20})", text, flags=re.IGNORECASE)
    extra = re.findall(r"\bL[\-\.]?\d{3,10}[A-Z0-9]*\b", text)
    lots = []
    for item in found + extra:
        val = item.strip(" .,:;")
        if val and val not in lots:
            lots.append(val)
    return lots[:10]


def fetch_aesan_alerts():
    alerts = []
    urls = [
        "https://www.aesan.gob.es/AECOSAN/web/seguridad_alimentaria/subseccion/alertas_alimentarias.htm",
        "https://www.aesan.gob.es/AECOSAN/web/seguridad_alimentaria/subseccion/interes_general.htm",
        "https://www.aesan.gob.es/AECOSAN/web/seguridad_alimentaria/subseccion/alergenos.htm",
    ]
    seen_links = set()

    for page_url in urls:
        try:
            r = requests.get(page_url, headers=HEADERS, timeout=15)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "html.parser")
            for a in soup.find_all("a", href=True):
                title = " ".join(a.get_text(" ", strip=True).split())
                href = a["href"]
                if len(title) < 25:
                    continue
                if not any(k in title.lower() for k in ["alerta", "presencia", "listeria", "salmonella", "ampliación", "retirada", "alérgeno", "tox"]):
                    continue
                full_url = href if href.startswith("http") else f"https://www.aesan.gob.es{href}"
                if full_url in seen_links:
                    continue
                seen_links.add(full_url)

                detail_text = title
                lots = extract_lots(title)
                try:
                    dr = requests.get(full_url, headers=HEADERS, timeout=10)
                    if dr.status_code == 200:
                        dsoup = BeautifulSoup(dr.text, "html.parser")
                        main_txt = clean_html(str(dsoup.find("main") or dsoup.body))
                        if main_txt:
                            detail_text = main_txt[:600]
                            lots = extract_lots(main_txt)
                except Exception:
                    pass

                alerts.append({
                    "id": make_id("aesan", title[:80]),
                    "status": "active",
                    "title": title[:180],
                    "keywords": extract_keywords(title + " " + detail_text[:250]),
                    "brands": ["Ver ficha oficial AESAN"],
                    "reason": detail_text[:260] + ("..." if len(detail_text) > 260 else ""),
                    "affected_lots": lots,
                    "recommendation": "Comprobar producto y lote en la ficha oficial. No consumir si coincide.",
                    "source": "AESAN (España)",
                    "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                    "url": full_url,
                })
                if len(alerts) >= 20:
                    return alerts
        except Exception:
            continue

    if not alerts:
        try:
            rss_url = "https://news.google.com/rss/search?q=site:aesan.gob.es+alerta&hl=es&gl=ES&ceid=ES:es"
            r = requests.get(rss_url, headers=HEADERS, timeout=15)
            if r.status_code == 200:
                root = ET.fromstring(r.content)
                for item in root.findall(".//item")[:15]:
                    title = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    pub = (item.findtext("pubDate") or "")[:16]
                    if not title:
                        continue
                    alerts.append({
                        "id": make_id("aesan-rss", title),
                        "status": "active",
                        "title": title,
                        "keywords": extract_keywords(title),
                        "brands": ["Ver enlace oficial"],
                        "reason": title,
                        "affected_lots": extract_lots(title),
                        "recommendation": "Consultar la ficha oficial de AESAN para verificar lotes y marcas.",
                        "source": "AESAN (España)",
                        "date": pub or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                        "url": link,
                    })
        except Exception:
            pass

    return alerts


def fetch_sanidad_es():
    items = []
    try:
        rss_url = "https://news.google.com/rss/search?q=(%22Ministerio+de+Sanidad%22+OR+OMS)+(%22alerta+sanitaria%22+OR+brote+OR+gripe+OR+virus)&hl=es&gl=ES&ceid=ES:es"
        r = requests.get(rss_url, headers=HEADERS, timeout=15)
        if r.status_code == 200:
            root = ET.fromstring(r.content)
            for item in root.findall(".//item")[:4]:
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub = (item.findtext("pubDate") or "")[:16]
                if not title:
                    continue
                items.append({
                    "level": "España / Actualidad",
                    "badgeClass": "tag-ok",
                    "region": "España / Global",
                    "source": "Sanidad / Medios ES",
                    "title": title,
                    "summary": "Noticia sanitaria reciente en español. Pulsa en Leer para ver el comunicado completo.",
                    "updated": pub or "Reciente",
                    "url": link,
                })
    except Exception:
        pass
    return items


def fetch_who_alerts():
    items = []
    try:
        url = (
            "https://www.who.int/api/news/diseaseoutbreaknews"
            "?$top=6&$orderby=PublicationDate%20desc"
            "&$select=Id,Title,PublicationDate,UrlName,Summary"
        )
        r = requests.get(url, headers=HEADERS, timeout=15)
        if r.status_code == 200:
            data = r.json().get("value", [])
            for entry in data:
                title_en = (entry.get("Title") or "").strip()
                summary_en = clean_html(entry.get("Summary") or "")
                pub_date = (entry.get("PublicationDate") or "")[:10]
                url_name = entry.get("UrlName") or ""
                link = f"https://www.who.int/emergencies/disease-outbreak-news/item/{url_name}" if url_name else "https://www.who.int/emergencies/disease-outbreak-news"
                if not title_en:
                    continue
                title_es = to_spanish(title_en)
                summary_es = to_spanish(summary_en[:350]) if summary_en else "Boletín oficial de brote epidemiológico publicado por la OMS."
                items.append({
                    "level": "Alerta Mundial OMS",
                    "badgeClass": "tag-warn",
                    "region": "Global",
                    "source": "OMS (Traducido)",
                    "title": title_es,
                    "summary": (summary_es[:250] + "...") if len(summary_es) > 250 else summary_es,
                    "updated": pub_date or "Reciente",
                    "url": link,
                })
    except Exception:
        pass
    return items


def fetch_ecdc_alerts():
    items = []
    try:
        url = "https://www.ecdc.europa.eu/en/taxonomy/term/1310/feed"
        r = requests.get(url, headers=HEADERS, timeout=15)
        if r.status_code == 200:
            root = ET.fromstring(r.content)
            for item in root.findall(".//item")[:5]:
                title_en = (item.findtext("title") or "").strip()
                desc_en = clean_html(item.findtext("description") or "")
                link = (item.findtext("link") or "").strip()
                pub = (item.findtext("pubDate") or "")[:16]
                if not title_en:
                    continue
                title_es = to_spanish(title_en)
                desc_es = to_spanish(desc_en[:350]) if desc_en else "Actualización epidemiológica del centro europeo ECDC."
                items.append({
                    "level": "Europa (ECDC)",
                    "badgeClass": "tag-blue",
                    "region": "Europa",
                    "source": "ECDC UE (Traducido)",
                    "title": title_es,
                    "summary": (desc_es[:250] + "...") if len(desc_es) > 250 else desc_es,
                    "updated": pub or "Reciente",
                    "url": link,
                })
    except Exception:
        pass
    return items


def load_existing():
    if not os.path.exists(DATA_PATH):
        return {"food_alerts": [], "medical_alerts": []}
    try:
        with open(DATA_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"food_alerts": [], "medical_alerts": []}


def main():
    existing = load_existing()
    old_food = {a["id"]: a for a in existing.get("food_alerts", []) if a.get("id") != "seed-pimienta"}

    fresh_food = fetch_aesan_alerts()
    fresh_ids = {a["id"] for a in fresh_food}

    merged_food = list(fresh_food)
    for aid, old_item in old_food.items():
        if aid not in fresh_ids:
            old_item["status"] = "past"
            merged_food.append(old_item)

    merged_food = merged_food[:120]
    if not merged_food:
        merged_food = existing.get("food_alerts", [])

    medical = fetch_sanidad_es() + fetch_ecdc_alerts() + fetch_who_alerts()
    if not medical:
        medical = existing.get("medical_alerts", [])

    now_es = datetime.now(timezone.utc) + timedelta(hours=1)
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "updated_label": now_es.strftime("%d/%m/%Y · %H:%M"),
        "food_alerts": merged_food,
        "medical_alerts": medical[:15],
    }

    os.makedirs("data", exist_ok=True)
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"OK: {len(merged_food)} alertas alimentarias, {len(medical)} alertas médicas.")


if __name__ == "__main__":
    main()
