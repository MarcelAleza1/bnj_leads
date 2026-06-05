# Machine à Lead

Pipeline automatisé pour trouver des **offres d'emploi** en France, identifier les **recruteurs** et **décisionnaires**, et enrichir leurs **emails** et **contacts**.

Sources : **Indeed France** + **LinkedIn Jobs**.

---

## Prérequis

| Outil | Version |
|-------|---------|
| Python | 3.11+ |
| pip | dernière version |

> **Pas de Docker requis** — SQLite est utilisé par défaut.  
> **Pas de MinIO** — stockage de documents supprimé.

---

## Installation (pip)

```powershell
cd leads

# Créer et activer un environnement virtuel
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux / macOS

# Installer le projet
pip install -e ".[dev]"

# Configurer l'environnement
copy .env.example .env          # Windows
# cp .env.example .env          # Linux / macOS
```

Alternative avec `requirements.txt` :

```powershell
pip install -r requirements.txt
pip install -e .
```

---

## Demarrage API (recommande)

Sans bot Telegram — tout passe par l'API REST.

```powershell
cd leads
..\.venv\Scripts\activate
pip install -e ".[dev]"
python main.py api
```

Documentation interactive : **http://127.0.0.1:8000/docs**

### Rechercher des offres + decisionnaires (endpoint principal)

```powershell
# Recherche immediate (sans sauvegarde)
curl -X POST http://127.0.0.1:8000/api/v1/search -H "Content-Type: application/json" -d "{}"

# Une seule source
curl -X POST http://127.0.0.1:8000/api/v1/search -H "Content-Type: application/json" -d "{\"source\": \"indeed_france\"}"

# Sauvegarder en base
curl -X POST http://127.0.0.1:8000/api/v1/search -H "Content-Type: application/json" -d "{\"save\": true}"
```

Reponse JSON :
- `leads[]` — offres avec `contacts`, `decision_makers`, `recruiters`, `analysis`
- `stats` — nombre d'offres, emails, decisionnaires trouves

### Consulter les resultats sauvegardes

```
GET /api/v1/jobs
GET /api/v1/jobs/{id}
GET /api/v1/contacts?decision_maker=true
GET /api/v1/outreach/leads
GET /health
```

---

## Frontend Outreach (Vite + React)

Interface CRM adaptee depuis `bnj-flux-rss` — filtres, score, email & LinkedIn.

**Terminal 1 — API :**
```powershell
cd leads
python main.py api
```

**Terminal 2 — UI :**
```powershell
cd leads\frontend
npm install
npm run dev
```

Ouvrir **http://127.0.0.1:5173/outreach**

| Action UI | API appelee |
|-----------|-------------|
| Scan LinkedIn / Scan tout | `POST /api/v1/search` (`save: true`) |
| Liste des leads | `GET /api/v1/outreach/leads` |
| Bouton Email | `POST /api/v1/outreach/leads/{id}/email` |
| Bouton LinkedIn | `POST /api/v1/outreach/leads/{id}/linkedin` |

Filtres disponibles : score 70+/80+, postes tech, entreprises **non-tech (prio)**, source Indeed/LinkedIn.

---

## Demarrage CLI (alternative)

### 1. Aperçu sans base de données

```powershell
python main.py hunt --preview
```

Scanne Indeed + LinkedIn, analyse les offres (si clé LLM configurée), enrichit les contacts.

### 2. Pipeline complet avec sauvegarde

```powershell
python main.py init --seed
python main.py hunt
```

### 3. Une seule source

```powershell
python main.py hunt --source indeed_france
python main.py hunt --preview --source linkedin_jobs
```

---

## Pipeline

```
Indeed + LinkedIn
       ↓
Sauvegarde offres + entreprises
       ↓
Extraction recruteur (annonce)
       ↓
Analyse IA → titres décisionnaires
       ↓
Enrichissement Hunter.io + Apollo.io + site web
       ↓
Emails, téléphones, LinkedIn
       ↓
Notifications (optionnel)
```

| Étape | Description |
|-------|-------------|
| Scan | Offres d'emploi direction/management en France |
| Recruteur | Nom, email, téléphone depuis l'annonce |
| Décisionnaires | Titres identifiés par l'IA (DG, DRH, DAF…) |
| Emails | Hunter.io, Apollo.io, site entreprise |
| Contacts | Téléphone, LinkedIn, score de confiance |

---

## Configuration `.env`

Variables importantes :

```env
# SQLite par défaut (aucun serveur requis)
DATABASE_URL=sqlite+aiosqlite:///./leads.db

# Clé LLM (analyse + titres décisionnaires) — Groq gratuit recommandé
LLM_PROVIDER=groq
LLM_MODEL=openai/gpt-oss-120b
GROQ_REASONING_EFFORT=medium
GROQ_API_KEY=gsk_...

# Alternatives : anthropic, openai, ollama (local)
# LLM_PROVIDER=anthropic
# ANTHROPIC_API_KEY=sk-ant-...

# Enrichissement emails (recommandé)
HUNTER_API_KEY=
APOLLO_API_KEY=

# Recherche
RECRUITMENT_SEARCH_QUERIES=directeur,CEO,DRH,directeur commercial
RECRUITMENT_LOCATION=France

# Désactiver l'IA si pas de clé API
LLM_ANALYSIS_ENABLED=false
```

---

## Commandes CLI

```powershell
python main.py hunt                  # Pipeline complet
python main.py hunt --preview        # Sans base de données
python main.py hunt --source indeed_france
python main.py init --seed           # Initialiser la base
python main.py sources               # Lister les sources
python main.py status                # Vérifier la base
python main.py api                   # API REST → http://127.0.0.1:8000/docs
python main.py analyze <uuid>        # Analyser une offre
```

Via Makefile :

```powershell
make hunt
make preview
make init-db
make test
```

---

## Docker (optionnel — PostgreSQL + Redis)

Uniquement si vous voulez PostgreSQL ou Celery :

```powershell
docker compose -f docker/docker-compose.yml up -d
```

Puis dans `.env` :

```env
DATABASE_URL=postgresql+asyncpg://leads_user:leads_pass@localhost:5432/leads_db
DATABASE_SYNC_URL=postgresql+psycopg2://leads_user:leads_pass@localhost:5432/leads_db
```

---

## Tests

```powershell
pytest tests/ -v
pytest tests/unit/ -v
```

---

## Structure

```
leads/
├── agents/
│   ├── job_pipeline.py       # Pipeline principal
│   ├── contact_enricher.py   # Recruteurs + emails
│   ├── analyzer.py           # Analyse IA
│   └── search/recruitment/   # Indeed + LinkedIn
├── core/                     # Config, modèles, schémas
├── main.py                   # CLI
├── requirements.txt          # Dépendances pip
└── pyproject.toml
```

---

## Licence

MIT
