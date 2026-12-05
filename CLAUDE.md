# CLAUDE.md

AI-enabled multimodal smart bookstore (CS 32200, Team Lantern). A local Streamlit app with face/voice login, an Ollama-powered chat box with RAG, keyword and picture search, and a rules engine for purchases, ratings and moderation.

**Source documents:** the course spec `proj_spec.docx` (finalized 10/2), the SRS (Phase I, v1.2) and the **Design Report** (Phase II, v2.0, 24 Nov 2026, CS32200-DR-002). The implementation follows the design report: class and method names come from its Figure 1.1 and section 4.1. `UC-nn`, `FR-n.n`, `SR-n.n` and `A-n` below are its references. The revised E/R diagram, which adds the face, voice and LLM records, is in `docs/er/`.

> The data layer, app shell, cart, account management, and face/voice authentication are in the repository. [PLAN.md](PLAN.md) tracks implementation. [Smart Bookstore project memory](memory/projects/smart-bookstore.md) records the team's assignments, current handoffs, and demo milestones.

## Stack

- **Python 3.11+**, one virtualenv in `.venv/`
- **Streamlit**: local GUI (the spec allows a local GUI; no web deployment)
- **Ollama**: free local LLM (`llama3.2:3b`) and embeddings (`nomic-embed-text`) through the `ollama` Python package
- **Ultralytics YOLO**: face detection, plus a classifier (`yolo11n-cls`) trained on each user's face crops
- **librosa + scikit-learn**: MFCC features and an SVM for voice identification
- **sentence-transformers CLIP** (`clip-ViT-B-32`): search by picture (covers and internal figures)
- **rank_bm25**: keyword search
- **NumPy**: vector search (brute-force cosine similarity); vectors in `.npy` files
- **pytest**: tests
- **No database.** All state is JSON or text files under `data/` (spec requirement).

## Commands

```bash
python -m venv .venv && source .venv/Scripts/activate   # Windows Git Bash
pip install -r requirements.txt    # add each phase's packages as they are first used
ollama pull llama3.2:3b && ollama pull nomic-embed-text
python scripts/seed_users.py       # starting accounts, taboo list, book lists
python scripts/fetch_books.py      # populate catalogue from Project Gutenberg's catalogue feed
pytest

python scripts/train_face.py       # retrain face classifier from data/faces/<user_id>/
python scripts/train_voice.py      # retrain voice classifier from data/voices/<user_id>/
streamlit run app.py

# Planned:
python scripts/build_index.py      # rebuild BM25, CLIP and RAG indexes
```

## Layout

```
app.py                  Streamlit entry: home page (top-3 books) and sidebar navigation
.streamlit/config.toml  Purple-and-white theme
pages/                  One page per feature: login, register, browse (and book page), search,
                        chat, cart/checkout, account, admin (add book, accounts, taboo), reports
core/
  config.py             All thresholds and constants
  models.py             Dataclasses for users, records and store-wide data
  store.py              Store class: the ONLY code that reads/writes data/ files
  session.py            Active identity, role checks, development switcher and session cart
  rules.py              Pure business rules (cost, promotion, book lists, moderation, reopen)
  accounts.py           Checkout, deposit, reopen: call rules, then save through Store
  catalog.py            Browse, open a book (records the view), add a book
  recommender.py        Home page top 3
  creative.py           Book read-aloud (planned)
  auth/service.py       Login and registration
  auth/face.py          YOLO detect + classify → (user_id, confidence)
  auth/voice.py         MFCC + SVM → (user_id, confidence)
  auth/trainer.py       Retrains both models
  chat/router.py        Role context → RAG-or-LLM decision → labelled answer
  chat/rag.py           Chunking, embedding, retrieval over store documents
  chat/llm.py           Thin Ollama wrapper (generate, embed)
  search/keyword.py     BM25 over title/author/category/description (subjects)
  search/image.py       CLIP embedding + nearest-neighbour lookup
  search/combine.py     Merge keyword and picture scores
  search/index.py       IndexBuilder: rebuild BM25, CLIP and RAG indexes
  vector_index.py       search(query_vec, k) -> [(id, score)]  (NumPy now; swappable for FAISS)
scripts/                One-off CLIs (seed, fetch, index, train)
data/                   users, books, images, orders, ratings, comments, activity, lists,
                        finance, chats, documents, chunks, samples, models (.json); taboo.txt;
                        rag/*.txt, covers/, figures/<book_id>/, faces/<user_id>/,
                        voices/<user_id>/, index/<name>.npy + <name>_ids.json
models/                 Trained face/voice weights (gitignored)
docs/                   Design diagrams
tests/                  pytest; mirrors core/
```

## Conventions

