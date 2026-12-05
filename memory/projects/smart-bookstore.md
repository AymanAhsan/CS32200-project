# Smart Bookstore project memory

The CS 32200 Team Lantern project is a local Streamlit bookstore. Tasnuva's Dec 4, 2026 “Smart Bookstore Build Plan to Finish” PDF proposes the assignments and schedule below. [PLAN.md](../../PLAN.md) is the implementation checklist. Update this record and the relevant checkboxes after each verified merge or rehearsal.

Ayman asked that implementation help stay within his assignments. His scope is the app shell, session and cart helpers, cart and checkout, customer and supervisor account pages, and integration and demo preparation on his side of the handoffs.

## Progress checked Dec 4, 2026

Local `main` at `cc0e1a7` includes Ayman's shell and accounts PR #2, Tasnuva's authentication backend PR #3, and Login/Register PR #4. The tracked catalogue has 100 books and 100 corresponding covers. The shell includes the theme, navigation, role switcher, shared cart helper, and a home page that displays popular books until personalized recommendations land.

Cart, checkout, deposits, account reopening, and VIP promotion are implemented and covered by account tests. Checkout currently uses the fallback in `core/account_rules.py`; the shared rules module is pending. The checkout rehearsal and walkthrough for all 13 use cases are drafted in [docs/demo.md](../../docs/demo.md). UC-06 and UC-10 sequence diagrams are in [docs/account-sequences.md](../../docs/account-sequences.md).

Face and voice registration, login, logout, and training are implemented in the checkout. The authentication test files could not collect locally because the virtual environment lacks `soundfile` and `cv2`. The remaining 102 tests passed and Ruff passed. The Streamlit smoke check timed out during Windows event loop startup. Enrollment, live device checks, and the integrated rehearsal are pending verification.

## Ayman's next work

1. Rehearse checkout and account management on fresh demo data using [docs/demo.md](../../docs/demo.md). Verify the $1 fine, suspension, supervisor reopen after deposit, and VIP promotion on the fourth qualifying purchase.
2. Once Mayesha's Browse and Search pages land, verify their **Add to cart** actions use the existing `core.session.add_to_cart(book_id)` helper. Once Yara's shared rules land, rerun the account boundary tests against them. Verify the home page's existing `Recommender(store).top3(user)` hook when Tasfia's module lands.
3. Prepare the presentation laptop with Tasnuva and Tasfia. Rehearse with trained face and voice models, both Ollama models, search indexes, clean demo data, and `BOOKSTORE_DEV_MODE` unset. The plan assigns `su1` to Ayman, teammates to `rc1`, `rc2`, and `vc1`, and leaves one teammate unenrolled for live registration.

## Team work still open

| Owner | Work and handoff |
| --- | --- |
| Mayesha | Build Browse, Book Details, BM25 Search, and the supervisor Add Book page. Wire the cart helper into Browse and Search. Provide the Book page for ratings and Listen, and IndexBuilder for Tasfia's RAG integration. Use Tasfia's vector search for CLIP picture and combined search. |
| Yara | Deliver shared purchase and reopen rules, ratings, moderation, taboo editor, reports, and boundary tests. The PDF records read-aloud as the chosen UC-12 feature for all roles. It calls for cached Gutenberg text, a description fallback for manually added books, offline text-to-speech, and a chapter picker. |
| Tasfia | Build role-gated Ollama/RAG chat, vector search, personalized top three, and the README. Provide the recommender and vector search for the home and picture-search integrations. |
| Tasnuva | Verify registration and face, voice, and combined login on the presentation laptop. Train with the seeded accounts and verify rejection for an unenrolled participant and a suspended customer. |
| Ayman and team | Review integrations, update sequence diagrams per owner if the final report requires them, and rehearse all 13 use cases on the presentation laptop. Confirm the final submission requirements against the Phase III assignment. |

The PDF targets core merges by **Sunday, Dec 6**, final merges and rehearsal by **Tuesday, Dec 8**, and submission by **Wednesday, Dec 9, 2026**. These are the plan's dates. The official submission requirements still need confirmation against the assignment.
