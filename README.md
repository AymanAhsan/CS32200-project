# Smart Bookstore

An AI-enabled, multimodal bookstore built by **Team Lantern** for CS 32200 (Software Engineering) at the City College of New York.

It is a local [Streamlit](https://streamlit.io) app. Customers log in with their **face or voice**, ask a **store assistant** that answers from local store documents (RAG) or a free local LLM, **search** by keyword or by picture, and buy books under the store's rules for fines, VIP promotion and comment moderation. Everything runs on one computer; no data leaves it and there is no database (all state is JSON and text files in `data/`).

| Team member | Track |
| --- | --- |
| Ayman | App shell, cart, checkout and accounts; integration and demo |
| Mayesha | Catalogue, browse, keyword and picture search |
| Tasfia | Store assistant chat (Ollama + RAG), home page recommendations, README |
| Tasnuva | Registration and face/voice login |
| Yara | Business rules, ratings and moderation, reports, read-aloud |

## 1. Set up

You need **Python 3.11+**, **Git** and **[Ollama](https://ollama.com/download)**.

```bash
git clone https://github.com/AymanAhsan/CS32200-project.git
cd CS32200-project
python -m venv .venv
```

Activate the virtual environment, then install the packages:

```bash
# Windows PowerShell
.venv\Scripts\Activate.ps1
# Windows Git Bash
source .venv/Scripts/activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

If PowerShell says running scripts is disabled, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and try again.

## 2. Set up the store assistant (Ollama)

Install Ollama, make sure it is running (it starts in the background after installing), then download the two models:

```bash
ollama pull llama3.2:3b         # answers questions
ollama pull nomic-embed-text    # turns text into vectors for RAG
```

Index the store documents in `data/rag/` so the assistant can answer from them:

```bash
python -m core.chat.rag
```

Run this again whenever you add or edit a file in `data/rag/`. Each document starts with a small header saying who may read it:

```text
title: VIP perks
min_role: VC
---
VIP customers get 10% off every purchase...
```

`min_role` is `VS` (everyone), `RC` (registered customers and up), `VC` (VIPs and the manager) or `SU` (manager only). The app checks roles in code before anything reaches the LLM.

If Ollama is not running, the chat says *"The assistant is unavailable right now."* and the rest of the app keeps working.

## 3. Prepare the data

The repository already contains the seeded accounts (`su1`, `rc1`, `rc2`, `vc1`) and a 100-book catalogue with covers. To start over:

```bash
python scripts/seed_users.py --force   # starting accounts, taboo list, book lists
python scripts/fetch_books.py          # catalogue and covers from Project Gutenberg
```

To remove every account, including the store manager, run this from the project root:

```bash
python scripts/clear_accounts.py
```

This empties `data/users.json`. Biometric samples, trained models, and order history stay on disk.
If `BOOKSTORE_DEMO_DIR` is set, the command uses that directory's `data/` folder.

## 4. Enroll faces and voices

Face and voice samples are personal data: they stay in `data/faces/`, `data/voices/` and `models/`, which are never committed.

Put each person's photos (jpg/png) and voice clips (wav, mp3, ...) in folders, then attach them to an existing account and train:

```bash
python scripts/enroll.py su1 --faces path/to/photos --voices path/to/clips
python scripts/enroll.py rc1 --faces ... --voices ...
python scripts/train_face.py
python scripts/train_voice.py
```

Enroll on the **demo laptop** with its own webcam and microphone; samples recorded on other devices match poorly. New users can also register themselves on the **Register** page.

## 5. Run the app

```bash
streamlit run app.py
```

The app opens in your browser. Use the sidebar to move between pages.

**Development mode.** Before everyone is enrolled, turn on a role switcher in the sidebar so you can act as any seeded account without logging in:

```powershell
$env:BOOKSTORE_DEV_MODE = "1"     # PowerShell
streamlit run app.py
```

```bash
BOOKSTORE_DEV_MODE=1 streamlit run app.py   # Git Bash, macOS, Linux
```

Leave it **off** for the demo.

### Set up offline read-aloud

1. In the project's virtual environment, run `python -m pip install -r requirements.txt`.
2. Download the [Kokoro model archive](https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_0.tar.bz2) and extract it into the project's `models/` directory. The model file should be at `models/kokoro-multi-lang-v1_0/model.onnx`. From the project root, you can run `python -m tarfile -e "path/to/kokoro-multi-lang-v1_0.tar.bz2" models`.
3. In Streamlit, choose **Read aloud**, pick a book and section, then select a **Narrator** and **Narration speed**. Select **Generate narration** to play the result. Kokoro shows speed relative to each voice's normal pace.

Kokoro narrates bundled or cached books offline after setup. A Gutenberg title outside the local cache needs internet access for its first download. The **Basic (eSpeak NG)** option uses an existing [eSpeak NG installation](https://github.com/espeak-ng/espeak-ng/releases) and does not need the Kokoro model.

## 6. Demo

The full walkthrough of all 13 use cases is in [docs/demo.md](docs/demo.md). For the store assistant (UC-05):

1. As a visitor, ask *"What are your store hours?"* The answer is labelled **(answered via RAG from local store documents)**.
2. Ask *"Who wrote Hamlet?"* The answer is labelled **(answered by the LLM, not from local documents)**.
3. Ask *"What are total sales so far?"* as a visitor (no figures), then as `su1` (the finance summary).
4. Ask *"What are my VIP perks?"* as `rc1` and then as `vc1`; only the VIP sees the VIP document.

On the home page, visitors and the manager see the three most popular books; customers see books by the same authors and in the same categories as the books they viewed or bought.

## 7. Tests

```bash
pytest
ruff check .
ruff format --check .
```

The chat, RAG and recommender tests use fake models, so they run without Ollama.

## Project layout

```text
app.py                 home page (top 3 books) and sidebar navigation
pages/                 one file per screen (browse, search, chat, cart, login, admin, ...)
core/
  store.py             the only code that reads and writes data/
  config.py            every threshold and constant
  models.py            dataclasses for users, books, orders, chats, ...
  chat/llm.py          Ollama wrapper: generate answers, embed text
  chat/rag.py          index store documents and retrieve by role
  chat/router.py       role context -> RAG or LLM -> labelled, saved answer
  vector_index.py      NumPy cosine search, shared by RAG and picture search
  recommender.py       home page top 3
  auth/                face and voice login and registration
data/                  JSON records, covers, store documents (rag/*.txt)
scripts/               seed, fetch, enroll, train
tests/                 pytest, mirrors core/
```

See [CLAUDE.md](CLAUDE.md) for the business rules and conventions, and [PLAN.md](PLAN.md) for build progress.
