import json, os, re, hashlib, time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
import requests
from bs4 import BeautifulSoup
from deep_translator import GoogleTranslator

DATA_PATH = "data/alerts.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; AlertaHogarBot/1.0)"}

NOISE = ["first_page", "last_page", "arrow_forward_ios", "arrow_forward", "arrow_back", "error_outline", "calendar_today", "expand_more", "expand_less", "Volver atrás", "Imprimir", "cookie", "pill", "search", "close", "share", "menu"]
DIRTY_MARKERS = ["buscador de alertas", "red de alerta alimentaria", "laboratorio de biotoxinas", "control oficial y red", "datos abiertos", "error_outline", "arrow_back", "arrow_forward", "first_page", "calendar_today", "volver atrás"]
BILINGUAL = {"pepper": ["pimienta", "pimiento"], "salmonella": ["salmonela", "salmonella"], "listeria": ["listeria"], "cheese": ["queso"], "milk": ["leche"], "chicken": ["pollo"], "egg": ["huevo", "huevos"], "peanut": ["cacahuete"], "chocolate": ["chocolate", "cacao"], "sauce": ["salsa"], "spice": ["especias", "pimienta"], "gluten": ["gluten"], "soy": ["soja"]}
STOP = {"de", "la", "el", "en", "con", "por", "para", "del", "los", "las", "una", "uno", "unos", "unas", "y", "o", "a", "al", "se", "su", "posible", "presencia", "alerta", "alimentaria", "alimentarias", "producto", "productos", "varios", "varias", "lotes", "lote", "marca", "marcas", "sobre", "ampliación", "ampliacion", "información", "informacion", "procedente", "procedentes", "españa", "espana", "brasil", "francia", "italia", "alemania", "altamente", "tóxicas", "toxicas", "tóxica", "toxica", "semillas", "ver", "más", "mas", "aesan", "ref", "comerciales", "nombre", "envase", "diferentes", "presentaciones", "mezcla", "mezclas", "aceite", "oliva", "virgen", "extra", "grano", "bolsa", "bote", "sazonadores"}

