#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Monitoramento Eixo Norte (VALE / Carajás) — pipeline de coleta e consolidação.

Gera output/dashboard_state.json no formato exato consumido pelo index.html:
    { "validatedSources": <int>, "events": [ { title, type, date, place, latitude, longitude, summary } ] }
e output/dashboard_events_raw.csv (CSV técnico).

Fontes (definidas em sources.yaml):
    - INMET - Avisos (climático)
    - Portal CR2 - Leis Eldorado (político-institucional)
    - Repórter Brasil - Mineração (mídia / crise)
    - Perfis de Instagram (stubs; coleta real a implementar)

Tipos de evento (esperados pelo front): Climático, Político, Operacional, Social / Fiscalização.

Uso:
    python monitor_daily_dashboard_blocks.py

Configuração: sources.yaml e keywords.yaml na mesma pasta deste script.
"""

import os
import re
import csv
import json
import uuid
import logging
import datetime as dt
from typing import List, Dict, Any, Optional

try:
    import yaml
except ImportError:
    raise SystemExit("Dependência ausente: PyYAML. Rode: pip install -r requirements.txt")

try:
    import requests
    from bs4 import BeautifulSoup
    HAS_NET = True
except ImportError:
    requests = None
    BeautifulSoup = None
    HAS_NET = False

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(os.path.join(LOG_DIR, "monitor.log"), encoding="utf-8"),
    ],
)

MONTHS_PT = {
    1: "jan", 2: "fev", 3: "mar", 4: "abr", 5: "mai", 6: "jun",
    7: "jul", 8: "ago", 9: "set", 10: "out", 11: "nov", 12: "dez",
}

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 "
    "EixoNorteMonitor/1.0"
)


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0, tzinfo=None).isoformat() + "Z"


def load_yaml(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        logging.warning(f"Arquivo de config não encontrado: {path}")
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def parse_date_loose(text: str) -> Optional[str]:
    if not text:
        return None
    text = text.strip()
    m = re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", text)
    if m:
        d, mth, y = m.groups()
        try:
            return dt.date(int(y), int(mth), int(d)).isoformat()
        except ValueError:
            return None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
    if m:
        y, mth, d = m.groups()
        try:
            return dt.date(int(y), int(mth), int(d)).isoformat()
        except ValueError:
            return None
    return None


def within_last_n_days(date_str: Optional[str], n_days: int) -> bool:
    if not date_str:
        return False
    try:
        d = dt.date.fromisoformat(date_str)
    except ValueError:
        return False
    return (dt.date.today() - d).days <= n_days


def format_date_ptbr_short(date_str: Optional[str]) -> str:
    if not date_str:
        today = dt.date.today()
        return f"{today.day:02d} {MONTHS_PT[today.month]} {today.year}"
    try:
        d = dt.date.fromisoformat(date_str)
        return f"{d.day:02d} {MONTHS_PT[d.month]} {d.year}"
    except ValueError:
        return date_str


def contains_any(text: str, keywords: List[str]) -> List[str]:
    found = []
    lowered = (text or "").lower()
    for kw in keywords or []:
        if kw and kw.lower() in lowered:
            found.append(kw)
    return found


def guess_municipio(text: str, municipalities: List[str]) -> Optional[str]:
    lowered = (text or "").lower()
    for m in municipalities or []:
        if m.lower() in lowered:
            return m
    return None


def infer_place(text: str, municipalities: List[str]) -> str:
    muni = guess_municipio(text, municipalities)
    if muni:
        return f"{muni}, PA"
    return "Pará"


def infer_coordinates(place: str) -> Dict[str, Optional[float]]:
    coords_map = {
        "Parauapebas, PA": (-6.0678, -49.9022),
        "Ourilândia do Norte, PA": (-6.7530, -51.0857),
        "Curionópolis, PA": (-6.0991, -49.6019),
        "Canaã dos Carajás, PA": (-6.4966, -49.8777),
        "Eldorado do Carajás, PA": (-6.1048, -49.3552),
        "Marabá, PA": (-5.3811, -49.1323),
        "Pará": (-3.4168, -52.0000),
    }
    latlon = coords_map.get(place)
    if latlon:
        return {"latitude": latlon[0], "longitude": latlon[1]}
    return {"latitude": None, "longitude": None}


def map_type(found_oper, found_crise, found_politico, found_clima, source_hint=None) -> str:
    if found_clima:
        return "Climático"
    if found_crise:
        return "Social / Fiscalização"
    if found_politico:
        return "Político"
    if found_oper:
        return "Operacional"

    if source_hint:
        hint = source_hint.lower()
        if "clim" in hint:
            return "Climático"
        if "pol" in hint:
            return "Político"
        if "oper" in hint:
            return "Operacional"
        if "fiscal" in hint or "social" in hint or "crise" in hint:
            return "Social / Fiscalização"

    return "Operacional"


# ---------------------------------------------------------------------------
# Coletores
# ---------------------------------------------------------------------------
def _get_soup(url: str):
    if not HAS_NET:
        logging.warning("requests/bs4 indisponíveis — pulando coleta de rede.")
        return None
    resp = requests.get(url, timeout=20, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "html.parser")


def collect_inmet_avisos(source: Dict[str, Any]) -> List[Dict[str, Any]]:
    url = source["url"]
    soup = _get_soup(url)
    if soup is None:
        return []
    items = []
    cards = soup.select(".card, .card-body, .aviso, .row") or []
    for card in cards:
        text = normalize_whitespace(card.get_text(" "))
        if len(text) < 40:
            continue
        items.append({
            "title": text[:120],
            "summary": text[:400],
            "url": url,
            "date": parse_date_loose(text),
        })
    return items


def collect_portalcr2_eldorado(source: Dict[str, Any]) -> List[Dict[str, Any]]:
    url = source["url"]
    soup = _get_soup(url)
    if soup is None:
        return []
    items = []
    rows = soup.select("article, .list-group-item, li") or []
    for row in rows:
        text = normalize_whitespace(row.get_text(" "))
        if len(text) < 40:
            continue
        link = row.find("a")
        href = link["href"] if link and link.has_attr("href") else url
        items.append({
            "title": text[:120],
            "summary": text[:400],
            "url": href,
            "date": parse_date_loose(text),
        })
    return items


def collect_reporter_brasil_mineracao(source: Dict[str, Any]) -> List[Dict[str, Any]]:
    url = source["url"]
    soup = _get_soup(url)
    if soup is None:
        return []
    items = []
    articles = soup.select("article") or []
    for art in articles:
        title_tag = art.find(["h2", "h3"])
        if not title_tag:
            continue
        title = normalize_whitespace(title_tag.get_text(" "))
        if not title:
            continue
        link = title_tag.find("a")
        href = link["href"] if link and link.has_attr("href") else url
        summary_tag = art.find("p")
        summary = normalize_whitespace(summary_tag.get_text(" ")) if summary_tag else ""
        date_tag = art.find("time")
        date_str = None
        if date_tag and date_tag.has_attr("datetime"):
            date_str = parse_date_loose(date_tag["datetime"])
        if not date_str:
            date_str = parse_date_loose(art.get_text(" "))
        items.append({
            "title": title,
            "summary": summary[:400],
            "url": href,
            "date": date_str,
        })
    return items


def collect_instagram_stub(source: Dict[str, Any]) -> List[Dict[str, Any]]:
    logging.info(f"Instagram stub (coleta real a implementar): {source['name']}")
    return []


def collect_from_source(source: Dict[str, Any]) -> List[Dict[str, Any]]:
    sid = source.get("id")
    if sid == "inmet_avisos":
        return collect_inmet_avisos(source)
    if sid == "portalcr2_eldorado_leis":
        return collect_portalcr2_eldorado(source)
    if sid == "reporter_brasil_mineracao":
        return collect_reporter_brasil_mineracao(source)
    if source.get("type") == "instagram":
        return collect_instagram_stub(source)
    return []


# ---------------------------------------------------------------------------
# Classificação
# ---------------------------------------------------------------------------
def classify_to_dashboard_event(raw: Dict[str, Any],
                                source: Dict[str, Any],
                                sources_cfg: Dict[str, Any],
                                keywords_cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    text = normalize_whitespace(f"{raw.get('title', '')} {raw.get('summary', '')}")
    municipalities = sources_cfg.get("territory_municipalities", [])
    territory_keywords = sources_cfg.get("territory_keywords", [])

    kw_oper = keywords_cfg.get("keywords_operacional", [])
    kw_crise = keywords_cfg.get("keywords_crise", [])
    kw_politico = keywords_cfg.get("keywords_politico", [])
    kw_climatico = keywords_cfg.get("keywords_climatico", [])
    kw_gerais = keywords_cfg.get("keywords_gerais", [])

    found_oper = contains_any(text, kw_oper)
    found_crise = contains_any(text, kw_crise)
    found_politico = contains_any(text, kw_politico)
    found_clima = contains_any(text, kw_climatico)
    found_gerais = contains_any(text, kw_gerais)
    _ = contains_any(text, territory_keywords)  # sinal territorial (uso futuro)

    # mantém somente itens com algum sinal temático
    if not any([found_oper, found_crise, found_politico, found_clima, found_gerais]):
        return None

    event_type = map_type(
        found_oper, found_crise, found_politico, found_clima,
        source_hint=source.get("category_hint"),
    )

    place = infer_place(text, municipalities)
    coords = infer_coordinates(place)

    title = raw.get("title") or source["name"]
    if source["name"].startswith("INMET") and "INMET" not in title:
        title = f"INMET · {title}"
    elif source["name"].startswith("Portal CR2") and "Eldorado" not in title:
        title = f"Eldorado do Carajás · {title}"
    elif source["name"].startswith("Repórter Brasil") and "Repórter Brasil" not in title:
        title = f"Repórter Brasil · {title}"

    summary = raw.get("summary") or text[:240]
    date_fmt = format_date_ptbr_short(raw.get("date"))

    return {
        "title": title[:120],
        "type": event_type,
        "date": date_fmt,
        "place": place,
        "summary": summary[:220],
        "latitude": coords["latitude"],
        "longitude": coords["longitude"],
        "_source_url": raw.get("url") or source["url"],
        "_source_name": source["name"],
        "_raw_date_iso": raw.get("date"),
    }


# ---------------------------------------------------------------------------
# Pós-processamento
# ---------------------------------------------------------------------------
def filter_window(events: List[Dict[str, Any]], days: int) -> List[Dict[str, Any]]:
    if days <= 0:
        return events
    out = []
    for e in events:
        raw_date = e.get("_raw_date_iso")
        # mantém também itens sem data confiável (evita esvaziar o painel)
        if not raw_date or within_last_n_days(raw_date, days):
            out.append(e)
    return out


def deduplicate(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    out = []
    for e in events:
        key = (
            e.get("title", "").strip().lower(),
            e.get("type", "").strip().lower(),
            e.get("date", "").strip().lower(),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out


def export_dashboard_state(events: List[Dict[str, Any]],
                           validated_sources: int,
                           path: str) -> None:
    clean_events = []
    for e in events:
        clean_events.append({
            "title": e["title"],
            "type": e["type"],
            "date": e["date"],
            "place": e["place"],
            "summary": e["summary"],
            "latitude": e["latitude"],
            "longitude": e["longitude"],
        })
    state = {
        "validatedSources": validated_sources,
        "events": clean_events,
        "generatedAt": now_iso(),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def export_csv(events: List[Dict[str, Any]], path: str) -> None:
    if not events:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write("")
        return
    fieldnames = list(events[0].keys())
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(events)


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------
def run_pipeline():
    sources_cfg = load_yaml(os.path.join(BASE_DIR, "sources.yaml"))
    keywords_cfg = load_yaml(os.path.join(BASE_DIR, "keywords.yaml"))

    window_days = sources_cfg.get("default_window_days", 30)
    sources = [s for s in sources_cfg.get("sources", []) if s.get("enabled", True)]
    dashboard_events: List[Dict[str, Any]] = []

    for source in sources:
        try:
            raw_items = collect_from_source(source)
        except Exception as e:
            logging.exception(f"Erro na coleta da fonte {source.get('id')}: {e}")
            continue
        for raw in raw_items:
            try:
                event = classify_to_dashboard_event(raw, source, sources_cfg, keywords_cfg)
                if event:
                    dashboard_events.append(event)
            except Exception as e:
                logging.exception(f"Erro na classificação da fonte {source.get('id')}: {e}")

    dashboard_events = filter_window(dashboard_events, window_days)
    dashboard_events = deduplicate(dashboard_events)

    type_rank = {
        "Climático": 0,
        "Social / Fiscalização": 1,
        "Político": 2,
        "Operacional": 3,
    }
    dashboard_events = sorted(
        dashboard_events,
        key=lambda e: (type_rank.get(e["type"], 9), e.get("_raw_date_iso") or ""),
        reverse=False,
    )

    output_dir = os.path.join(BASE_DIR, "output")
    os.makedirs(output_dir, exist_ok=True)

    state_path = os.path.join(output_dir, "dashboard_state.json")
    csv_path = os.path.join(output_dir, "dashboard_events_raw.csv")

    export_dashboard_state(
        events=dashboard_events,
        validated_sources=len(sources),
        path=state_path,
    )
    export_csv(dashboard_events, csv_path)

    logging.info(f"Total de eventos publicados: {len(dashboard_events)}")
    logging.info(f"Arquivo compatível com o front salvo em: {state_path}")
    logging.info(f"CSV técnico salvo em: {csv_path}")


if __name__ == "__main__":
    run_pipeline()
