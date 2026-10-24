# Build plan

An incremental plan for the smart bookstore. Each phase ends in something you can run and demo, so the app works after every phase. Check items off as you go. Stack and conventions are in [CLAUDE.md](CLAUDE.md).

**Key idea: login comes late.** Until face and voice login exist (Phases 7–8), a **dev-mode role switcher** in the sidebar lets you act as any user. Every feature can be built and tested without a camera.

---

## Phase 0: Project setup
- [ ] `.venv`, `requirements.txt` (streamlit, ollama, numpy, rank_bm25, requests, pytest, ruff)
- [ ] `.gitignore`: `.venv/`, `models/`, `data/faces/`, `data/voices/`, `data/index/`, `__pycache__/`
- [ ] Folder skeleton: `core/`, `pages/`, `scripts/`, `data/`, `tests/`
- [ ] `core/config.py` holding every threshold from the spec
- [ ] `app.py` showing "Hello bookstore"

**Done when:** `streamlit run app.py` opens a page and `pytest` runs (with zero tests).

## Phase 1: Data layer and catalogue
- [ ] `core/models.py`: `User`, `Book`, `Order`, `Comment` dataclasses
- [ ] `core/store.py`: load and save JSON with atomic writes; `get_books`, `get_book`, `add_book`, `get_user`, `save_user`, etc.
- [ ] `scripts/fetch_books.py`: pull about 100 books from Gutendex into `books.json` and `data/covers/`, map Gutenberg subjects to categories (literature, science, history…), and assign prices
- [ ] `scripts/seed_users.py`: create one SU, two RCs and one VC with balances
- [ ] Tests: a save/load round-trip, and checking that an interrupted save doesn't corrupt the file

**Done when:** `books.json` has about 100 books with covers on disk.

## Phase 2: Browse, keyword search and admin
- [ ] Dev-mode sidebar role switcher (VS / a chosen RC / VC / SU), stored in `st.session_state`
- [ ] Browse page: filter by category, author and year range; a grid of covers
- [ ] Book detail page: metadata and cover (purchase and comments come later)
- [ ] `core/search/keyword.py`: BM25 over title, authors, subjects and description
- [ ] SU-only "Add book" form: fields plus a cover upload, saved through `store.add_book`
- [ ] Log each book view to `browse_log.json`

**Done when:** you can find a book by category, author, year or keyword, and the SU can add one.

## Phase 3: Accounts, purchases and promotion
- [ ] `rules.apply_purchase(user, book)`:
  - VC 10% discount
  - $1 fine when the price exceeds the balance (settle the open question in CLAUDE.md first)
  - suspension when the balance goes negative
- [ ] `rules.check_promotion(user, orders)`: an RC with more than 3 purchases or more than $200 paid becomes a VC
- [ ] Account page: balance, deposit, order history
- [ ] SU page: list suspended accounts; reactivate one with a deposit (balance must end up positive)
- [ ] Block suspended users in the role switcher (later, at login)
- [ ] Tests for every boundary: exactly $200, the 3rd vs 4th purchase, a balance of exactly 0, a VC's discounted price

**Done when:** a scripted run of buying books shows the fine, the suspension and the promotion all happening.

## Phase 4: Ratings, comments and moderation
- [ ] Comment form: 1–5 stars plus text; set `is_purchaser` from `orders.json`
- [ ] `rules.moderate(text, taboo)`: replace taboo words with `*`, count them, and block the comment if there are more than 3
- [ ] `rules.apply_warning(user)`: an RC with more than 2 warnings is suspended; a VC with more than 2 is demoted to RC
- [ ] `rules.weighted_rating(comments)` using `PURCHASER_WEIGHT`
- [ ] `rules.update_order_lists(book, comments)`: more than 3 ratings and an average below 2 means no-order; more than 3 and above 4 means to-order
- [ ] SU pages: edit the taboo list; view the no-order and to-order lists
- [ ] Tests: case-insensitive matching, punctuation next to taboo words, exactly 3 vs 4 taboo words

**Done when:** posting rude comments censors them, then blocks them, then suspends or demotes the author, and the book lists update.

## Phase 5: Home page top 3
- [ ] SU/VS: the top 3 by purchases plus views (pick a simple score, e.g. `3*purchases + views`)
- [ ] RC/VC: personalized; score unseen books by how well they match the categories and authors in the user's history
- [ ] Fallback to the popular top 3 for users with no history

**Done when:** switching roles on the home page shows different top-3 lists.

