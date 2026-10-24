# CLAUDE.md

AI-enabled multimodal smart bookstore (CS 32200 team project). A local Streamlit app with face/voice login, an Ollama-powered chat box with RAG, keyword and picture search, and a rules engine for purchases, ratings and moderation. The full spec is in `proj_spec.docx` (finalized 10/2).

> Status: greenfield. The layout below is the plan; create files to match it rather than inventing new top-level folders.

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
pip install -r requirements.txt
ollama pull llama3.2:3b && ollama pull nomic-embed-text
python scripts/fetch_books.py      # populate catalogue from Gutendex (gutenberg.org)
python scripts/build_index.py      # rebuild RAG + CLIP vector files
python scripts/train_face.py       # retrain face classifier from data/faces/<user_id>/
python scripts/train_voice.py      # retrain voice classifier from data/voices/<user_id>/
streamlit run app.py
pytest
```

## Layout

```
app.py                  Streamlit entry: login + home page (top-3 books)
pages/                  One Streamlit page per feature (browse, search, chat, account, admin)
core/
  config.py             All thresholds and constants (see Business rules)
  models.py             Dataclasses: User, Book, Order, Comment
  store.py              The ONLY module that reads/writes data/ files
  rules.py              Pure business-rule functions (purchases, ratings, moderation, promotion)
  auth/face.py          YOLO detect + classify → user_id + confidence
  auth/voice.py         MFCC + SVM → user_id + confidence
  chat/router.py        Role gating → RAG-or-LLM decision → labelled answer
  chat/rag.py           Chunking, embedding, retrieval over data/rag/
  chat/llm.py           Thin Ollama wrapper
  search/keyword.py     BM25 over title/author/subject/description
  search/image.py       CLIP embedding + nearest-neighbour lookup
  vector_index.py       search(query_vec, k) -> [(id, score)]  (NumPy now; swappable for FAISS)
scripts/                One-off CLIs (fetch, index, train)
data/                   users.json, books.json, orders.json, comments.json, taboo.txt,
                        rag/*.txt, covers/, figures/, faces/, voices/, *.npy
models/                 Trained face/voice weights (gitignored)
tests/                  pytest; mirrors core/
```

## Conventions

- **Data access goes through `core/store.py` only.** Write atomically: write to a temp file, then `os.replace`. Never edit JSON from pages or other modules.
- **Business rules live in `core/rules.py` as pure functions** that take state and return new state plus events (e.g. `apply_purchase(user, cart) -> (user, order, events)`). No Streamlit or file I/O there, so they're easy to unit test.
- **Every rule gets a test**, including the boundary cases: exactly 3 vs 4 ratings, exactly $200, a balance of exactly 0.
- **Thresholds live in `core/config.py`**, never as magic numbers in code.
- **Access control is enforced in code, not by the LLM.** `chat/router.py` decides what context each role gets *before* prompting. The finance summary is only ever put in the prompt for SU.
- **Chat answers say where they came from:** "(answered via RAG from local store documents)" or "(answered by the LLM, not from local documents)". RAG is used when the top retrieval score is ≥ `RAG_THRESHOLD`.
- Pages stay thin: read state, call `core`, render. Keep logic out of `pages/`.
- Type hints on public functions. Format with `ruff format`; lint with `ruff check`.
- Face images, voice samples and trained models are personal data. Keep `data/faces/`, `data/voices/` and `models/` in `.gitignore`.

## Business rules (from spec)

"More than N" means strictly greater than N.

**Users**
- Four roles: **SU** (super-user), **VS** (visitor), **RC** (registered customer), **VC** (VIP customer).
- RC, VC and SU log in with a face and/or voice sample. VS needs no login.
- A suspended account cannot log in.

**Home page**
- RC/VC see their top 3 recommended books, based on their browsing and purchase history.
- SU/VS see the top 3 most purchased and browsed books.

**Chat**
- Each role gets progressively more: VS < RC < VC < SU.
- Only SU gets meaningful answers about the store's finances.

**Purchases (RC/VC hold a balance)**
- If the cost exceeds the balance, a $1 fine is applied.
- A negative balance means the account is suspended. Only an SU can reopen it, after a deposit brings the balance back above zero.
- An RC with more than 3 purchases, or more than $200 paid in total, is promoted to VC.
- VCs get 10% off every purchase.

**Ratings**
- Anyone can rate a book 1–5 stars and comment.
- Ratings from people who bought the book count more (`PURCHASER_WEIGHT` in config).
- A book with more than 3 ratings and an average below 2 goes on the **no-order list**.
- A book with more than 3 ratings and an average above 4 goes on the **to-order list**.

**Moderation**
- The SU maintains `taboo.txt`.
- Taboo words in comments are replaced with `*`.
- A comment with more than 3 taboo words is blocked entirely, and its author gets 1 warning.
- An RC with more than 2 warnings is suspended. A VC in the same case is demoted to RC.

**Admin**
- The SU has a GUI for adding new books.

**Browse and search**
- Browse by category, author or publication time.
- Search by keyword and/or picture (cover or internal figure).

### Open questions (decide as a team, then record the answer here)
- When the cost exceeds the balance, does the purchase still go through (pushing the balance negative), or is it rejected with only the fine applied?
- Is the rating average weighted by `PURCHASER_WEIGHT` when checking the no-order and to-order thresholds?
- When a VC is demoted, are their warnings reset?
- Creative feature (worth up to a 10% bonus): TBD.
