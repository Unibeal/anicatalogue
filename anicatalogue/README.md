# 🎌 AniCatalogue

Catalogue d'animes scraté depuis anime-sama.to, mis à jour automatiquement chaque semaine.

## Structure du projet

```
anicatalogue/
├── index.html                        ← Le site web
├── animes.json                       ← Les données (généré par le scraper)
├── scraper.py                        ← Le scraper Python
├── netlify.toml                      ← Config Netlify
└── .github/
    └── workflows/
        └── scrape.yml                ← Scraping automatique chaque lundi
```

## Lancer le scraper manuellement

```bash
pip install requests beautifulsoup4
python scraper.py
```