## Phase 6: Chat with an LLM and RAG
- [ ] `core/chat/llm.py`: Ollama wrapper with a timeout and a friendly error if Ollama isn't running
- [ ] Write `data/rag/*.txt`: store hours, location, policies (fines, VIP, moderation), team bios, FAQ
- [ ] `core/chat/rag.py`: chunk the docs, embed them with `nomic-embed-text`, save to `data/index/rag_*.npy`, and retrieve the top-k
- [ ] `core/vector_index.py`: `search(query_vec, k)` with NumPy cosine similarity
- [ ] `core/chat/router.py`:
  1. Role gating: build the context each role is allowed to see (VS < RC < VC < SU)
  2. If the top RAG score is at least `RAG_THRESHOLD`, answer from the docs and add "(answered via RAG)"
  3. Otherwise ask the LLM and add "(answered by the LLM)"
- [ ] SU-only finance context: revenue, fines, orders and balances computed in code and given to the LLM
- [ ] Chat page with `st.chat_input` and `st.chat_message`
- [ ] Tune `RAG_THRESHOLD` against about 10 questions that should use RAG and about 10 that shouldn't

**Done when:** "What are your store hours?" is answered via RAG, "Who wrote Hamlet?" goes to the LLM, and only the SU gets the finance report.

## Phase 7: Face login
- [ ] Enrollment page: capture about 30 shots per user with `st.camera_input` into `data/faces/<user_id>/`
- [ ] `scripts/train_face.py`: YOLO face detection, crop the faces, train `yolo11n-cls`, save to `models/face.pt`
- [ ] `core/auth/face.py`: return `predict(image) -> (user_id, confidence)` and reject anything below `FACE_MIN_CONF`
- [ ] Login page: take a photo, log the user in, and refuse suspended accounts
- [ ] Keep the dev switcher behind a `DEV_MODE` flag in config

**Done when:** each team member can log in with their face, and a stranger is rejected.

## Phase 8: Voice login
- [ ] Enrollment: record about 10 clips of 3 seconds each per user with `st.audio_input` into `data/voices/<user_id>/`
- [ ] `scripts/train_voice.py`: MFCC means and standard deviations from librosa, an SVM with probabilities, saved to `models/voice.pkl`
- [ ] `core/auth/voice.py`: `predict(audio) -> (user_id, confidence)`
- [ ] Login page: choose face, voice, or both (both means the two predictions must agree)

**Done when:** voice login works for every enrolled user.

## Phase 9: Search by picture
- [ ] Extract or collect a few internal figures for some books into `data/figures/<book_id>/`
- [ ] `scripts/build_index.py`: CLIP-embed every cover and figure into `clip_vectors.npy` and `clip_ids.json`
- [ ] `core/search/image.py`: embed the uploaded image and return the nearest books
- [ ] Search page: upload a photo, optionally combined with keywords (merge the two rankings)
- [ ] Re-index when the SU adds a book

**Done when:** a phone photo of a cover finds the right book.

## Phase 10: Creative feature (up to a 10% bonus)
Pick one and record the choice in CLAUDE.md.
- [ ] **Reading buddy:** RAG over a book's full text ("What happens in chapter 3?")
- [ ] **Mood recommender:** "I want something dark and short" in chat returns matching books
- [ ] **Voice shopping:** speak a search or command; transcribe it with a local Whisper model
- [ ] **Smart summaries:** LLM-written blurbs and "readers also liked"

## Phase 11: Polish and demo
- [ ] An end-to-end demo script that walks through every spec feature in order
- [ ] Clear errors when Ollama, the camera or the models are missing
- [ ] Final README: setup, how to enroll, how to run the demo
- [ ] Re-read the spec line by line and tick off every requirement

---

## Spec coverage checklist
| Spec item | Phase |
|---|---|
| 4 user types and privileges | 2, 3 |
| Top-3 home page | 5 |
| Chat box tiered by role, SU finance | 6 |
| Face and/or voice login | 7, 8 |
| SU GUI to add books | 2 |
| Browse by category, author, time | 2 |
| Keyword search | 2 |
| Search by picture | 9 |
| Balance, $1 fine, suspension, SU reopen | 3 |
| Ratings, purchaser weight, no-order and to-order lists | 4 |
| Taboo words, blocking, warnings, suspension and demotion | 4 |
| VIP promotion and 10% discount | 3 |
| RAG with local files, labelled source | 6 |
| Creative feature | 10 |