- **Data access goes through `Store` in `core/store.py` only.** Writes are atomic (temp file, then `os.replace`), and `Store.commit` saves a purchase all-or-nothing. Never edit JSON from pages or other modules.
- **Business rules live in `core/rules.py` as pure functions** that take state and return new state plus events. No Streamlit or file I/O there, so they're easy to unit test. Where the report puts behaviour on a class (`RegisteredCustomer.checkout`, `deposit`, `Moderation.moderate`), that code is a thin caller: rules decide, `Store` saves.
- **Every rule gets a test**, including the boundary cases: exactly 3 vs 4 ratings, an average of exactly 2 or 4, exactly $200, a balance of exactly 0, exactly 2 vs 3 warnings, 3 vs 4 taboo words.
- **Thresholds live in `core/config.py`**, never as magic numbers in code. `PURCHASER_WEIGHT`, `RAG_THRESHOLD`, `FACE_THRESHOLD`, `VOICE_THRESHOLD` and `N` are not fixed by the spec and are ours to tune.
- **Access control is enforced in code, not by the LLM.** `Store.load_context` decides what each role may see *before* prompting. Every SU action checks the role; anyone else gets "access denied" and is sent home.
- **Chat answers say where they came from:** "(answered via RAG from local store documents)" or "(answered by the LLM, not from local documents)". RAG is used when the top retrieval score is ≥ `RAG_THRESHOLD`.
- **Failures show a readable message and the rest of the app keeps running** (SR-6.1): missing camera, microphone, model, index or Ollama.
- Pages stay thin: read state, call `core`, render. Keep logic out of `pages/`.
- GUI: purple-and-white theme with a navigation sidebar (report section 5).
- Type hints on public functions. Format with `ruff format`; lint with `ruff check`.
- Face images, voice samples and trained models are personal data. Keep `data/faces/`, `data/voices/` and `models/` in `.gitignore`.

## Business rules

"More than N" means strictly greater than N.

**Users, login and registration (UC-01, UC-13)**
- Four roles: **VS** (visitor), **RC** (registered customer), **VC** (VIP customer), **SU** (super-user). A VC is a kind of RC and can do everything an RC can.
- RC, VC and SU log in by face, voice or both. Each confidence must reach its threshold, and if both are given they must identify the same user. A suspended account cannot log in. Logout returns the user to VS.
- VS needs no login and nothing about them is stored as an account (`user_id = None` on their records).
- Registration: a VS enters a name and an unused user id, then `N` face images and/or voice clips are captured and the models retrained. The new account is an RC with balance, warnings and purchases at 0. Too few usable samples means recapture; if retraining fails, the samples are removed and no account is created.

**Home page (UC-02)**
- RC/VC: each book not in their views or orders scores (history books in the same category) + (history books by the same author); show the top 3 and fill empty slots with popular books.
- VS/SU: the 3 books with the most views + purchases.
- Fewer than 3 books: show what exists with a note. Unreadable history: show popular books and log the error.

**Browse, search and add book (UC-03, UC-04, UC-09)**
- Browse by category, author or publication time. Opening a book records a view. A missing cover shows a placeholder.
- Search by keyword and/or picture (cover or internal figure). With both, scale each score list so its best is 1, add them (a missing score counts as 0) and keep totals > 0.
- The SU adds books through a form. Title, author, category, date and price are required, price > 0, uploads must be images, and a duplicate title + author is rejected. Then BM25, CLIP and RAG indexes are rebuilt; if that fails the book is still saved, with a warning that search is out of date. Bulk import is the Gutenberg script.

**Chat (UC-05)**
- Each role gets progressively more: **VS < RC < VC < SU**.
- VS see public store and book information; RC/VC also their own account and orders; SU also all accounts, both book lists and the finance summary. Only the SU gets meaningful answers about finances.
- What puts a VC above an RC is store documents: each has a `min_role`, so there must be VC-only documents (e.g. VIP perks).
- An empty question is ignored. If Ollama is down or times out, say the assistant is unavailable.

**Purchases (UC-06)**
- Only a logged-in, active RC/VC with a non-empty cart can buy.
- A VC's 10% discount applies first. If that cost exceeds the balance, **the purchase still goes through** and both the cost and a $1 fine are deducted (FR-6.3). So a VC whose discounted cost fits pays no fine (A-8).
- A negative balance suspends the account (reason `balance`). Exactly 0 stays active (A-4).
- `amount_paid` is the cost without the fine. Each checkout counts as one purchase.
- If the account was not suspended, check promotion: an RC with more than 3 purchases, or more than $200 paid in total, becomes a VC.
- The order, user, finance summary (total sales, order count, fines) and activity are saved together or not at all.

**Deposits and reopening (UC-10)**
- A deposit must be > 0. RC/VC may deposit only into their own active account; only the SU deposits into a suspended one (FR-6.8).
- Only the SU reopens. Suspended for `balance`: the balance must be > 0 first (FR-6.5). Suspended for `warnings`: reopen at any balance, and warnings reset to 0 (FR-8.7).

**Ratings and book lists (UC-07, UC-11)**
- Anyone can rate 1–5 stars and comment. An empty comment saves the rating alone; a blocked comment still saves the rating.
- The average is weighted: a purchaser's rating counts `PURCHASER_WEIGHT` times. The rating count is not weighted.
- More than 3 ratings and an average below 2: **no-order list**. More than 3 and above 4: **to-order list**. Otherwise (including exactly 2 or 4) neither. Lists update after each rating.

**Moderation (UC-08)**
- The SU adds and removes words in `taboo.txt`; empty or duplicate additions are ignored with a message. Matching ignores case.
- Up to 3 taboo words: each is replaced by `*` repeated for its length, and the comment is shown.
- More than 3: the comment is blocked. An RC/VC author gets 1 warning; a VS comment is discarded with no warning (FR-8.6).
- More than 2 warnings (exactly 2 does nothing, A-6): an RC is suspended (reason `warnings`); a VC is demoted to RC with **warnings, purchase count and amount paid reset to 0** (FR-8.5).

**Reports (UC-11)**
- The SU sees both book lists and the finance summary. An empty list says so; an unreadable orders file shows an error instead of a summary.

**Read-aloud (UC-12)**
- The Dec 4 build plan records read-aloud as the creative feature, available to every role. Build and report updates are tracked in [PLAN.md](PLAN.md).
