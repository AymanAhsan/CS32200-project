# Smart Bookstore demo

## Present the integrated app

### Prepare the demo data

From the project root in PowerShell, with your Python environment active:

```powershell
python scripts/seed_demo.py .demo/baseline
$env:BOOKSTORE_DEMO_DIR = (Resolve-Path .demo/baseline).Path
```

This creates `su1`, `rc1` ($100), `rc2` ($20), and `vc1` ($250), with no purchases or warnings. *Pride and Prejudice* starts with three 5-star visitor ratings and *A Tale of Two Cities* starts with three 1-star visitor ratings. Submit a fourth matching rating for each during the demo. *Frankenstein* starts unrated. Keep the teammate who will register as `demo_guest` unenrolled during setup.

With `BOOKSTORE_DEMO_DIR` pointing at the baseline, use the [README enrollment instructions](../README.md#4-enroll-faces-and-voices) to enroll `rc1` for voice login, `rc2` for face-photo login, and `su1` for both. This gives each model two enrolled people to train on. Set up both Ollama models, run `python -m core.chat.rag`, and run one picture search with your prepared image to warm the index. Keep the baseline as your starting point once those checks are done.

For rehearsal, copy the baseline to a new directory and launch Streamlit against the copy:

```powershell
Copy-Item -LiteralPath .demo/baseline -Destination .demo/rehearsal -Recurse
$env:BOOKSTORE_DEMO_DIR = (Resolve-Path .demo/rehearsal).Path
Remove-Item Env:BOOKSTORE_DEV_MODE -ErrorAction SilentlyContinue
python -m streamlit run app.py
```

For presentation day, repeat these commands with `.demo/presentation` as the new destination. Each copy has its own data and trained model files, so the onstage registration can use `demo_guest` again. Keep the demo directories local to the laptop because enrolled copies contain biometric samples. Unset `BOOKSTORE_DEMO_DIR` in PowerShell to return to the regular store.

### Start signed in

Before presenting, open separate Streamlit sessions and sign in as `rc1` by voice and `rc2` by face photo. Leave both on **Home**. Keep a signed-in `su1` session ready for manager features and a visitor session ready for public features and registration. Keep all four sessions pointed at the same presentation copy. Open on `rc1` and show the signed-in name in the sidebar, then briefly show the photo account's sidebar.

### Walk through the features

| Use case | Walkthrough |
| --- | --- |
| UC-02 · Home | Show `rc1`'s recommendations, then show the three popular books in the visitor session. Return to `rc1` after checkout to show how viewing and buying related titles changes the recommendations. |
| UC-03 · Browse | In the voice session, browse by category, author and publication year. Open a title and show its cover and details. |
| UC-04 · Search | In the photo session, search for *Frankenstein* by keyword, then upload the prepared cover photo. Show results with both inputs. |
| UC-05 · Chat | In the voice session, ask “What are your store hours?” and show the RAG source label. Then ask “Who wrote Hamlet?” and show the LLM label. Save the visitor and `su1` finance comparison for the manager walkthrough. |
| UC-12 · Read aloud | In either customer session, open **Read aloud**, choose a bundled Gutenberg title, and select a section. Generate narration and play it. Change the narrator or speed and generate it again. See the [offline read-aloud setup](../README.md#set-up-offline-read-aloud). |
| UC-06 · Checkout and promotion | In the visitor session, add a book and show the cart's sign-in prompt. In the voice session, purchase *Frankenstein* ($13.99) four times in separate checkouts. Show the promotion on the fourth purchase, then add another copy to preview the VIP discount. Return to **Home** to show the updated recommendations. |
| UC-10 · Customer deposit | In the voice session, open **My account**, deposit $10.00 and show the balance and order history. |
| UC-07 · Rating | Give *Frankenstein* 1 star in the visitor session, then give it 5 stars in the voice session. Leave both comments blank. Show the saved ratings and how `rc1`'s purchaser rating pulls the average toward 5. |
| UC-08 · Moderation | Use the newly promoted `rc1`. Include three configured taboo words in one comment to show masking. Submit three more comments with four taboo words each. Show the warnings and the third warning's demotion to RC, then show the RC membership in **My account**. |
| UC-06 · Insufficient balance | Finish the photo account's customer walkthrough by opening *Alice's Adventures in Wonderland* ($22.99), adding it to the cart and checking out with the $20.00 balance. Show the $1.00 fine and the suspension at −$3.99. |
| UC-10 · Reopen | In `su1`'s **Manage accounts**, show `rc2`'s balance suspension. Try reopening before depositing. Then deposit $5.00, reopen the account at $1.01 and verify its active status. |
| UC-05 · Chat access | Ask the same finance question in the visitor and manager sessions to show the difference in access. |
| UC-09 · Add book | As `su1`, add a book with a cover and find it by title with **Keyword Search**. Try the same title and author again to demonstrate duplicate validation. |
| UC-11 · Reports | In the visitor session, add a fourth 5-star rating to *Pride and Prejudice* and a fourth 1-star rating to *A Tale of Two Cities*. Show the to-order and no-order lists and the finance totals as `su1`. |
| UC-13 · Register | Have the unenrolled teammate register as `demo_guest` in the visitor session with three usable face photos or three usable voice clips. Show the registration confirmation and verify the $0.00 starting balance in the manager session. |

### Clear accounts and sign in again

1. After the feature walkthrough, log out of any sessions that are still signed in. In a second PowerShell terminal at the project root, with the same Python environment active, point the clear command at the live presentation copy.

   ```powershell
   $env:BOOKSTORE_DEMO_DIR = (Resolve-Path .demo/presentation).Path
   python scripts/clear_accounts.py
   ```

2. Open **Log in** and try one of the original biometrics. Show that sign-in is refused while the account records are empty.
3. Restore the seeded account records in the same terminal. The voice clips, face photos, and trained models from setup are still available.

   ```powershell
   python scripts/seed_users.py
   ```

4. Sign in as `rc1` with a voice clip and as `rc2` with a face photo in separate sessions. Show the signed-in name after each login. Open `rc2`'s **My account** to show the earlier order and its separate fine. The clear script preserves order history, and reseeding restores the starting balances.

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

## Integration points

- Authentication sets `st.session_state["user_id"]` after a successful login and clears it on logout. Pages use `core.session.current_user()` for the active account and `require_role(SU)` for admin actions. `require_role(RC)` accepts VIP customers.
- Browse and search call `core.session.add_to_cart(book_id)`. The home page sets `st.session_state["book_id"]` before opening `pages/2_Book.py`. The navigation picks up the team pages at their assigned paths.
- The home page calls `Recommender(store).top3(user)` when the module is present. Until then, it displays the top three from `Store.popular_books()`.
- The account service uses `core.rules` when present. The isolated fallback defines the checkout contracts used here. `compute_cost(subtotal, customer)` returns the discount and fine, `check_promotion(customer)` returns the updated customer, and `reopen_account(customer)` returns an active customer or raises `ValueError` with the reason.
