# Chess Coach

Εφαρμογή σκακιού για τον δικό σου server, με τις λειτουργίες του Chessigma (δωρεάν και Supercoach) χωρίς συνδρομή και χωρίς όρια. Είναι PWA: ανοίγει από το κινητό μέσω Tailscale και εγκαθίσταται σαν εφαρμογή.

- **Μηχανή:** Stockfish τοπικά (build από τον επίσημο κώδικα), απεριόριστες αναλύσεις.
- **AI coach:** μέσω [OpenRouter](https://openrouter.ai), με ένα API key για όλα τα μοντέλα. Από προεπιλογή Claude Haiku 5.5 για εξηγήσεις, coach chat και scan.
- **Ανοίγματα:** όλες οι γραμμές ανοιχτές, από το explorer του Lichess ή από δικά σου PGN.
- **Δεδομένα:** μένουν στον server σου, σε ένα αρχείο SQLite (`./data/chess.sqlite3`).

## Εγκατάσταση

Χρειάζεσαι Docker με Compose.

```bash
git clone <repo> chess-coach && cd chess-coach
cp .env.example .env
# Βάλε το OPENROUTER_API_KEY στο .env (προαιρετικό: χωρίς αυτό δεν δουλεύουν μόνο τα AI κομμάτια)
docker compose up -d --build
```

Το πρώτο build διαρκεί λίγα λεπτά, γιατί μεταγλωττίζει τον Stockfish. Η εφαρμογή ανοίγει στο `http://<server>:8080`.

Στην πρώτη εκκίνηση ο worker φορτώνει αυτόματα:

- τα ονόματα ανοιγμάτων (3.800+ ανοίγματα, [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings), CC0), σε λίγα δευτερόλεπτα·
- 500.000 puzzles από τη [βάση puzzles του Lichess](https://database.lichess.org/#puzzles) (CC0). Το αρχείο είναι περίπου 250 MB και η φόρτωση παίρνει μερικά λεπτά. Αλλάζεις το πλήθος με `PUZZLE_LIMIT`.

Ο πρώτος λογαριασμός που φτιάχνεις γίνεται **admin**. Τους άλλους τους προσκαλείς από την οθόνη Admin: φτιάχνεις πρόσκληση και στέλνεις το link.

### Tailscale και εγκατάσταση στο κινητό

Για να εγκατασταθεί ως εφαρμογή στο Android, το Chrome θέλει HTTPS. Το πιο απλό είναι το `tailscale serve`:

```bash
sudo tailscale serve --bg 8080
# Η εφαρμογή ανοίγει στο https://<όνομα-server>.<tailnet>.ts.net
```

Βάλε `COOKIE_SECURE=1` στο `.env` όταν τη χρησιμοποιείς μόνο μέσω HTTPS. Για να μην ακούει η θύρα 8080 έξω από το tailnet, βάλε `WEB_BIND=127.0.0.1` (με `tailscale serve`) ή την IP του server στο tailnet.

Στο κινητό: άνοιξε το link στο Chrome → μενού → **Προσθήκη στην αρχική οθόνη**.

## Τι περιέχει

| Λειτουργία | Πού | Πώς δουλεύει |
| --- | --- | --- |
| Ανάλυση παρτίδων | Παρτίδες | Sync από Chess.com (μηνιαία αρχεία PubAPI) και Lichess κάθε ώρα, ή επικόλληση PGN/link. Stockfish με MultiPV 2 και όριο σε nodes, cache ανά θέση. Win% και ακρίβεια με τους τύπους του Lichess. 9 βαθμοί και σήμα Miss, γράφημα αξιολόγησης, 3 κρίσιμες στιγμές |
| Εξηγήσεις κινήσεων | Παρτίδα → Εξήγηση | Το LLM παίρνει τα δεδομένα του Stockfish και γράφει 2–3 προτάσεις. Αποθηκεύονται ανά θέση και γλώσσα και πληρώνονται μία φορά. Μπορείς να τις διορθώσεις |
| Opening trainer | Εξάσκηση → Opening trainer | Ρεπερτόριο από όνομα ανοίγματος, δικές σου κινήσεις, PGN ή Lichess study. Το δέντρο χτίζεται από τους masters (ή Lichess 2000+) με κάλυψη 85% για τον αντίπαλο, και για σένα η δημοφιλέστερη κίνηση που δεν χάνει πάνω από 0,3 πιόνι. Τρόποι: Δέντρο, Learn, Drill, Επανάληψη (FSRS), Sparring |
| Από τις παρτίδες σου | αυτόματα | Όταν βγεις από το ρεπερτόριο σε μια παρτίδα, η θέση γίνεται αμέσως επανάληψη |
| Puzzles | Εξάσκηση → Puzzles | Puzzle της ημέρας με σερί, puzzles με rating (Glicko-2) και φίλτρο θεμάτων |
| Woodpecker | Εξάσκηση → Woodpecker | Σταθερό σετ που λύνεις σε κύκλους, με χρόνο και ακρίβεια ανά κύκλο |
| Blunder training / Shield | Εξάσκηση → Blunder training | Κάθε Mistake/Blunder γίνεται «βρες την καλύτερη», κάθε Miss «τιμώρησε το λάθος», με επανάληψη FSRS. Το Blunder Shield ρωτάει πρώτα «τι απειλεί ο αντίπαλος;» |
| Sparring | Εξάσκηση → Sparring | Bots από 1320 έως πλήρη Stockfish (`UCI_LimitStrength`/`UCI_Elo`) |
| Conversion trainer | Εξάσκηση → Conversion | Θέσεις με Win% ≥ 80% από παρτίδες που δεν κέρδισες, εναντίον πλήρους Stockfish |
| Player report | Αρχική → Αναφορά | Overview, Blunders (heatmap τυφλών σημείων), Clock (από τα `%clk`), Tactics, Conversion, Openings |
| Coach chat | Coach | LLM με εργαλεία για τα δεδομένα σου (report, παρτίδες, λάθη, ρεπερτόρια) και για τον Stockfish. Κάθε σκακιστικός ισχυρισμός περνάει από τη μηχανή |
| Ημερήσιο πλάνο | Αρχική | 3–5 εργασίες από τις επαναλήψεις και τα χειρότερα κεφάλαια του report |
| Scan | Εξάσκηση → Scan | Φωτογραφία ή screenshot → FEN (μοντέλο vision) → διόρθωση → ανάλυση, παιχνίδι ή coach |
| Brain games | Brain | Βρες το τετράγωνο, Ανοιχτό ή σκούρο, Μνήμη θέσης, 8 βασίλισσες, Διαδρομές ίππου |
| Γλώσσα | Ρυθμίσεις | Ελληνικά και αγγλικά, ανά χρήστη. Ο coach απαντά στη γλώσσα του χρήστη |

### Βαθμοί κινήσεων

Η απώλεια μετριέται σε Win% του παίκτη που κινείται. Τα όρια αλλάζουν από την οθόνη Admin.

| Βαθμός | Κανόνας |
| --- | --- |
| Brilliant | Καλύτερη ή σχεδόν καλύτερη, θυσία κομματιού, η θέση δεν ήταν ήδη κερδισμένη (< 90%) |
| Great | Η μόνη καλή κίνηση: η δεύτερη καλύτερη χάνει ≥ 10% |
| Best | Η πρώτη κίνηση του Stockfish |
| Excellent / Good | Απώλεια < 2% / 2–5% |
| Book | Η θέση υπάρχει στη βάση ανοιγμάτων |
| Inaccuracy / Mistake / Blunder | 5–10% / 10–20% / ≥ 20% |
| Miss (σήμα) | Ο αντίπαλος έκανε λάθος ≥ 10% και η κίνησή σου έχασε ≥ 10% |

## Μοντέλα και κόστος (OpenRouter)

Όλες οι κλήσεις περνούν από το OpenRouter. Το μοντέλο αλλάζει από το `.env`, ξεχωριστά για εξηγήσεις, coach και scan.

Η προεπιλογή είναι το `anthropic/claude-haiku-5.5`, γιατί έχει την καλύτερη επίδοση στο σκάκι στη φθηνότερη κατηγορία τιμών. Οι επιδόσεις είναι από το benchmark chess puzzles του Epoch AI, Νοέμβριος 2026. Οι τιμές είναι από το API του OpenRouter.

| Μοντέλο | Chess puzzles | $ / 1M tokens (in / out) | Tools + εικόνες |
| --- | --- | --- | --- |
| `anthropic/claude-haiku-5.5` (προεπιλογή) | 55% | 0,10 / 0,50 | ✓ |
| `deepseek/deepseek-v4.1-flash` | 48% | 0,14 / 0,42 | ✓ |
| `openai/gpt-6-luna` | 36% | 0,10 / 0,50 | ✓ |
| `google/gemini-3.7-flash` | 66% | 0,75 / 3,75 | ✓ |

Αν θες πιο δυνατό coach, βάλε `LLM_COACH_MODEL=google/gemini-3.7-flash`: γράφει 11 μονάδες περισσότερο στο σκάκι, αλλά κοστίζει περίπου 7,5 φορές περισσότερο. Με το `LLM_FALLBACK_MODEL` ορίζεις εφεδρικό μοντέλο, για όταν το κύριο δεν είναι διαθέσιμο.

Το API το πληρώνει ο admin για όλους. Γι' αυτό:

- κάθε νέος χρήστης έχει μηνιαίο όριο (`DEFAULT_MONTHLY_LIMIT_USD`, 2 $ από προεπιλογή), που αλλάζει ανά χρήστη από την οθόνη Admin·
- η οθόνη Admin δείχνει το κόστος ανά χρήστη, χρήση και μοντέλο. Το κόστος έρχεται από το ίδιο το OpenRouter σε κάθε απάντηση·
- οι εξηγήσεις αποθηκεύονται και δεν ξαναπληρώνονται.

Με το Haiku 5.5 μια εξήγηση κοστίζει περίπου 0,0005 $ και μια απάντηση του coach με εργαλεία περίπου 0,005–0,02 $.

## Πόροι του server

| Container | Όριο | Ρόλος |
| --- | --- | --- |
| `worker` | 4 CPU, 2,25 GB | Stockfish με 4 threads και hash 512 MB, μία ανάλυση τη φορά. Sync, χτίσιμο δέντρων, εισαγωγή puzzles |
| `api` | 1 CPU, 512 MB | FastAPI και μια μικρή μηχανή (1 thread, 64 MB) για bots και γρήγορες αναλύσεις |
| `web` | 0,25 CPU, 128 MB | nginx: PWA και proxy προς το API |

Τα puzzles και οι αναλύσεις μένουν στον δίσκο. Μια παρτίδα 40 κινήσεων παίρνει περίπου ένα λεπτό με `ANALYSIS_NODES=1500000`. Αν ο server αργεί, κατέβασε το `ANALYSIS_NODES`.

## Συντήρηση

```bash
# Backup: ένα αρχείο
sqlite3 data/chess.sqlite3 ".backup data/backup-$(date +%F).sqlite3"

# Εργαλεία
docker compose exec api python -m app.cli reset-password you@example.com NEWPASSWORD
docker compose exec api python -m app.cli invite "για τον Γιώργο"
docker compose exec worker python -m app.cli import-puzzles --limit 1000000
docker compose exec worker python -m app.cli import-openings

# Νέα έκδοση του Stockfish
STOCKFISH_TAG=sf_19 docker compose build --no-cache api worker && docker compose up -d
```

Για παλιούς επεξεργαστές χωρίς AVX2 βάλε `STOCKFISH_ARCH=x86-64-sse41-popcnt` στο `.env`. Αν το build του Stockfish αποτύχει, το Dockerfile χρησιμοποιεί το πακέτο του Debian.

## Ανάπτυξη

```bash
# Backend (χρειάζεται stockfish στο PATH)
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
python -m pytest -q
uvicorn app.main:app --reload --port 8000
python -m app.worker            # σε άλλο τερματικό

# Frontend
cd frontend
npm install
npm run dev                     # http://localhost:5173, proxy του /api στο :8000
```

Δομή:

```
backend/app/
  analysis.py   Win%, ακρίβεια, βαθμοί κινήσεων
  engine.py     Stockfish και cache αξιολογήσεων ανά θέση
  sync.py       Chess.com PubAPI, Lichess, εισαγωγή PGN/link
  jobs.py       ουρά εργασιών στην SQLite και ο worker
  openings.py   ονόματα ανοιγμάτων, δέντρα ρεπερτορίου, έλεγχος παρτίδων
  puzzles.py    βάση Lichess, puzzles από τα λάθη σου, Glicko-2, Woodpecker
  srs.py        επαναλήψεις FSRS
  report.py     τα 6 κεφάλαια του report
  llm.py        κλήσεις στο OpenRouter, κόστος και όρια
  coach.py      LLM με εργαλεία
  explain.py    εξηγήσεις κινήσεων
  scan.py       εικόνα → FEN
  plan.py       ημερήσιο πλάνο
frontend/src/
  pages/        οθόνες (Home, Train, Coach, Games, Brain, …)
  components/   σκακιέρα (chessground), γράφημα, puzzles, παιχνίδι με Stockfish
  i18n.js       ελληνικά και αγγλικά
```

## Για αργότερα

- **GPU (RTX 2060):** δίκτυα Maia μέσω lc0 για πιο «ανθρώπινα» bots, ή μικρό τοπικό LLM (Ollama) αντί για το OpenRouter.
- Τα όρια των βαθμών θα ρυθμιστούν συγκρίνοντας 50 δικές σου παρτίδες με άλλο εργαλείο ανάλυσης.

## Πηγές και άδειες

- [Lichess Accuracy](https://lichess.org/page/accuracy): τύποι Win% και ακρίβειας
- [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings): ονόματα ανοιγμάτων, CC0
- [Lichess database](https://database.lichess.org/): puzzles, CC0
- [Lichess opening explorer](https://lichess.org/api#tag/Opening-Explorer): δέντρα ανοιγμάτων
- [Chess.com PubAPI](https://www.chess.com/news/view/published-data-api): παρτίδες
- [Stockfish](https://stockfishchess.org/) (GPL-3.0), [chessground](https://github.com/lichess-org/chessground) (GPL-3.0), [chess.js](https://github.com/jhlywa/chess.js), [python-chess](https://github.com/niklasf/python-chess) (GPL-3.0)
