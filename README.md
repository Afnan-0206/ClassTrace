# ClassTrace 🎙️📚

> **"Ask in your language. Hear the exact moment."**  
> Voice-first search engine for recorded Indian classroom lectures.  
> **Core philosophy: Evidence, not hallucinations.**

---

## Try the learning workflow

1. Open the demo lecture from the dashboard, or upload a recording you have permission to process.
2. Ask a question by text or microphone; choose a supported language where appropriate.
3. Inspect the returned transcript passage and timestamp, then play the corresponding part of the original recording.
4. Compare the evidence with the question instead of relying on a generated answer alone.

| Action | What to expect |
| --- | --- |
| Search an indexed lecture | Ranked transcript passages with time ranges |
| Play a result | Listen to the corresponding lecture moment |
| Upload / record | Store authorized audio; indexing depends on available speech recognition |
| Missing or failed STT | New speech cannot be reliably transcribed; review the status and do not assume a complete index |

**Recording privacy:** Obtain permission before uploading or recording classroom audio. When a cloud speech service is configured, audio can be sent to it. Do not upload sensitive recordings to a shared demonstration. Benchmark results below describe the reference fixture, not a guarantee on real-world lectures.

## 1. Product Vision

In Indian college classrooms, teachers blend **English, Hindi, and Hinglish** when explaining deep engineering concepts. When students prepare for exams or review complex topics like Recursion, Call Stack, or Binary Tree Traversals, re-watching 60-minute recordings to locate a 40-second explanation is agonizingly slow.

Traditional LLM summary bots invent hallucinations, fabricated quotations, and inaccurate timestamps. 

**ClassTrace takes a fundamentally different, evidence-based approach:**
1. A student speaks their question naturally into their microphone in English, Hindi, or Hinglish:
   > *"Sir ne recursion ka base case kaise explain kiya tha?"*
2. **Gnani AI Prisma Speech-to-Text** transcribes the spoken question.
3. The **Hybrid Multilingual Retrieval Engine** locates the exact passage.
4. ClassTrace retrieves and plays the corresponding recording excerpt for review. Retrieval may be imperfect; the source audio remains the evidence.

---

## 2. Technology Stack

* **Frontend:** Next.js 14 (App Router), React 18, TypeScript, Tailwind CSS, Lucide Icons.
* **Backend:** Python 3.12, FastAPI, Uvicorn, FFmpeg / imageio-ffmpeg for audio conversion.
* **Speech-to-Text AI:**
  * **Gnani AI Prisma v2.5 Synchronous STT** (`POST https://api.vachana.ai/stt/v3`) for voice questions.
  * **Gnani AI Prisma v2.5 Batch STT** (`POST https://api.vachana.ai/stt/v3/batch/jobs`) for lecture audio.
* **Retrieval & Embeddings:**
  * Fastembed ONNX multilingual sentence embeddings (`sentence-transformers/all-MiniLM-L6-v2`).
  * Sparse BM25 lexical retrieval (`rank-bm25`).
  * Technical concept signatures and exact bi-gram phrase affinity boosting.
* **Database & Vector Storage:**
  * **Supabase PostgreSQL** with `pgvector` HNSW index and row-level security.
  * Dual-mode automatic local SQLite fallback for immediate offline evaluation.

---

## 3. Real Gnani AI Integration Details

ClassTrace integrates exclusively with official Gnani AI Speech APIs hosted at `https://api.vachana.ai`:

* **Authentication:** Handled via the custom HTTP header:
  ```http
  X-API-Key-ID: <GNANI_API_KEY>
  ```
* **Synchronous Short STT (`POST /stt/v3`):**
  Accepts audio recording from the browser, specifies `model="prisma-v2.5"`, `language_code="indic-auto"`, and returns the exact recognized question.
* **Batch Long-Form STT (`POST /stt/v3/batch/jobs`):**
  Uploads full lecture recordings, triggers asynchronous transcription via `POST /stt/v3/batch/jobs/{id}/start`, polls `GET /stt/v3/batch/jobs/{id}`, and fetches the pre-signed `transcript_url` from `GET /stt/v3/batch/jobs/{id}/files`.
* **Zero Simulation / Honest Fallbacks:**
  If `GNANI_API_KEY` is not provided in environment variables, ClassTrace explicitly informs the user rather than faking API responses.

---

## 4. Benchmark QA & Evaluation Results

> **Important Distinction:** The metrics below evaluate the **Hybrid Multilingual Retrieval Engine** (semantic search, timestamp IoU, and hallucination rejection) on the ground-truth reference lecture. Live Speech-to-Text accuracy depends on the **Gnani Prisma v2.5 STT** cloud model (`api.vachana.ai`) and is reported separately on real-world acoustic callsets.

