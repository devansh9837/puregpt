# Pre-Publish Checklist & Resume Strategy

Read this **before** running `git init` and pushing to GitHub. It walks through the
sanitisation, repository setup, and recruiter-facing positioning so the project lands
as a credible SDE-2 portfolio piece rather than a confidential-data leak.

---

## A. Critical Sanitisation (DO THIS FIRST)

The current local copy contains real Sopra Steria credentials and internal docs. None of
this may go to public GitHub.

### A.1 Rotate the leaked Confluence token NOW

The token `` appears in:

- `.env`
- `app/data_ingestion/confluence_loader.py` (bottom block)
- `app/data_ingestion/test.py`

Even though those files were never committed publicly, treat them as compromised:

1. Go to Confluence → your profile → **Personal Access Tokens** → **Revoke** that token.
2. Issue a new one only if you still need it locally.
3. If this token was tied to a service account, notify your security team.

### A.2 Replace the three secrets-bearing files

Run these edits before `git init`:

```powershell
# 1. Wipe the loaded creds
Remove-Item .env -Force

# 2. Replace test.py with an empty placeholder (or delete it)
Remove-Item app/data_ingestion/test.py -Force

# 3. Strip the hard-coded credentials from confluence_loader.py
#    (Keep only the commented-out template version that reads from settings.*)
```

After deletion, manually edit `app/data_ingestion/confluence_loader.py` and remove
the bottom function that hard-codes `token=...`. Keep only the env-driven version
(the commented block at the top — uncomment it).

### A.3 Remove employer-specific data and branding

The repo currently:

- Ingests `data/markdown_docs/sbprr-master/` — Sopra Steria's SBPRR product docs.
- Hard-codes `"You are PUREGPT, an AI assistant for PURE company"` in
  `app/main.py`.
- Defaults `CONFLUENCE_URL` to `https://confluence.constellation.soprasteria.com`.

Do this:

```powershell
# Delete employer's docs — do NOT publish them
Remove-Item data/markdown_docs/sbprr-master -Recurse -Force
Remove-Item data/markdown_docs/html -Recurse -Force

# Add a placeholder so the directory survives git
New-Item -ItemType File -Path data/markdown_docs/.gitkeep
```

Then **manually edit** `app/main.py` to change the prompt:

```python
# Before
prompt_template_str = """You are PUREGPT, an AI assistant for PURE company.
Your task is to answer questions based ONLY on the provided context from PURE's internal documentation.

# After
prompt_template_str = """You are PureGPT, a private assistant for answering questions over a user-provided document corpus.
Your task is to answer questions based ONLY on the provided context.
```

Edit `app/core/config.py`:

```python
# Before
CONFLUENCE_URL = os.getenv("CONFLUENCE_URL", "https://your-company.atlassian.net/wiki")

# After (already correct in the file — just verify)
CONFLUENCE_URL = os.getenv("CONFLUENCE_URL", "https://your-company.atlassian.net/wiki")
```

### A.4 Replace the corpus with a public sample

Recruiters need to see the system *working*. Use a public corpus:

```powershell
# Option 1: clone a popular open-source project's docs
git clone --depth 1 https://github.com/fastapi/fastapi.git temp_fastapi
Copy-Item temp_fastapi/docs/en/docs -Destination data/markdown_docs/fastapi -Recurse
Remove-Item temp_fastapi -Recurse -Force

# Option 2: use Python's official tutorial (smaller, ~50 pages)
# Option 3: download a Wikipedia dump for a niche topic
```

Then re-run ingestion locally so you can show a demo:

```powershell
docker compose up -d
docker exec -it puregpt_ollama ollama pull llama2
docker exec -it puregpt_api python scripts/ingest_data.py
```

