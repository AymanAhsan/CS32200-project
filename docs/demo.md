# Smart Bookstore demo

## Rehearse checkout and account management

Start with the seeded accounts in a fresh checkout. The rehearsal writes orders and updates balances. On Windows, run the app from the project root.

```powershell
$env:BOOKSTORE_DEV_MODE = "1"
.venv/Scripts/python.exe -m streamlit run app.py
```

1. **UC-06 · Visitor cart.** Open **Cart** as the visitor. Add *Alice's Adventures in Wonderland* ($22.99). The cart shows the price and asks you to log in. Select `rc2` in the development identity switcher. The cart carries over and the $20.00 balance triggers a preview of the $1.00 fine.
2. **UC-06 · Insufficient balance.** Check out. The order completes at $23.99 and `rc2` is suspended at −$3.99. The checkout screen shows the result and the switcher drops the suspended account.
3. **UC-10 · Reopen.** Select `su1` and open **Manage accounts**. Select `rc2` and verify its suspension reason is **balance**. Try **Reopen account** before depositing. Then deposit $5.00, reopen the account at $1.01, switch back to `rc2`, and verify the previous order and separate fine under **My account**.
4. **UC-06 · Promote.** As `rc1`, make four separate purchases of *Frankenstein* ($13.99 each). The fourth checkout promotes the account to VIP. Add another copy and show the VIP discount before paying.
5. **UC-10 · Self-service deposit.** Open **My account** as `rc1`, deposit $10.00, and verify the refreshed balance and order history.

## Present the integrated app

### Prepare the demo data

From the project root in PowerShell, with your Python environment active:

```powershell
python scripts/seed_demo.py .demo/baseline
$env:BOOKSTORE_DEMO_DIR = (Resolve-Path .demo/baseline).Path
```

This creates `su1`, `rc1` ($100), `rc2` ($20), and `vc1` ($250), with no purchases or warnings. *Pride and Prejudice* starts with three 5-star visitor ratings and *A Tale of Two Cities* starts with three 1-star visitor ratings. Submit a fourth matching rating for each during the demo. *Frankenstein* starts unrated. Use `demo_guest` for live **Register**, then sign in with the same biometric method. Keep that participant unenrolled during setup.

With `BOOKSTORE_DEMO_DIR` pointing at the baseline, enroll and train the four seeded accounts using the [README enrollment instructions](../README.md#4-enroll-faces-and-voices). Set up both Ollama models, run `python -m core.chat.rag`, and run one picture search with your prepared image to warm the index. Keep the baseline as your starting point once those checks are done.

For rehearsal, copy the baseline to a new directory and launch Streamlit against the copy:

```powershell
Copy-Item -LiteralPath .demo/baseline -Destination .demo/rehearsal -Recurse
$env:BOOKSTORE_DEMO_DIR = (Resolve-Path .demo/rehearsal).Path
Remove-Item Env:BOOKSTORE_DEV_MODE -ErrorAction SilentlyContinue
python -m streamlit run app.py
```

For presentation day, repeat these commands with a new destination such as `.demo/presentation`. Each copy has its own data and trained model files, so the onstage registration can use `demo_guest` again. Keep the demo directories local to the laptop because enrolled copies contain biometric samples. Unset `BOOKSTORE_DEMO_DIR` in PowerShell to return to the regular store.

| Use case | Walkthrough |
| --- | --- |
| UC-02 · Home | Start as a visitor and show the three popular books. Return after the `rc1` purchases and show how viewing and buying related titles changes that customer's recommendations. |
| UC-03 · Browse | Browse by category, author and publication year. Open a title and show its cover and details. |
| UC-04 · Search | Search for *Frankenstein* by keyword, then upload the prepared cover photo. Show results with both inputs. |
| UC-05 · Chat | Ask “What are your store hours?” and show the RAG source label. Then ask “Who wrote Hamlet?” and show the LLM label. Ask a finance question as a visitor, then repeat as `su1` to show the difference in access. |
| UC-01 · Log in | Show the unenrolled participant being refused. Have `rc2` log in by face and `rc1` by voice. Use logout to return to visitor between identities. |
| UC-06 · Checkout | Follow the rehearsal purchases using biometric login where the rehearsal switches identity. Show `rc2`'s $1.00 fine, suspension and refused login, then return for `rc1`'s fourth purchase and VIP promotion. |
| UC-10 · Manage accounts | Have `su1` reopen `rc2` after the deposit. Log back in as `rc2` and verify the order. Show a customer depositing into their own account. |
| UC-07 · Rating | Rate a book as someone who bought it. Show that a rating saves with an empty comment and how purchaser weighting affects the average. |
| UC-08 · Moderation | On a fresh `vc1` account, use three configured taboo words in one comment to show masking. Post three comments with four taboo words each. Show the warning count and verify that the third warning demotes VIP to RC and resets warnings and purchase totals. |
| UC-09 · Add book | As `su1`, add a book with a cover and find it by title with **Keyword Search**. Try the same title and author again to demonstrate duplicate validation. |
| UC-11 · Reports | Add a fourth 5-star rating to *Pride and Prejudice* and a fourth 1-star rating to *A Tale of Two Cities*. Show the to-order and no-order lists and the finance totals as `su1`. |
| UC-12 · Read aloud | Open **Read aloud**, choose a bundled Gutenberg title, and select a section. Generate narration and play it. Change the narration speed and generate it again. See the [offline read-aloud setup](../README.md#set-up-offline-read-aloud). |
| UC-13 · Register | Have the unenrolled teammate register as `demo_guest` with three usable face photos or three usable voice clips. Log in as the new customer and confirm the starting balance is $0.00. |

## Integration points

- Authentication sets `st.session_state["user_id"]` after a successful login and clears it on logout. Pages use `core.session.current_user()` for the active account and `require_role(SU)` for admin actions. `require_role(RC)` accepts VIP customers.
- Browse and search call `core.session.add_to_cart(book_id)`. The home page sets `st.session_state["book_id"]` before opening `pages/2_Book.py`. The navigation picks up the team pages at their assigned paths.
- The home page calls `Recommender(store).top3(user)` when the module is present. Until then, it displays the top three from `Store.popular_books()`.
- The account service uses `core.rules` when present. The isolated fallback defines the checkout contracts used here. `compute_cost(subtotal, customer)` returns the discount and fine, `check_promotion(customer)` returns the updated customer, and `reopen_account(customer)` returns an active customer or raises `ValueError` with the reason.
