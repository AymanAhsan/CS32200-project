# Build plan

An incremental plan for the smart bookstore, following the Phase II Design Report (v2.0, 24 Nov 2026). Each phase ends in something you can run and demo. Check items off as you go. Stack, conventions and business rules are in [CLAUDE.md](CLAUDE.md); `UC-nn` refers to the report's use cases.

For development without biometric enrollment, set `BOOKSTORE_DEV_MODE=1` to use the sidebar role switcher. Leave it unset for the integrated demo. See the [project memory](memory/projects/smart-bookstore.md) for owners, outstanding handoffs, and the latest verification.

---

## Phase 0: Project setup
- [x] `.venv`, `requirements.txt` (streamlit, ollama, numpy, rank_bm25, requests, pytest, ruff)
- [x] `.gitignore`: `.venv/`, `models/`, `data/faces/`, `data/voices/`, `data/index/`, `__pycache__/`, personal runtime records
- [x] Folder skeleton: `core/`, `pages/`, `scripts/`, `data/`, `tests/`
- [x] `core/config.py` holding every threshold
- [x] `app.py` with the home page, sidebar and purple-and-white theme

**Done when:** `streamlit run app.py` opens a page and `pytest` runs.

## Phase 1: Data layer and catalogue
- [x] `core/models.py`: users (SU, RC, VC), books, images, orders, ratings, comments, activity, finance summary, taboo list, book lists, and chat, document, biometric and model records
- [x] `core/store.py`: the `Store` class with the report's methods, atomic writes and all-or-nothing `commit`
- [x] `scripts/fetch_books.py`: about 100 books from Project Gutenberg with categories, estimated dates, prices and covers
- [x] `scripts/seed_users.py`: one SU, two RCs and one VC with balances, plus taboo words and empty lists
- [x] Tests: round-trips, interrupted saves, commit rollback, role context
- [x] Run `fetch_books.py` to create `books.json` and the covers

**Done when:** `books.json` has about 100 books with covers on disk.

## Phase 2: Browse, keyword search and admin add-book (UC-03, UC-04, UC-09)
- [x] Dev-mode sidebar role switcher (VS / a chosen RC / VC / SU), stored in `st.session_state`
- [ ] `core/catalog.py`: filter and sort by category, author and publication year; "No books found"
- [ ] Browse page: grid showing cover (or placeholder), title, author, category, rating and price
- [ ] Book page: details, description, average rating, visible comments; record the view with `Store.record_view` (`activity.json`); "Book not found" for a stale id
- [ ] `core/search/keyword.py`: BM25 over title, author, category and description (which holds the subjects)
- [ ] Search page with keyword input; "Enter a keyword or upload a picture" and "No matches"
- [ ] SU-only "Add book" form: validate (required fields, price > 0, date, images), reject a duplicate title + author, save through `Store.save_book`
- [ ] `core/search/index.py`: rebuild after adding; if it fails, keep the book and warn that search is out of date

**Done when:** you can find a book by category, author, year or keyword, and the SU can add one.

## Phase 3: Cart, purchases, accounts and promotion (UC-06, UC-10)
- [x] Cost calculation in `core/account_rules.py`: subtotal, VC 10% discount, then a $1 fine if the cost exceeds the balance
- [x] Checkout (`core/accounts.py`): purchase goes through even when short; negative balance suspends (reason `balance`); otherwise check promotion; save with `Store.commit`
- [x] Promotion check in `core/account_rules.py`: an RC with more than 3 purchases or more than $200 paid becomes a VC
- [ ] Integrate Yara's shared `core/rules.py` with checkout and reopening when it lands
- [x] Cart page: add from the cart, remove, unit prices, quantities, subtotal, discount, total and balance; "Cart is empty"; VS is told to log in
- [ ] Verify that Mayesha's Browse and Search pages use the existing `core.session.add_to_cart(book_id)` helper after her changes land
- [x] Account page: balance, status, order history; deposit into your own active account only
- [x] SU accounts page: every user's status and suspension reason; deposit into any customer account; reopen (balance reason needs balance > 0, warnings reason resets warnings); disabled for active accounts
- [x] Block suspended users in the role switcher (later, at login)
- [x] Tests: exactly $200, 3rd vs 4th purchase, balance exactly 0, VC discounted cost fits (no fine), fine excluded from amount paid, no promotion on a suspending purchase, deposit ≤ 0, both reopen paths

**Done when:** a scripted run of buying books shows the fine, suspension, reopening and promotion.

## Phase 4: Ratings, comments, moderation and reports (UC-07, UC-08, UC-11)
- [ ] Rating and comment form: 1–5 stars plus optional text; `is_purchaser` from orders
- [ ] Weighted average using `PURCHASER_WEIGHT`
- [ ] `rules.classify_book`: more than 3 ratings and average below 2 is no-order, above 4 is to-order; update lists after each rating
- [ ] Taboo filter: ignore case; up to 3 words masked with `*` per letter; more than 3 blocks the comment (rating still saved)
- [ ] Warnings: RC/VC author gets 1, VS gets none; more than 2 suspends an RC (reason `warnings`) or demotes a VC and resets warnings, purchase count and amount paid
- [ ] SU taboo page: add and remove words; ignore empty or duplicate additions with a message
- [ ] SU reports page: no-order and to-order lists, total sales, order count, fines; access denied for others
- [ ] Tests: punctuation next to taboo words, 3 vs 4 taboo words, 2 vs 3 warnings, 3 vs 4 ratings, average exactly 2 and 4, VS author

**Done when:** posting rude comments censors them, then blocks them, then suspends or demotes the author, and the book lists update.