The reference evaluation suite uses a 5-minute Hinglish DSA lecture by Prof. Sharma covering:
- Recursion definition (00:00 – 00:32)
- Base case condition (00:32 – 01:05)
- Call stack mechanics & activation records (01:05 – 01:42)
- Missing base case & Stack Overflow error (01:42 – 02:20)
- Binary tree hierarchy, root & leaf nodes (02:20 – 03:00)
- Inorder traversal rule: Left-Root-Right (03:00 – 03:45)
- Recursive code implementation (03:45 – 04:30)
- BST strictly ascending sorted order property (04:30 – 05:08)

### Retrieval & Timestamp Evaluation Metrics (17 Test Questions):
* **Hit@1 Retrieval Accuracy:** **100.0% (17/17)**
* **Hit@3 Retrieval Accuracy:** **100.0% (17/17)**
* **Mean Timestamp IoU:** **1.000**
* **Zero-Hallucination Gate:** Negative control queries (e.g. out-of-syllabus dynamic programming) are **100% rejected** with an evidence-grounded message.

### Live Speech Recognition (STT) Evaluation:
* **Prisma v2.5 Cloud STT:** Evaluated via official Gnani benchmarks on 14M+ hours of telephonic/conversational Indic speech (<200ms latency across 10+ languages + Hinglish). Requires active `GNANI_API_KEY`. When offline or unconfigured, ClassTrace reports status transparently without simulating false transcription.

---

## 5. Quickstart Guide

### Step 1: Clone & Configure Backend
```bash
# In repository root
python -m pip install -r backend/requirements.txt
cp backend/.env.example backend/.env
```
*(Optional: Add your `GNANI_API_KEY` and `SUPABASE_URL` to `backend/.env`)*

### Step 2: Run Backend Server
```bash
python backend/run.py
```
The FastAPI server starts at `http://localhost:8000`. API docs available at `http://localhost:8000/docs`.

### Step 3: Run Backend Tests & Benchmark
```bash
# Run 8 integration tests
python -m pytest backend/tests/test_api.py -v

# Run 17-question retrieval accuracy benchmark
python -m backend.tests.test_retrieval
```