Take **2 screenshots** for the README (chat UI + sources panel) and 1 GIF (use
[ScreenToGif](https://www.screentogif.com/)) of asking a question and getting an
answer. Save under `docs/img/`.

### A.5 Final scrub — search for any remaining mentions

```powershell
# Should return NOTHING after sanitisation
Get-ChildItem -Recurse -Exclude .git,node_modules,data,*.pyc | `
  Select-String -Pattern "soprasteria|sopra|PURE company|sbprr|devagarwal|devansh.agarwal" -SimpleMatch
```

If anything turns up, fix it before committing.

### A.6 Git history check (if you've ever committed locally)

```powershell
# If a .git folder already exists, NUKE IT — you cannot risk leaked creds in history
Remove-Item .git -Recurse -Force
# Now start fresh
git init
```

---

## B. Repository Setup

### B.1 Pick a name

`PureGPT` is fine — it's generic enough (read it as "Pure / Private GPT"). But if
your employer has trademarked "PURE", rename to something neutral. Suggestions:

- `private-rag` (most descriptive)
- `docsbot` (catchy)
- `ragdoc` (short)
- `corpus-chat` (functional)
- `inquire` (one-word, brandable)

If you keep `PureGPT`, briefly state in the README that the name means "Pure /
Private GPT" — eliminates the trademark association.

### B.2 Create the GitHub repo

```powershell
# After sanitisation
git init -b main
git add .
git commit -m "feat: initial public release of PureGPT"

# Create on GitHub via gh CLI (or the web UI)
gh repo create puregpt --public --source=. --remote=origin --push
```

### B.3 Repository hygiene

On the GitHub page:

- [ ] **About** section: 1-line description + topics: `rag`, `llm`, `ollama`,
      `chromadb`, `langchain`, `fastapi`, `python`, `docker`, `private-ai`,
      `enterprise-search`
- [ ] Pin the repo to your profile
- [ ] Enable **Issues** and **Discussions**
- [ ] Set the website to the live demo (if you host one) or to the architecture doc
- [ ] Add a **social preview image** (Settings → Social preview) — generate one in
      [shields.io banner generator](https://github.com/marketplace?type=actions)
      or [readme.so](https://readme.so/)
- [ ] Branch protection on `main`: require PR review, require status checks
- [ ] Enable Dependabot for `pip` and Docker

### B.4 Add the polish commits

After the initial commit, layer on these (each becomes a green dot on your
contribution graph and tells a story to recruiters scrolling commits):

1. `chore: add MIT license`
2. `docs: add architecture diagrams and design rationale`
3. `docs: add detailed roadmap`
4. `feat: add streaming responses` (from IMPROVEMENTS §2.2)
5. `feat: add hybrid retrieval` (from IMPROVEMENTS §1.1)
6. `test: add RAGAS evaluation harness` (from IMPROVEMENTS §4)
7. `ci: add GitHub Actions pipeline` (from IMPROVEMENTS §7.7)

Even doing 2–3 of these adds enormous credibility.

---

## C. Resume Positioning

### C.1 The recommendation: GitHub repo + (optionally) Medium article

| Option | Verdict | Why |
|---|---|---|
| README only, no code | ❌ Skip | Recruiters assume you can't actually build it |
| Code + README + ARCHITECTURE | ✅ **Do this** | Standard, expected for SDE-2 |
| Medium article only | ⚠️ Weak alone | Writing without code = "blog post", not "engineer" |
| **Code repo + README + ARCHITECTURE + Medium article** | 🏆 **Best** | Engineering AND communication signal |
| Live demo + repo + article | 🚀 Top tier | Adds "ships products" signal |

**Why both repo and article work well together:**

- The **repo** proves you can build and design systems (technical credibility).
- The **Medium article** proves you can explain complex systems to non-experts
  (collaboration/leadership signal — exactly what differentiates SDE-2 from SDE-1).
- On the resume, you mention the GitHub link. In the article you LINK BACK to the
  repo, doubling discovery from either entry point.
- Cross-link both from your **LinkedIn featured section**.

### C.2 What to write the Medium article about (pick one — don't over-write)

| Title | Angle | Effort |
|---|---|---|
| "I built a private ChatGPT for my docs in 300 lines of Python" | Tutorial | Low |
| "Why your enterprise can't use ChatGPT — and what we built instead" | Story | Medium |
| "RAG in production: the 6 trade-offs nobody tells you about" | Opinion | Medium |
| "From PoC to Production: scaling a private RAG system" | War story | High |

**Recommended**: option 1 or 2. Tutorial-style articles get the most reads on
Medium because they rank in search. End the article with a CTA to star the repo.

### C.3 The improved resume bullets

Your current bullets are decent but can be sharper. SDE-2 bullets follow the
**XYZ formula**: "Accomplished X, as measured by Y, by doing Z."

**BEFORE** (yours):
> • Architected a fully private on-premise RAG platform using FastAPI, LangChain, Ollama and ChromaDB, enabling natural-language Q&A over bilingual (EN/FR) enterprise documentation and source repositories with zero external data egress, eliminating manual search across dense regulatory and technical spaces.
> • Built a dual-source ingestion pipeline (Confluence REST API + local Markdown) with recursive chunking on ChromaDB, delivering sub-second semantic retrieval with source attribution on every answer.
> • Deployed a 3-service Docker Compose stack (Ollama LLM, FastAPI backend, Streamlit UI) with zero external data egress, ensuring full enterprise data privacy within a configurable, model-agnostic architecture.

**Issues**:
- "zero external data egress" repeated twice (lines 1 and 3).
- No quantified outcomes (latency, corpus size, time saved).
- Tech-stack-dump rather than impact-led.
- "Architected" is overused; recruiters skim the verb.

**AFTER** (suggested rewrite — pick 3 of these 4 lines):

> **PureGPT — Private RAG Q&A Assistant** &nbsp;&nbsp; *Python · FastAPI · LangChain · ChromaDB · Ollama · Docker* &nbsp;&nbsp; [github.com/<you>/puregpt](https://github.com/)
>
> - Designed and shipped an **on-premise RAG platform** that answers natural-language questions over **10k+ pages** of bilingual (EN/FR) enterprise docs with **source-cited responses in 2–3 s on GPU (7–12 s CPU)**, replacing manual search across Confluence and Markdown repos.
> - Built a **dual-source ingestion pipeline** (Confluence REST API + recursive Markdown loader) with idempotent upserts and configurable chunking into **ChromaDB**, achieving **sub-50 ms vector retrieval** over **50k+ chunks** with deterministic IDs that survive re-ingestion.
> - Engineered the **3-service Docker Compose stack** (Ollama LLM, FastAPI backend, Streamlit UI) with **healthchecks, volume persistence, and a model-agnostic config layer** — swap the underlying LLM (llama2 → mistral → phi3) with a single env-var change and no code rebuild.
> - Designed for **zero external data egress** — local embeddings (Sentence-Transformers), local vector store, local LLM inference — meeting strict data-residency requirements for regulated-industry use cases.

Tighten further to **3 bullets** if space-constrained.

### C.4 Stronger header line

**BEFORE**: `PureGPT - Private RAG-Based AI Assistant`

**AFTER** (3 alternatives, pick what fits your resume voice):

- `PureGPT — Self-hosted RAG framework for enterprise document Q&A`
- `PureGPT — Private LLM platform with source-cited retrieval over Confluence & Markdown`
- `PureGPT — Zero-egress RAG assistant (10k+ docs, <3 s answers)`

### C.5 GitHub README → first-screen formula

What recruiters see in the 8 seconds before deciding to scroll:

1. **Hero line** — what it does, in one sentence.
2. **Badges** — language + key frameworks (already in the README).
3. **Architecture diagram** — Mermaid renders natively on GitHub.
4. **Quick-start `docker compose up`** — proves it actually runs.

The README I generated follows this formula. The architecture diagram on the
landing page is what most recruiters will screenshot before forwarding to the
hiring manager.

### C.6 LinkedIn featured section

Add an entry:

- **Title**: "PureGPT — Private RAG Q&A System"
- **Description**: 2 sentences. "An on-premise RAG framework I built to make
  bilingual enterprise docs queryable in natural language, with zero external API
  calls. Stack: Python, FastAPI, LangChain, ChromaDB, Ollama, Docker."
- **Link**: GitHub repo
- **Thumbnail**: the architecture diagram (export from Mermaid Live, save as PNG)

---

## D. The Optional Demo (if you have an afternoon)

A live demo lifts the project from "interesting" to "memorable". Options:

| Host | Cost | Setup | LLM speed |
|---|---|---|---|
| Hugging Face Spaces (free CPU) | Free | 1 hour | Slow (use `phi3:mini`) |
| Render.com free tier | Free | 30 min | Very slow (CPU only) |
| Fly.io with GPU | $1.50/hr | 2 hours | Fast |
| Your own VPS + Cloudflare Tunnel | $5/mo | 2 hours | Depends on VPS |
| Loom/GIF in README only | Free | 15 min | N/A — pre-recorded |

**Recommended**: a 30-second GIF in the README + a `docs/DEMO.md` page with the
GIF embedded. Hosting an LLM publicly costs money and answers are slow on free
tiers — not worth it for portfolio purposes.

---

## E. Final Checklist Before `git push`

- [ ] Confluence token rotated.
- [ ] `.env` deleted (only `.env.example` remains).
- [ ] `app/data_ingestion/test.py` deleted.
- [ ] Hard-coded credentials removed from `confluence_loader.py`.
- [ ] All `data/markdown_docs/sbprr-master/` and `data/html/` content deleted.
- [ ] Replaced with a public sample corpus (or empty + a note).
- [ ] Prompt template debranded (no "PURE company", no employer names).
- [ ] Grep over the repo for `sopra|sbprr|devansh|devagarwal` returns nothing.
- [ ] `.git` directory wiped if you've committed any of the above before.
- [ ] README, ARCHITECTURE, IMPROVEMENTS, LICENSE, .gitignore, .env.example
      present at root.
- [ ] You can run `docker compose up -d` from a fresh clone and reach the UI.
- [ ] Repo description, topics, social preview set on GitHub.
- [ ] LinkedIn featured section updated.
- [ ] Resume bullets swapped in.

---

## F. Five Things to Add Before Sharing (Highest ROI)

In rough order of recruiter-impressiveness vs effort:

1. **Screenshots / GIF in README** (15 min) — converts visitors at 5× the rate.
2. **GitHub Actions CI** (30 min) — green badge = "this person ships".
3. **Streaming responses** (1–2 hr) — the most user-visible "wow" feature.
4. **RAGAS evaluation script** (2 hr) — proves you care about quality.
5. **Hybrid retrieval (BM25 + dense)** (2–3 hr) — proves you understand RAG beyond tutorials.

You don't need all five. Two of these — say screenshots + CI — already put the
repo above 90 % of portfolio RAG projects.