def to_es(txt):
    if not txt: return ""
    q = txt[:450]
    try:
        r = requests.get("https://translate.googleapis.com/translate_a/single", params={"client": "gtx", "sl": "en", "tl": "es", "dt": "t", "q": q}, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        if r.status_code == 200:
            res = "".join(p[0] for p in r.json()[0] if p and p[0])
            if res and res.lower() != q.lower(): return res
    except Exception: pass
    try:
        r = requests.get("https://api.mymemory.translated.net/get", params={"q": q, "langpair": "en|es"}, timeout=10)
        if r.status_code == 200:
            res = r.json().get("responseData", {}).get("translatedText", "")
            if res and "MYMEMORY WARNING" not in res and res.lower() != q.lower(): return res
    except Exception: pass
    try:
        return GoogleTranslator(source="en", target="es").translate(q) or txt
    except Exception:
        return txt

def make_id(p, t): return f"{p}-{hashlib.md5(t.encode('utf-8')).hexdigest()[:10]}"

def strip_noise(txt):
    for w in NOISE: txt = re.sub(rf"\b{re.escape(w)}\b", " ", txt or "", flags=re.I)
    return " ".join(txt.split())

def clean_html(raw):
    if not raw: return ""
    s = BeautifulSoup(raw, "html.parser")
    for t in s(["script", "style", "nav", "header", "footer", "aside"]): t.decompose()
    return strip_noise(s.get_text(" ", strip=True))

def extract_keywords(title, brands, detail):
    m = re.search(r"\ben\s+(.+?)(?:\s+procedente|\s*\(Ref|\.$)", title, flags=re.I)
    focus = f"{m.group(1) if m else title} {' '.join(brands)}"
    kws = []
    for w in re.findall(r"[a-zA-ZáéíóúüñÁÉÍÓÚÜÑ]{3,}", focus.lower()):
        if w not in STOP and w not in kws:
            kws.append(w)
            for bw in BILINGUAL.get(w, []):
                if bw not in kws: kws.append(bw)
    for ph in ["pimienta rosa", "pimienta multicolor", "pimienta variada", "aceite picante", "salsa barbacoa", "pasta blanda"]:
        if ph in (title + " " + detail).lower() and ph not in kws: kws.insert(0, ph)
    return kws[:25]

def extract_lots(txt):
    lots = []
    pat = r"(?:N[úu]mero[s]?\s+de\s+lote[s]?(?:\s+y\s+fecha[^:\n]{0,40})?|Lote[s]?)\s*[:\-]\s*([^\n]+?)(?=\s+(?:Peso|Volumen|Temperatura|Fecha|Aspecto|Formato|Marca|Nombre|Se adjunta|EAN|C[óo]digo|Etiqueta|Según)|\.|\n|$)"
    for chunk in re.findall(pat, txt, flags=re.I):
        chunk = re.sub(r"\bL\s+(\d)", r"L\1", chunk)
        for part in re.split(r"[,;\s]+", chunk):
            p = part.strip(" .,:;()")
            if not p or ("/" in p and re.match(r"^\d{2}/\d{4}$", p)): continue
            if p.lower() in {"y", "de", "fin", "serie", "del"}: continue
            if re.match(r"^\d{1,4}$", p): continue
            if 4 <= len(p) <= 22 and any(c.isdigit() for c in p) and p not in lots:
                lots.append(p)
    return lots[:45]

def extract_brands(txt):
    out = []
    pat = r"(?:Nombre\s+de\s+marca(?:\s+comercial)?|MARCA|Marca)\s*[:\s]+([^\.;\n]{2,40}?)(?=\s+(?:Nombre|Aspecto|Formato|Peso|Volumen|Temperatura|N[úu]mero|Lote|Fecha|EAN)|\.|;|•|\n|$)"
    for b in re.findall(pat, txt):
        b = b.strip(" .,:;•\"")
        if b and 2 <= len(b) <= 35 and b.lower() not in {"comercial", "comerciales", "varias"} and b not in out:
            out.append(b)
    return out[:10]

def extract_reason(detail, title):
    i = -1
    for anchor in ["La Agencia Española de Seguridad Alimentaria", "La AESAN", "Se ha tenido conocimiento", "Se recomienda"]:
        i = detail.find(anchor)
        if i != -1: break
    body = detail[i:] if i != -1 else re.sub(r"^.*?Alertas\s+alimentarias[^\.]{0,80}\.\s*", "", detail, flags=re.I)
    body = strip_noise(re.sub(r"^.*?poblaci[óo]n\.\s*", "", body))
    if len(body) < 30 or body.lower().startswith("alertas alimentarias"):
        return title
    return body[:300] + ("..." if len(body) > 300 else "")

def fetch_aesan_alerts():
    alerts, seen = [], set()
    pages = [
        "https://www.aesan.gob.es/AECOSAN/web/seguridad_alimentaria/subseccion/alertas_alimentarias.htm",
        "https://www.aesan.gob.es/AECOSAN/web/seguridad_alimentaria/subseccion/interes_general.htm",
        "https://www.aesan.gob.es/AECOSAN/web/seguridad_alimentaria/subseccion/alergenos.htm",
    ]
    for purl in pages:
        try:
            r = requests.get(purl, headers=HEADERS, timeout=15)
            if r.status_code != 200: continue
            soup = BeautifulSoup(r.text, "html.parser")
            for t in soup(["header", "nav", "footer", "aside"]): t.decompose()
            for a in soup.find_all("a", href=True):
                href = a["href"]
                furl = href if href.startswith("http") else f"https://www.aesan.gob.es{href}"
                if furl in seen or "aesan.gob.es" not in furl: continue
                if any(x in furl.lower() for x in ["buscador", "interes_general.htm", "alergenos.htm", "alertas_alimentarias.htm", "red_de_alerta", "datos_abiertos", "complementos"]): continue
                ltxt = strip_noise(a.get_text(" ", strip=True))
                ptxt = strip_noise(a.parent.get_text(" ", strip=True)) if a.parent else ""
                gtxt = strip_noise(a.parent.parent.get_text(" ", strip=True)) if (a.parent and a.parent.parent) else ""
                cand = gtxt if ltxt.lower() in {"ver más", "ver mas", "leer más", "leer mas"} else ltxt
                if len(cand) < 25: cand = ptxt
                low = cand.lower()
                if any(b in low for b in DIRTY_MARKERS): continue
                if not any(k in low for k in ["(ref.", "alerta por", "ampliación de información", "ampliacion de informacion"]): continue
                seen.add(furl)
                title = strip_noise(re.sub(r"\s*Ver m[áa]s.*$", "", re.sub(r"^\d{1,2}\s+[A-Za-záéíóú]+\s+\d{4}\s*", "", cand))).strip()
                detail = title
                try:
                    dr = requests.get(furl, headers=HEADERS, timeout=10)
                    if dr.status_code == 200:
                        ds = BeautifulSoup(dr.text, "html.parser")
                        m = clean_html(str(ds.find("main") or ds.body))
                        if m: detail = m
                except Exception: pass
                brands = extract_brands(detail)
                barcodes = re.findall(r"(?:C[óo]digo[s]?\s+de\s+barras|EAN)\s*[:\s]+(\d{8,14})", detail, flags=re.I)
                alerts.append({
                    "id": make_id("aesan", title[:80]), "status": "active", "title": title[:190],
                    "keywords": extract_keywords(title, brands, detail),
                    "barcodes": list(dict.fromkeys(barcodes))[:15],
                    "brands": brands or ["Ver ficha oficial AESAN"],
                    "reason": extract_reason(detail, title),
                    "affected_lots": extract_lots(detail),
                    "recommendation": "Comprobar producto, marca y lote en la ficha oficial. No consumir si coincide.",
                    "source": "AESAN (España)", "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "url": furl,
                })
                if len(alerts) >= 24: return alerts
        except Exception: continue
    return alerts

def fetch_sanidad_es():
    items = []
    try:
        r = requests.get("https://news.google.com/rss/search?q=(%22Ministerio+de+Sanidad%22+OR+OMS)+(%22alerta+sanitaria%22+OR+brote+OR+gripe+OR+virus)&hl=es&gl=ES&ceid=ES:es", headers=HEADERS, timeout=15)
        if r.status_code == 200:
            for it in ET.fromstring(r.content).findall(".//item")[:4]:
                t, l = (it.findtext("title") or "").strip(), (it.findtext("link") or "").strip()
                if t: items.append({"level": "España / Actualidad", "badgeClass": "tag-ok", "region": "España / Global", "source": "Sanidad / Medios ES", "title": t, "summary": "Noticia sanitaria reciente en español. Pulsa en Leer para ver el comunicado.", "updated": (it.findtext("pubDate") or "")[:16], "url": l})
    except Exception: pass
    return items

def fetch_who_alerts():
    items = []
    try:
        r = requests.get("https://www.who.int/api/news/diseaseoutbreaknews?$top=6&$orderby=PublicationDate%20desc&$select=Id,Title,PublicationDate,UrlName,Summary", headers=HEADERS, timeout=15)
        if r.status_code == 200:
            for e in r.json().get("value", []):
                te = (e.get("Title") or "").strip()
                if not te: continue
                se = clean_html(e.get("Summary") or "")
                ses = to_es(se[:350]) if se else "Boletín oficial publicado por la OMS."
                un = e.get("UrlName") or ""
                items.append({"level": "Alerta Mundial OMS", "badgeClass": "tag-warn", "region": "Global", "source": "OMS", "title": to_es(te), "summary": (ses[:250] + "...") if len(ses) > 250 else ses, "updated": (e.get("PublicationDate") or "")[:10], "url": f"https://www.who.int/emergencies/disease-outbreak-news/item/{un}" if un else "https://www.who.int/emergencies/disease-outbreak-news"})
                time.sleep(0.2)
    except Exception: pass
    return items

def fetch_ecdc_alerts():
    items = []
    try:
        r = requests.get("https://www.ecdc.europa.eu/en/taxonomy/term/1310/feed", headers=HEADERS, timeout=15)
        if r.status_code == 200:
            for it in ET.fromstring(r.content).findall(".//item")[:5]:
                te = (it.findtext("title") or "").strip()
                if not te: continue
                de = clean_html(it.findtext("description") or "")
                des = to_es(de[:350]) if de else "Actualización epidemiológica del centro europeo ECDC."
                items.append({"level": "Europa (ECDC)", "badgeClass": "tag-blue", "region": "Europa", "source": "ECDC UE", "title": to_es(te), "summary": (des[:250] + "...") if len(des) > 250 else des, "updated": (it.findtext("pubDate") or "")[:16], "url": (it.findtext("link") or "").strip()})
                time.sleep(0.2)
    except Exception: pass
    return items

def main():
    old = {}
    if os.path.exists(DATA_PATH):
        try:
            with open(DATA_PATH, "r", encoding="utf-8") as f:
                for a in json.load(f).get("food_alerts", []):
                    blob = (a.get("title", "") + " " + a.get("reason", "")).lower()
                    if a.get("id") != "seed-pimienta" and not any(b in blob for b in DIRTY_MARKERS):
                        old[a["id"]] = a
        except Exception: pass
    fresh = fetch_aesan_alerts()
    fids = {a["id"] for a in fresh}
    merged = list(fresh) + [{**v, "status": "past"} for k, v in old.items() if k not in fids]
    med = fetch_sanidad_es() + fetch_ecdc_alerts() + fetch_who_alerts()
    now_es = datetime.now(timezone.utc) + timedelta(hours=1)
    os.makedirs("data", exist_ok=True)
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump({"updated_at": datetime.now(timezone.utc).isoformat(), "updated_label": now_es.strftime("%d/%m/%Y · %H:%M"), "food_alerts": merged[:120], "medical_alerts": med[:15]}, f, ensure_ascii=False, indent=2)
    print(f"OK: {len(merged)} alimentarias, {len(med)} médicas")

if __name__ == "__main__":
    main()