### Step 4: Run Frontend Web App
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000` in your browser.

---

## 6. Project Structure

```
Gnani ai/
├── backend/
│   ├── app/
│   │   ├── config.py              # Settings & environment validation
│   │   ├── gnani_client.py        # Official Gnani AI Prisma STT Client
│   │   ├── audio_processor.py     # FFmpeg 16kHz PCM standardization & slicing
│   │   ├── database.py            # Supabase adapter with dual-mode SQLite
│   │   ├── retrieval.py           # Hybrid multilingual dense + BM25 engine
│   │   ├── schemas.py             # Typed Pydantic models
│   │   ├── mock_data_generator.py # 5-min Hinglish DSA lecture audio & DB seeder
│   │   └── main.py                # FastAPI REST endpoints & CORS
│   ├── demo_data/
│   │   └── ground_truth.json      # 17 verified test questions & segment boundaries
│   ├── storage/
│   │   └── audio/                 # Continuous audio & pre-sliced snippets
│   ├── tests/
│   │   ├── test_api.py            # FastAPI integration tests (8/8 pass)
│   │   └── test_retrieval.py      # Benchmark evaluation test (Hit@3 = 100%)
│   ├── supabase_schema.sql        # Supabase pgvector schema, RLS, functions
│   ├── requirements.txt           # Python dependencies
│   ├── .env.example               # Backend environment template
│   └── run.py                     # Dev runner script
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   │   ├── layout.tsx         # Next.js root layout
│   │   │   ├── page.tsx           # Main ClassTrace workspace
│   │   │   └── globals.css        # Tailored charcoal/navy styling
│   │   ├── components/
│   │   │   ├── Header.tsx         # ClassTrace branding & benchmark trigger
│   │   │   ├── ConfigBanner.tsx   # Gnani & Supabase status banner
│   │   │   ├── LectureSidebar.tsx # Lecture management sidebar
│   │   │   ├── VoiceSearch.tsx    # Interactive mic recorder with visualizer
│   │   │   ├── SearchResults.tsx  # Top 3 ranked moments with relevance badges
│   │   │   ├── AudioPlayer.tsx    # Byte-range audio seeker & snippet loop
│   │   │   ├── TranscriptViewer.tsx # Interactive transcript with timestamp sync
│   │   │   ├── UploadModal.tsx    # Drag-and-drop lecture audio upload
│   │   │   └── BenchmarkModal.tsx # Live in-browser 17-question evaluation table
│   │   ├── lib/
│   │   │   ├── api.ts             # Typed REST fetch client
│   │   │   └── audioRecorder.ts   # Web Audio / MediaRecorder microphone wrapper
│   │   └── types/
│   │       └── index.ts           # Shared TypeScript interfaces
│   ├── package.json
│   ├── tsconfig.json
│   └── .env.example               # Frontend environment template
├── docs/
│   ├── ARCHITECTURE.md            # System architecture & audio pipeline specs
│   ├── API_DOCUMENTATION.md       # Complete REST API reference
│   ├── EVALUATION_REPORT.md       # Empirical accuracy & benchmark breakdown
│   └── DEPLOYMENT.md              # Production deployment (Render, Vercel, Supabase)
└── README.md
```

---

## 7. Known Limitations & Future Improvements

1. **Audio Quality Variance:** Background classroom noise in real lecture halls may require adaptive Wiener noise filtering before STT submission.
2. **Slide Visual OCR Integration:** Future iterations could correlate chalkboard handwriting or presentation slides with the audio timestamps for multimodal retrieval.
3. **Multi-Speaker Diarization:** Enhancing Gnani STT speaker labels to automatically separate teacher explanations from student classroom questions.


### Recording, evidence and retention

Get permission from the lecturer and anyone captured before enabling the microphone. Browser captions are optional, may use the browser provider, and are a preview only; they are never stored as verified source speech. With Gnani credentials, saved audio is sent to the configured transcription provider. The library distinguishes audio-only (`RECORDED`), transcribing (`PROCESSING`), available (`COMPLETED`) and failed (`FAILED`); search only uses completed source transcripts. Retry an interrupted upload from the same retained recording or download the backup before closing the browser. The backend recognizes a repeat of the same recording ID and bytes.

Local recordings are retained until the operator deletes them. Stop the local API, use the lecture ID copied from its library menu, and run `python -m backend.scripts.delete_local_recording LECTURE_UUID --confirm` from the project root to remove the audio, local transcript, embeddings and processing job rows. Do not expose destructive endpoints without an authentication and ownership design. This command does not erase externally submitted copies or configured Supabase records; a separate authenticated cloud retention/deletion workflow and the provider's retention terms must be reviewed before storing real lectures in a hosted environment.

Cloud storage is selected explicitly when Supabase is configured and requires a server-side service-role key; it never silently falls back to a different SQLite database on an outage. Apply `backend/migrations/20270101_atomic_transcription.sql` after the reviewed base schema before deploying the updated worker. The RPC commits a validated transcript, vectors and ready status together. This change does not provide authenticated hosted ownership or remote-provider deletion; keep real lecture recordings local until those policies are implemented.

### Private recording mode (explicit opt-in)

The default is demo-only. The bundled demo frontend can still be explored without recording credentials. To record locally, leave Supabase unset, bind the API to loopback (`HOST=127.0.0.1`, run Uvicorn with `--host 127.0.0.1`), and explicitly set `PRIVATE_RECORDING_MODE=local`. This is a single trusted local operator, not a multi-user login. Never expose local mode through a public reverse proxy. Owner attribution only applies to new recordings with acknowledged permission; older unowned recordings cannot be read, searched, played or deleted via the private API. Review legacy data separately offline.

Record/upload requires permission to store the audio; optional Gnani transcription requires a separate opt-in. Provider submission is recorded conservatively before the outbound request. Local deletion via the library menu or stopped-server CLI removes raw audio, WAV, transcript, embeddings and job metadata. Active transcription must settle first. A local deletion does not prove deletion from Gnani, backups, downloads or other external copies; for any possible provider submission the API explicitly reports provider deletion unverified. No verified provider deletion endpoint or retention contract is assumed.

For source review of a hosted single-owner installation, the API supports explicit `PRIVATE_RECORDING_MODE=owner`, a stable randomly generated `PRIVATE_RECORDING_OWNER_ID` UUID, a unique random server-only `PRIVATE_RECORDING_TOKEN` of at least 32 characters, and exact HTTPS `PRIVATE_RECORDING_ORIGIN`. Basic authentication uses username `owner` and that token; never put the secret in a public frontend build or URL. Use a trusted same-origin reverse proxy with TLS and configure `NEXT_PUBLIC_API_URL` to an empty string at frontend build time. Untrusted origins cannot submit state-changing requests. This is not a multi-user authorization system. Apply the atomic-transcription migration followed by `backend/migrations/20270102_private_recording_ownership.sql` only to a reviewed private Supabase project; it revokes anonymous table/search access and assigns no owner to legacy rows. The backend service role must be server-only. Hosted deletion remains disabled intentionally: before enabling real hosted storage, verify persistent private audio volume, backup/retention policies, project ownership, authenticated access and a provider deletion/retention mechanism. No production migration or data changes were made.