## Phase 5: Home page top 3 (UC-02)
- [ ] VS/SU: the 3 books with the most views + purchases (`Store.popular_books`)
- [ ] RC/VC: score unseen books by same-category count + same-author count from their views and orders
- [ ] Fill empty slots from popular books; note when the catalogue has fewer than 3; fall back and log if history is unreadable
- [ ] Welcome message, membership status and balance for customers; cards link to the book page

**Done when:** switching roles on the home page shows different top-3 lists.

## Phase 6: Chat with an LLM and RAG (UC-05)
- [ ] `core/chat/llm.py`: generate and embed through Ollama, with a timeout and "The assistant is unavailable right now"
- [ ] Write `data/rag/*.txt`: store hours, location, policies (fines, VIP, moderation), team bios, FAQ
- [ ] Register the documents with a `min_role`, including at least one VC-only document (VIP perks)
- [ ] `core/chat/rag.py`: chunk the documents, embed with `nomic-embed-text`, save vectors under `data/index/`, retrieve the top k; add to the index rebuild
- [ ] `core/vector_index.py`: `search(query_vec, k)` with NumPy cosine similarity
- [ ] `core/chat/router.py`: build the prompt from `Store.load_context`; use the chunks if the top score is at least `RAG_THRESHOLD`; label the answer; save it with `Store.save_chat`
- [ ] Chat page with `st.chat_input`, `st.chat_message` and suggested prompts
- [ ] Tests: finance figures only in the SU context; an RC never gets another user's data; a VC's context includes everything an RC's would, plus the VC-only documents
- [ ] Tune `RAG_THRESHOLD` against about 10 questions that should use RAG and 10 that shouldn't

**Done when:** "What are your store hours?" is answered via RAG, "Who wrote Hamlet?" goes to the LLM, and only the SU gets finance figures.

## Phase 7: Registration and face login (UC-13, UC-01)
- [x] Registration page: name and unused user id; capture `N` face images with `st.camera_input`; ask to recapture if too few are usable
- [x] `scripts/train_face.py` and `core/auth/trainer.py`: detect and crop faces, train `yolo11n-cls`, save to `models/face.pt`
- [x] `core/auth/face.py`: `predict(image) -> (user_id, confidence)`; show a readable error when no face is detected
- [x] `core/auth/service.py`: register (remove samples and create no account if retraining fails) and log in (`FACE_THRESHOLD`, refuse suspended accounts)
- [x] Login page with logout and a link to registration; visitors can browse without signing in
- [x] Keep the dev switcher behind the `DEV_MODE` flag in config
- [ ] Enroll the SU and seeded accounts and verify face login on the demo laptop

**Done when:** each team member can register and log in with their face, and a stranger is rejected.

## Phase 8: Voice login (UC-01, UC-13)
- [x] Add voice to registration: record `N` clips with `st.audio_input`
- [x] `scripts/train_voice.py`: MFCC features from librosa, an SVM with probabilities, saved to `models/voice.pkl`; add to the trainer
- [x] `core/auth/voice.py`: `predict(clip) -> (user_id, confidence)`; reject silent or too-short clips
- [x] Login page: face, voice or both; apply `VOICE_THRESHOLD`; with both, the user ids must match
- [ ] Verify voice and combined login for enrolled users on the demo laptop

**Done when:** voice login works for every enrolled user.

## Phase 9: Search by picture (UC-04)
- [ ] Extract or collect internal figures for some books into `data/figures/<book_id>/`
- [ ] `scripts/build_index.py`: embed every cover and figure with CLIP and save with `Store.save_vectors`; also rebuild the RAG vectors
- [ ] `core/search/image.py`: embed the upload and return the nearest books; "Could not read image"; advise running the script if the index is missing
- [ ] `core/search/combine.py`: merge keyword and picture scores; keyword, picture and combined modes on the search page

**Done when:** a phone photo of a cover finds the right book.

## Phase 10: Creative feature (UC-12, up to a 10% bonus)
- [x] Record the PDF's choice of read-aloud for all roles
- [ ] Document read-aloud in UC-12 and `CreativeFeature.run` in the design report
- [ ] Build Gutenberg text caching with a description fallback for manually added books
- [ ] Add the Listen button, chapter picker, offline speech playback with speed choice, and readable errors for missing text or speech engine

## Phase 11: Polish and demo
- [x] Draft an end-to-end walkthrough for all 13 use cases in [docs/demo.md](docs/demo.md)
- [ ] Rehearse the integrated demo on the presentation laptop
- [ ] Clear errors when Ollama, the camera, the microphone, the models or the indexes are missing
- [ ] Final README: setup, how to register, how to run the demo
- [ ] Re-read the spec, SRS and design report and tick off every requirement

---

## Spec coverage checklist
| Spec item | Use case | Phase |
|---|---|---|
| 4 user types and privileges | all | 2, 3 |
| Face and/or voice login, logout | UC-01 | 7, 8 |
| Top-3 home page | UC-02 | 5 |
| Browse by category, author, time | UC-03 | 2 |
| Keyword search | UC-04 | 2 |
| Search by picture, combined search | UC-04 | 9 |
| Chat tiered by role, SU finance | UC-05 | 6 |
| RAG with local files, labelled source | UC-05 | 6 |
| Cart, balance, $1 fine, suspension | UC-06 | 3 |
| VIP promotion and 10% discount | UC-06 | 3 |
| Ratings and purchaser weight | UC-07 | 4 |
| Taboo words, blocking, warnings, demotion | UC-08 | 4 |
| SU GUI to add books | UC-09 | 2 |
| Deposits and SU reopening accounts | UC-10 | 3 |
| No-order and to-order lists, finance report | UC-11 | 4 |
| Creative feature | UC-12 | 10 |
| Registration and enrollment | UC-13 | 7, 8 |
