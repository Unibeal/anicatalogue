#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
╔═══════════════════════════════════════════════════════════════╗
║          ANIME-SAMA.TO — SCRAPER COMPLET v2.0                 ║
║  Récupère TOUS les animes + toutes leurs métadonnées          ║
║  Export : animes.json                                         ║
╚═══════════════════════════════════════════════════════════════╝

INSTALLATION :
    pip install requests beautifulsoup4

UTILISATION :
    python scraper.py                        # Tout scraper
    python scraper.py --max 50              # Limiter à 50
    python scraper.py --slug naruto         # Un seul anime
    python scraper.py --resume              # Reprendre si interrompu
"""

import requests
import json
import time
import re
import argparse
import sys
import os
from bs4 import BeautifulSoup
from datetime import datetime

# ──────────────────────────────────────────────────────────────
#  CONFIG
# ──────────────────────────────────────────────────────────────
BASE_URL     = "https://anime-sama.to"
CATALOGUE    = f"{BASE_URL}/catalogue"
OUTPUT_FILE  = "animes.json"
RESUME_FILE  = "scraper_progress.json"   # Sauvegarde de progression
DELAY        = 1.5          # Délai entre requêtes (s)
DELAY_ERROR  = 5.0          # Délai après une erreur
MAX_RETRIES  = 3
BATCH_SAVE   = 20           # Sauvegarde tous les N animes

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Referer": BASE_URL,
    "DNT": "1",
}


# ──────────────────────────────────────────────────────────────
#  SESSION & UTILITAIRES
# ──────────────────────────────────────────────────────────────
session = requests.Session()
session.headers.update(HEADERS)


def log(msg, icon="•", end="\n"):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"\033[90m[{ts}]\033[0m {icon} {msg}", end=end)


def log_ok(msg):   print(f"  \033[32m✓\033[0m {msg}")
def log_err(msg):  print(f"  \033[31m✗\033[0m {msg}")
def log_warn(msg): print(f"  \033[33m⚠\033[0m {msg}")


def clean(text):
    if not text:
        return ""
    return re.sub(r"\s+", " ", str(text)).strip()


def get_page(url, retries=MAX_RETRIES):
    """Télécharge une page HTML avec retry exponentiel."""
    for attempt in range(1, retries + 1):
        try:
            r = session.get(url, timeout=20)
            if r.status_code == 429:
                wait = 30 * attempt
                log_warn(f"Rate limit 429 — attente {wait}s…")
                time.sleep(wait)
                continue
            if r.status_code == 403:
                log_err(f"403 Forbidden sur {url}")
                return None
            r.raise_for_status()
            return BeautifulSoup(r.text, "html.parser")
        except requests.RequestException as e:
            if attempt < retries:
                wait = DELAY_ERROR * attempt
                log_warn(f"Tentative {attempt}/{retries} — retry dans {wait:.0f}s ({e})")
                time.sleep(wait)
            else:
                log_err(f"Abandon après {retries} tentatives : {e}")
                return None
    return None


# ──────────────────────────────────────────────────────────────
#  ÉTAPE 1 — CATALOGUE : récupérer tous les slugs
# ──────────────────────────────────────────────────────────────
def get_all_slugs(max_animes=None):
    """
    Parcourt toutes les pages du catalogue et retourne une liste
    de dicts {slug, titre, url}.
    """
    log("Scan du catalogue…", "📋")
    all_items = []
    page = 1
    seen = set()

    while True:
        url = f"{CATALOGUE}/?page={page}" if page > 1 else CATALOGUE
        log(f"  Page {page} → {url}")
        soup = get_page(url)

        if not soup:
            log_warn("Page inaccessible, fin du catalogue.")
            break

        # Chaque anime est dans un <a href="/catalogue/slug/"> qui contient
        # le titre, genres, synopsis, langues, types dans son texte
        # Structure réelle trouvée : liens directs dans la liste du catalogue
        found = []

        # Chercher tous les liens catalogue avec slug valide
        for a in soup.find_all("a", href=re.compile(r"^/catalogue/[^/\s]+/?$")):
            href  = a.get("href", "").rstrip("/")
            slug  = href.replace("/catalogue/", "").strip("/")

            # Ignorer le lien "catalogue" lui-même et les slugs vides
            if not slug or slug in seen:
                continue

            # Extraire le titre — premier h2 ou texte fort dans le lien
            titre = ""
            h2 = a.find("h2")
            if h2:
                titre = clean(h2.get_text())
            if not titre:
                # Fallback : prendre le premier texte lisible
                spans = a.find_all(["strong", "b", "span"])
                for sp in spans:
                    t = clean(sp.get_text())
                    if t and len(t) > 1:
                        titre = t
                        break
            if not titre:
                titre = clean(a.get_text())[:80]

            # Extraire les genres depuis le texte du bloc si disponible
            genres = []
            genres_text = re.search(r"Genres?\s*([^\n]+)", a.get_text(), re.I)
            if genres_text:
                raw = genres_text.group(1)
                genres = [g.strip() for g in re.split(r"[,\-]", raw) if g.strip() and len(g.strip()) < 40]

            # Extraire le synopsis
            synopsis = ""
            syn_match = re.search(r"Synopsis\s*(.+?)(?:Genres|Types|Langues|$)", a.get_text(), re.DOTALL | re.I)
            if syn_match:
                synopsis = clean(syn_match.group(1))

            # Langues
            langues = []
            txt = a.get_text()
            if "VOSTFR" in txt: langues.append("VOSTFR")
            if "VF" in txt:     langues.append("VF")
            if "VASTFR" in txt: langues.append("VASTFR")

            # Types
            types = []
            if "Anime" in txt:  types.append("Anime")
            if "Scans" in txt:  types.append("Scans")
            if "Film" in txt:   types.append("Film")

            seen.add(slug)
            found.append({
                "slug":     slug,
                "url":      f"{BASE_URL}/catalogue/{slug}/",
                "titre":    titre,
                "genres":   genres,
                "synopsis": synopsis[:500] if synopsis else "",
                "langues":  langues,
                "types":    types,
            })

        if not found:
            log(f"  Aucun anime trouvé page {page} — fin du catalogue.")
            break

        all_items.extend(found)
        log_ok(f"{len(found)} animes trouvés (total : {len(all_items)})")

        if max_animes and len(all_items) >= max_animes:
            all_items = all_items[:max_animes]
            log(f"  Limite {max_animes} atteinte.", "🔢")
            break

        # Vérifier s'il y a une page suivante
        next_page = soup.find("a", href=re.compile(rf"[?&]page={page+1}"))
        if not next_page:
            # Essayer de détecter un bouton "Suivant"
            suivant = soup.find("a", string=re.compile(r"suivant|next|›|»", re.I))
            if not suivant:
                log("  Dernière page atteinte.", "⏹")
                break

        page += 1
        time.sleep(DELAY)

    return all_items


# ──────────────────────────────────────────────────────────────
#  ÉTAPE 2 — FICHE ANIME : toutes les métadonnées
# ──────────────────────────────────────────────────────────────
def scrape_fiche(item):
    """
    Scrape la fiche complète d'un anime.
    Enrichit le dict de base avec toutes les métadonnées.
    """
    url  = item["url"]
    soup = get_page(url)

    result = {
        # ── Données catalogue (déjà récupérées)
        "slug":         item["slug"],
        "url":          url,
        "titre":        item.get("titre", ""),
        "genres":       item.get("genres", []),
        "synopsis":     item.get("synopsis", ""),
        "langues":      item.get("langues", []),
        "types":        item.get("types", []),
        # ── Données fiche (à enrichir)
        "titre_alt":    [],
        "affiche":      "",
        "note":         None,
        "popularite":   None,
        "annee":        None,
        "statut":       "",
        "type_detail":  "",
        "nb_saisons":   0,
        "saisons":      [],
        "similaires":   [],
        "scraped_at":   datetime.utcnow().isoformat() + "Z",
        "erreur":       None,
    }

    if not soup:
        result["erreur"] = "Page inaccessible"
        return result

    # ── Titre principal ──────────────────────────────────────
    for sel in ["h1#titreOeuvre", "h1.titre", "h1"]:
        tag = soup.select_one(sel)
        if tag:
            t = clean(tag.get_text())
            if t:
                result["titre"] = t
                break

    # Depuis og:title si toujours vide
    if not result["titre"]:
        og = soup.find("meta", {"property": "og:title"})
        if og:
            result["titre"] = clean(og.get("content", "")).replace(" | Anime-Sama", "").replace("Anime-Sama", "").strip()

    # ── Titre alternatif (sous le h1, souvent en italique ou h2) ──
    h2 = soup.select_one("h1 + h2, h1 ~ h2, .titreAlt, .titre-alt, #titreAlt")
    if h2:
        result["titre_alt"] = [clean(t) for t in h2.get_text().split(",") if clean(t)]

    # ── Affiche ─────────────────────────────────────────────
    # Sur anime-sama.to les images sont sur GitHub raw
    for sel in [
        "img#coverOeuvre", "img.cover", "img[alt='affiche']",
        ".apercu img", "#apercu img", ".cover img",
        "img[src*='github']", "img[src*='IMG']",
    ]:
        img = soup.select_one(sel)
        if img:
            src = img.get("src") or img.get("data-src", "")
            if src:
                result["affiche"] = src if src.startswith("http") else BASE_URL + src
                break

    # Fallback og:image
    if not result["affiche"]:
        og = soup.find("meta", {"property": "og:image"})
        if og:
            result["affiche"] = og.get("content", "")

    # Pattern GitHub connu du site : raw.githubusercontent.com/Anime-Sama/IMG/img/contenu/{slug}.jpg
    if not result["affiche"]:
        result["affiche"] = f"https://raw.githubusercontent.com/Anime-Sama/IMG/img/contenu/{item['slug']}.jpg"

    # ── Synopsis ────────────────────────────────────────────
    # Sur la fiche réelle : section "Synopsis" puis un <p>
    if not result["synopsis"]:
        syn_header = soup.find(string=re.compile(r"^Synopsis$", re.I))
        if syn_header:
            parent = syn_header.find_parent()
            if parent:
                # Le synopsis est dans le prochain sibling ou dans un <p> proche
                nxt = parent.find_next_sibling()
                if nxt:
                    result["synopsis"] = clean(nxt.get_text())

    if not result["synopsis"]:
        for sel in ["#synopsis", ".synopsis", "p.synopsis", "div.synopsis"]:
            tag = soup.select_one(sel)
            if tag:
                result["synopsis"] = clean(tag.get_text())
                break

    if not result["synopsis"]:
        og = soup.find("meta", {"property": "og:description"})
        if og:
            result["synopsis"] = clean(og.get("content", ""))

    # ── Genres ──────────────────────────────────────────────
    if not result["genres"]:
        genres_header = soup.find(string=re.compile(r"^Genres?$", re.I))
        if genres_header:
            parent = genres_header.find_parent()
            if parent:
                nxt = parent.find_next_sibling()
                if nxt:
                    result["genres"] = [clean(g) for g in re.split(r",\s*", nxt.get_text()) if clean(g)]

    if not result["genres"]:
        genre_links = soup.select("a[href*='genre'], a[href*='genres'], [class*='genre']")
        result["genres"] = list(dict.fromkeys([clean(g.get_text()) for g in genre_links if clean(g.get_text()) and len(clean(g.get_text())) < 50]))

    # ── Langues ─────────────────────────────────────────────
    if not result["langues"]:
        txt = soup.get_text()
        if "VOSTFR" in txt: result["langues"].append("VOSTFR")
        if re.search(r"\bVF\b", txt): result["langues"].append("VF")
        if "VASTFR" in txt: result["langues"].append("VASTFR")

    # ── Types (Anime, Scans, Film…) ──────────────────────────
    if not result["types"]:
        txt = soup.get_text()
        if "Anime"    in txt: result["types"].append("Anime")
        if "Scans"    in txt: result["types"].append("Scans")
        if re.search(r"\bFilm\b", txt): result["types"].append("Film")

    # ── Année ───────────────────────────────────────────────
    page_text = soup.get_text()
    annee_match = re.search(r"\b(19[5-9]\d|20[0-2]\d)\b", page_text)
    if annee_match:
        result["annee"] = int(annee_match.group())

    # ── Note / Popularité ────────────────────────────────────
    note_tag = soup.select_one(".note, .rating, .score, [id*='note'], [class*='note'], [class*='rating']")
    if note_tag:
        m = re.search(r"[\d.,]+", clean(note_tag.get_text()))
        if m:
            try: result["note"] = float(m.group().replace(",", "."))
            except: pass

    # ── Saisons ──────────────────────────────────────────────
    # Sur anime-sama.to, les saisons sont dans un script JS inline :
    # var panneauAnime = [{...}, {...}]  OU dans des liens <a href="...saison1...">
    saisons = []

    # Méthode 1 : chercher dans le JS inline
    for script in soup.find_all("script"):
        txt = script.string or ""
        # Chercher le tableau panneauAnime
        m = re.search(r"var\s+panneauAnime\s*=\s*(\[[\s\S]*?\]);", txt)
        if m:
            try:
                raw = m.group(1)
                # Nettoyage JS → JSON valide
                raw = re.sub(r"//[^\n]*", "", raw)                    # Supprimer commentaires //
                raw = re.sub(r",\s*\]", "]", raw)                      # Virgule finale
                raw = re.sub(r",\s*\}", "}", raw)                      # Virgule finale obj
                raw = re.sub(r"'", '"', raw)                           # Guillemets simples → doubles
                saisons_data = json.loads(raw)
                for s in saisons_data:
                    saisons.append({
                        "nom":    s.get("title") or s.get("nom") or s.get("name", ""),
                        "url":    s.get("url", ""),
                        "langues": s.get("langues") or s.get("languages") or [],
                    })
            except Exception:
                pass
            break

    # Méthode 2 : liens <a href="...saison...">
    if not saisons:
        saison_links = soup.select(
            "a[href*='/saison']"
        )
        seen_saison_urls = set()
        for a in saison_links:
            href = a.get("href", "")
            if href in seen_saison_urls:
                continue
            seen_saison_urls.add(href)
            label = clean(a.get_text())
            full_url = href if href.startswith("http") else BASE_URL + href
            # Détecter la langue depuis l'URL
            langues_s = []
            if "/vostfr" in href.lower(): langues_s.append("VOSTFR")
            if "/vf"     in href.lower(): langues_s.append("VF")
            if "/vastfr" in href.lower(): langues_s.append("VASTFR")
            saisons.append({
                "nom":     label or href.split("/")[-2],
                "url":     full_url,
                "langues": langues_s,
            })

    # Méthode 3 : section "Anime" ou "Saison X" dans le texte
    if not saisons:
        saison_text_matches = re.findall(r"Saison\s+\d+[^<\n]*", soup.get_text(), re.I)
        for t in dict.fromkeys(saison_text_matches):
            saisons.append({"nom": t.strip(), "url": "", "langues": []})

    result["saisons"]   = saisons
    result["nb_saisons"] = len(saisons) if saisons else 1

    # ── Œuvres similaires ─────────────────────────────────────
    sims = []
    sim_header = soup.find(string=re.compile(r"(oeuvres|œuvres|similaires|recommand)", re.I))
    if sim_header:
        container = sim_header.find_parent()
        if container:
            for a in container.find_all_next("a", href=re.compile(r"/catalogue/"), limit=10):
                href = a.get("href", "")
                slug_sim = href.replace("/catalogue/", "").strip("/")
                if slug_sim and slug_sim != item["slug"]:
                    titre_sim = clean(a.get_text())[:60]
                    sims.append({"slug": slug_sim, "titre": titre_sim})
    result["similaires"] = list({s["slug"]: s for s in sims}.values())[:8]

    return result


# ──────────────────────────────────────────────────────────────
#  SAUVEGARDE PROGRESSIVE
# ──────────────────────────────────────────────────────────────
def save_results(results, output_file, total_expected=None):
    payload = {
        "source":         "anime-sama.to",
        "scraped_at":     datetime.utcnow().isoformat() + "Z",
        "total":          len(results),
        "total_expected": total_expected,
        "animes":         results,
    }
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def load_progress():
    if os.path.exists(RESUME_FILE):
        try:
            with open(RESUME_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return {"done_slugs": [], "results": []}


def save_progress(done_slugs, results):
    with open(RESUME_FILE, "w", encoding="utf-8") as f:
        json.dump({"done_slugs": done_slugs, "results": results}, f, ensure_ascii=False, indent=2)


# ──────────────────────────────────────────────────────────────
#  PIPELINE PRINCIPAL
# ──────────────────────────────────────────────────────────────
def run(max_animes, slug_single, output_file, resume):
    print("\033[1m" + "═" * 62 + "\033[0m")
    print("\033[1m  🎌  ANIME-SAMA.TO SCRAPER v2.0\033[0m")
    print("\033[1m" + "═" * 62 + "\033[0m")

    # ── Mode single anime ─────────────────────────────────────
    if slug_single:
        slug = slug_single.strip("/")
        url  = f"{BASE_URL}/catalogue/{slug}/"
        log(f"Mode single — {url}", "🎯")
        item   = {"slug": slug, "url": url, "titre": slug, "genres": [], "synopsis": "", "langues": [], "types": []}
        result = scrape_fiche(item)
        results = [result]
        save_results(results, output_file)
        log_ok(f"Sauvegardé dans {output_file}")
        return

    # ── Récupérer tous les slugs ──────────────────────────────
    # Reprendre depuis la progression si --resume
    progress = load_progress() if resume else {"done_slugs": [], "results": []}
    done_slugs = set(progress["done_slugs"])
    results    = progress["results"]

    if done_slugs:
        log(f"Reprise : {len(done_slugs)} animes déjà traités.", "♻")

    catalogue = get_all_slugs(max_animes)

    if not catalogue:
        log_err("Catalogue vide ou inaccessible. Abandon.")
        sys.exit(1)

    # Filtrer les déjà faits
    todo = [item for item in catalogue if item["slug"] not in done_slugs]
    log(f"\n{len(catalogue)} animes dans le catalogue — {len(todo)} à scraper", "🚀")
    print()

    # ── Scraper chaque fiche ──────────────────────────────────
    for i, item in enumerate(todo, 1):
        pct   = (i / len(todo)) * 100
        titre = (item.get("titre") or item["slug"])[:45]
        log(f"[{i:>4}/{len(todo)}] ({pct:5.1f}%) {titre}", "▶", end="")

        data = scrape_fiche(item)
        results.append(data)
        done_slugs.add(item["slug"])

        status = "✓" if not data.get("erreur") else "✗"
        genres  = ", ".join(data["genres"][:3]) or "—"
        saisons = data["nb_saisons"]
        print(f"  {status}  genres={genres}  saisons={saisons}")

        # Sauvegarde par batch
        if i % BATCH_SAVE == 0:
            save_results(results, output_file, len(catalogue))
            save_progress(list(done_slugs), results)
            log(f"  💾 Sauvegarde intermédiaire ({len(results)} animes)", "")

        time.sleep(DELAY)

    # ── Export final ──────────────────────────────────────────
    save_results(results, output_file, len(catalogue))

    # Nettoyer le fichier de progression
    if os.path.exists(RESUME_FILE):
        os.remove(RESUME_FILE)

    ok    = sum(1 for r in results if not r.get("erreur"))
    fails = len(results) - ok

    print()
    print("\033[1m" + "═" * 62 + "\033[0m")
    log_ok(f"{ok}/{len(results)} animes récupérés avec succès")
    if fails:
        log_warn(f"{fails} erreurs (page inaccessible ou bloquée)")
    log(f"📁 Fichier : {output_file}  ({os.path.getsize(output_file)//1024} Ko)")
    print("\033[1m" + "═" * 62 + "\033[0m")


# ──────────────────────────────────────────────────────────────
#  POINT D'ENTRÉE
# ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Scraper de métadonnées anime-sama.to",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Exemples :
  python scraper.py                  # Tout le catalogue
  python scraper.py --max 100        # Limité à 100 animes
  python scraper.py --slug naruto    # Un seul anime
  python scraper.py --resume         # Reprendre après interruption
  python scraper.py --output data.json"""
    )
    parser.add_argument("--max",    type=int,   default=None,         help="Nombre max d'animes")
    parser.add_argument("--slug",   type=str,   default=None,         help="Slug d'un seul anime")
    parser.add_argument("--output", type=str,   default=OUTPUT_FILE,  help="Fichier JSON de sortie")
    parser.add_argument("--resume", action="store_true",              help="Reprendre après interruption")

    args = parser.parse_args()
    run(
        max_animes  = args.max,
        slug_single = args.slug,
        output_file = args.output,
        resume      = args.resume,
    )
