# How to Use ResearchPilot & Prompting Guide

ResearchPilot is built to answer questions strictly from documents you upload, pair every claim with verifiable source quotes, and abstain honestly when the uploaded files lack supporting evidence.

---

## 1. Step-by-Step Usage Workflow

### Step 1: Sign In and Open a Workspace
1. Open the app (`/login`) and either **Sign In** or **Create Account** (passwords must be **8–72 characters**).
2. Your session is stored in an `HttpOnly` cookie (`rp_access_token`).
3. On the **Workspaces Dashboard** (`/dashboard`), open an existing workspace or create a new one. Documents, embeddings, and chat threads are isolated per workspace.

### Step 2: Upload Documents (`.pdf`, `.txt`, `.md`)
1. Click **Upload Document** (top right) or **+ Upload** in the **CORPUS DOCUMENTS** sidebar to open **Ingest Research Document**.
2. Drag and drop or select a file:
   - **Supported formats**: `.pdf`, `.txt`, `.md`
   - **Limits**: Up to **20 MB** per file and **250 pages** per PDF
   - **PDF requirement**: Native text-selectable PDFs (scanned image-only PDFs with no embedded text layer are rejected with `EMPTY_OR_SCANNED_DOCUMENT`)
   - **Deduplication**: Uploading an identical file (matching SHA-256 hash) inside the same workspace is automatically prevented
3. Watch the status chip transition from `Queued` / `Processing` to **`Ready`** (the UI polls automatically every 2.5 seconds). If processing fails, click the retry icon or delete and re-upload.

### Step 3: Select Active Context & Sessions
- Check specific files in **CORPUS DOCUMENTS** or toggle **Select All Ready** to control which files are searched.
- Look at the **Active Context** bar above the chat box:
  - Selected filenames appear as blue pills.
  - Deselecting all files searches across **all ready workspace documents**.
- Use **+ New** under **SESSIONS** in the bottom-left sidebar to keep separate conversations per topic or paper.

### Step 4: Ask Questions & Inspect Citations
1. Type your prompt and press `Enter` (`Shift+Enter` inserts a new line). Answers stream live, and **Stop** cancels generation mid-stream.
2. Below the answer, check the model badge (for example, `mock-grounded-v1` in `$0` local/offline mode, or `gpt-4o-mini` / `gemini-2.5-flash` when a live LLM is configured), latency, and token usage.
3. Click any pill under **Grounding Citations** to open the **Citation Inspector** drawer on the right:
   - **Source Document** & **Page** number
   - **Valid Context Passage**: confirms the chunk belongs to an authorized workspace document passed to the answer generator
   - **Verbatim Quote Support**: confirms the quoted excerpt matches extracted document text
   - **Exact Supporting Excerpt**: displays the grounded passage directly

---

## 2. Recommended Prompts by Task

### A. Summarize an Entire Uploaded Document
Use these right after a document becomes **`Ready`**:
```text
Summarize it
```
```text
What is this PDF about?
```
```text
Give me the key takeaways in 5 bullet points
```
```text
Provide a brief overview of these uploaded documents
```
*How it works*: General overview commands sample representative sections evenly across the beginning, middle, and end of your selected document(s) and return bulleted, cited excerpts without requiring exact keyword guesses.

---

### B. Focused Topic or Section Summaries
Narrow a summary to a specific theme or section present in the file:
```text
Summarize the methodology and experimental setup
```
```text
Give the main highlights on the schedule and speaker lineup
```
```text
Summarize the findings regarding Compaction and Write Amplification
```

---

### C. Specific Factual & Parameter Questions
Best results come from naming the concrete subject, entity, or section terms used in the file:
```text
What is the date, venue, and registration fee mentioned in this document?
```
```text
What hyperparameter controls recall versus latency during query time, and what range is recommended?
```
```text
Explain the three conditions under which a candidate exits the candidate state in Section 3.
```
```text
List the sequence of steps from initial write arrival to SSTable flush on disk.
```

---

### D. Comparing Multiple Documents
Select **2 or more `Ready` documents** in the sidebar first, then ask:
```text
Compare how the two uploaded documents handle durability and recovery after a crash.
```
```text
Contrast the memory overhead vs query latency trade-offs across the selected papers.
```
```text
What are the key differences between Size-Tiered Compaction and Leveled Compaction according to the documents?
```

---

### E. Verifying Honest Abstention (Out-of-Scope Test)
To test hallucination defense, ask a question that is not covered by your files—even if it mixes in real words from your document:
```text
What was Google's stock price on the day this document was published?
```
Expected result:
> *"I do not have sufficient evidence from the provided documents to answer this question."* (with 0 citations)

---

## 3. Prompting Tips: Free Offline Mode vs Live LLM Mode

| Setting | Model Shown | How It Answers | Best Prompting Strategy |
| :--- | :--- | :--- | :--- |
| **`LLM_PROVIDER=mock`** *(default `$0` mode)* | `mock-grounded-v1` | **Extractive grounded mode**: returns bulleted overviews for summary commands and verbatim IDF-ranked sentences for factual queries. | Use clear summary commands (`"Summarize it"`, `"What is this PDF about?"`) or include **keywords/terms that actually appear in the text**. If >35% of your question's unique content words are absent (e.g., asking with different synonyms like `"Calcutta"` vs `"Kolkata"` or `"lodging"` vs `"accommodation"`), the abstention guard refuses rather than guessing. |
| **`LLM_PROVIDER=gemini`** *(free AI Studio tier)* or **`openai`** / **Ollama** | e.g. `gemini-2.5-flash`, `llama3.2`, `gpt-4o-mini` | **Generative synthesis**: paraphrases, explains across synonyms, formats tables/prose, and cites chunk UUIDs in structured JSON. | Natural conversational prompts (`"Rewrite section 2 in plain English for a beginner"`, `"Why did X happen?"`) work directly across synonyms and subtle wording. |

### Switching to a Free Generative LLM Locally (Optional)
Update `.env` and restart the FastAPI backend:

- **Option 1 — Local Ollama (`$0`, runs locally)**:
  ```env
  LLM_PROVIDER=openai
  LLM_BASE_URL=http://localhost:11434/v1
  LLM_API_KEY=ollama
  LLM_MODEL=llama3.2
  ```
- **Option 2 — Google Gemini API**:
  ```env
  LLM_PROVIDER=gemini
  LLM_MODEL=gemini-2.5-flash
  LLM_API_KEY=your-gemini-api-key
  ```

---

## 4. Quick Troubleshooting

| Symptom | Likely Cause & Fix |
| :--- | :--- |
| **"I do not have sufficient evidence..."** on a factual query | 1. Confirm the document is **`Ready`** and selected in **Active Context**.<br>2. In `mock-grounded-v1` mode, rephrase using **words present inside the document** (or use `"Summarize it"` first to scan key terms).<br>3. If using the live `$0` Vercel deployment after a cold start or redeploy, `/tmp` storage may have reset—re-upload the file. |
| **Upload fails immediately** | Check extension (`.pdf`, `.txt`, `.md`), size (`<= 20 MB`), or PDF header (`%PDF`). |
| **Document enters `Failed` (`EMPTY_OR_SCANNED_DOCUMENT`)** | The PDF is image-only without selectable OCR text, or exceeds `250` pages. Export a text-layer PDF or `.txt`/`.md` version. |
| **HTTP `429` (`RATE_LIMIT_EXCEEDED`)** | Default limits allow `120` requests/min across API routes and `20` requests/min on `/login` & `/register`. Wait 60 seconds (`Retry-After: 60`). |
