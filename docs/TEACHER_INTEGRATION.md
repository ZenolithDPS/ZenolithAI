# ZenolithAI — Teacher Model Integration (Step 2)

## Designated Teacher Model

`hf.co/AI-conn/Huihui-Qwen3.8-27B-abliterated-GGUF:Q4_K_M`

## Verified Artifact

| Check | Result |
|-------|--------|
| Ollama manifest directory | `C:\Users\DaeliaCyberPunk\.ollama\models\manifests\hf.co\AI-conn\Huihui-Qwen3.8-27B-abliterated-GGUF\` |
| Q4_K_M manifest file | Present (872 bytes) |
| GGUF layer blob | `sha256:0c7cfe3060493485bb9a6a51195897b0c1d347a49929206adb9a52170183ea03` |
| Blob path | `C:\Users\DaeliaCyberPunk\.ollama\models\blobs\sha256-0c7cfe3060493485bb9a6a51195897b0c1d347a49929206adb9a52170183ea03` |
| Blob size | 16,551,316,384 bytes (~16.5 GB) |
| SHA-256 digest | **Verified** — matches manifest exactly |
| GGUF version | 3 |
| Tensor count | 866 |
| KV count | 50 |

## GGUF Metadata

| Field | Value |
|-------|-------|
| Architecture | qwen35 |
| Model name | Qwen3.8-27B |
| Size label | 27B |
| File type | 15 (Q4_K_M) |
| Quantization version | 2 |
| License | Apache 2.0 |
| Quantized by | Unsloth |
| Base model | Qwen3.8 27B (https://huggingface.co/Qwen/Qwen3.8-27B) |
| Block count | 65 layers |
| Embedding length | 5,120 |
| FFN length | 17,408 |
| Attention heads | 24 |
| KV heads | 4 |
| Head / value dim | 256 |
| Context length | 262,144 tokens |
| RoPE dim count | 64 |
| RoPE freq base | 10,000,000 |
| Full attention interval | 4 |
| MTP layers | 1 |
| Vocab size | 248,320 |
| Tokenizer | BPE (gpt2 model type) |
| BOS token | 248044 |
| EOS token | 248046 |
| Pad token | 248055 |
| Chat template | Qwen3 style (`<<|` / `｟` / `｠`) |
| Sampling temp | 1.0 |
| Sampling top_k | 20 |
| Sampling top_p | 0.95 |

## Native Inference Backend

**Selected:** `llama-cpp-python` (Python bindings for llama.cpp)

- Version installed: 0.3.38
- Backend: CPU-only for this phase (ROCm/AMD GPU build requires compiling from source with `LLAMA_HIPBLAS=1`)
- Model loads successfully on CPU with 93.6 GB system RAM
- Inference tested end-to-end: correct, coherent responses

### Why llama.cpp

- Native GGUF support (no conversion needed)
- CPU and GPU (CUDA/ROCm/Metal) backends available
- Actively maintained, widely used
- Python bindings available via pip
- No Ollama dependency required

### ROCm GPU support (future)

To run the teacher on the RX 9070 XT (16 GB VRAM), rebuild `llama-cpp-python` with ROCm:

```bash
# In WSL2 with ROCm 10.4
CMAKE_ARGS="-DLLAMA_HIPBLAS=1" pip install llama-cpp-python --force-reinstall --no-cache-dir
```

Q4_K_M 27B ≈ 16.5 GB weights — borderline for 16 GB VRAM. CPU/RAM offload (93.6 GB available) may be necessary.

## Teacher Inference Module

**File:** `backend/app/teacher_inference.py`

### Class: `TeacherInference`

```python
from app.teacher_inference import TeacherInference, TeacherConfig

# Default config (reads from environment variables)
t = TeacherInference()

# Check availability without loading
status = t.is_available()
# {
#   "backend_available": True,
#   "model_file_available": True,
#   "model_loaded": False,
#   "load_error": None,
#   "config": {...}
# }

# Load the model
ok = t.load()

# Generate
result = t.generate("What is 2 + 2?", max_tokens=50, temperature=0.0)
# {
#   "text": "2 + 2 = 4.",
#   "success": True,
#   "error": None,
#   "usage": {"prompt_tokens": 7, "completion_tokens": 10, "total_tokens": 17}
# }

# Unload to free memory
t.unload()
```

### Singleton convenience functions

```python
from app.teacher_inference import get_teacher, teacher_available, teacher_generate

status = teacher_available()
result = teacher_generate("Explain quantum computing.", max_tokens=200)
```

### Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `ZENOLITH_TEACHER_MODEL_PATH` | Ollama blob path | Path to the GGUF file |
| `ZENOLITH_TEACHER_CTX_LEN` | 8192 | Context length for inference |
| `ZENOLITH_TEACHER_TEMP` | 0.7 | Sampling temperature |
| `ZENOLITH_TEACHER_N_GPU_LAYERS` | 0 | GPU layers (0 = CPU, -1 = all) |
| `ZENOLITH_TEACHER_N_BATCH` | 512 | Batch size |
| `ZENOLITH_TEACHER_N_THREADS` | 8 | CPU threads |
| `ZENOLITH_TEACHER_SEED` | -1 | Random seed (-1 = random) |
| `ZENOLITH_TEACHER_MAX_TOKENS` | 512 | Max tokens per generation |
| `ZENOLITH_TEACHER_TOP_P` | 0.95 | Top-p sampling |
| `ZENOLITH_TEACHER_TOP_K` | 20 | Top-k sampling |
| `ZENOLITH_TEACHER_REPEAT_PENALTY` | 1.0 | Repeat penalty |

### Availability check

```python
from app.teacher_inference import teacher_available

status = teacher_available()
# Returns: {"backend_available": bool, "model_file_available": bool,
#           "model_loaded": bool, "load_error": str|None, "config": dict}
```

## Preservation Rules (Respected)

- No existing `backend/app/` modules were modified.
- No existing checkpoints, datasets, or databases were touched.
- Ollama is **not** a runtime dependency (the GGUF blob is read directly).
- Teacher inference is strictly separate from student inference (port 8788).
- No training, distillation, or weight modification is performed in this phase.

## Test File

**File:** `backend/tests/test_teacher_inference.py`

7 tests covering: config defaults, backend availability, model file presence,
availability status structure, error handling when not loaded, unload idempotency,
and singleton behavior.

## Phase 3: Teacher API Integration

### Teacher Service

**File:** `backend/app/teacher_service.py`

Thread-safe wrapper around `TeacherInference` with:

- Single managed instance (singleton via `get_teacher_service()`)
- Concurrency protection (threading lock for load/unload)
- Inference counter to prevent unload during active generation
- Auto-load on `generate()` when model not yet loaded
- Idempotent duplicate `load()`
- No internal filesystem paths exposed in responses

```python
from app.teacher_service import get_teacher_service

service = get_teacher_service()

# Check availability
status = service.status()

# Load the model
result = service.load()

# Generate
result = service.generate("What is 2+2?", temperature=0.5, max_tokens=64)

# Unload
result = service.unload()
```

### FastAPI Endpoints

All endpoints require the existing Bearer token authentication (same as all `/api/*` routes). The teacher is optional — endpoints work whether or not the model is loaded.

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/teacher/status` | GET | Teacher availability, config, load error |
| `/api/teacher/load` | POST | Load the teacher model (idempotent) |
| `/api/teacher/generate` | POST | Generate a completion from the teacher |
| `/api/teacher/unload` | POST | Unload the teacher model (refused during inference) |

#### GET /api/teacher/status

**Response:**
```json
{
  "backend_available": true,
  "model_file_available": true,
  "model_loaded": false,
  "load_error": null,
  "model_identifier": "C:\\Users\\...\\blobs\\sha256-0c7cfe...",
  "config": {
    "ctx_len": 8192,
    "n_gpu_layers": 0,
    "n_threads": 8,
    "temperature": 0.7
  },
  "inference_in_progress": false
}
```

#### POST /api/teacher/load

**Request:** (no body required)

**Response:**
```json
{
  "success": true,
  "loaded": true,
  "error": null,
  "message": "teacher model loaded successfully"
}
```

#### POST /api/teacher/generate

**Request:**
```json
{
  "prompt": "What is 2 + 2?",
  "system": "You are a helpful teacher.",
  "temperature": 0.5,
  "top_p": 0.95,
  "top_k": 20,
  "max_tokens": 128
}
```

**Response:**
```json
{
  "text": "2 + 2 = 4.",
  "success": true,
  "error": null,
  "usage": {
    "prompt_tokens": 7,
    "completion_tokens": 10,
    "total_tokens": 17
  }
}
```

#### POST /api/teacher/unload

**Response:**
```json
{
  "success": true,
  "loaded": false,
  "error": null,
  "message": "teacher model unloaded"
}
```

### Lifecycle Behavior

- **Startup:** Teacher is NOT auto-loaded. Application starts successfully even if the teacher backend or model file is unavailable.
- **Shutdown:** Call `POST /api/teacher/unload` to release the 16.5 GB model from memory.
- **Optional:** The student inference path (port 8788) works independently of the teacher.
- **Concurrent safety:** Load/unload are mutex-protected. Unload is refused while inference is in progress.
- **No secrets:** Internal model file paths appear only in `/api/teacher/status` (localhost-only, authenticated).

### Security Considerations

- All teacher endpoints are behind the existing token middleware (`TokenMiddleware`).
- Localhost-only access (127.0.0.1, ::1, localhost, testclient).
- No API keys, credentials, or secrets are stored in teacher modules.
- Internal filesystem paths are not returned in generate responses.

### Preservation Rules (Respected)

- No existing `backend/app/` modules were modified except `main.py` (additive: 4 new routes + imports + Pydantic models).
- No existing checkpoints, datasets, or databases were touched.
- Ollama is **not** a runtime dependency (the GGUF blob is read directly).
- Teacher inference is strictly separate from student inference (port 8788).
- No training, distillation, or weight modification is performed.
- Existing 46 pre-existing test failures are unchanged (zero regressions).

### Test Files

- `backend/tests/test_teacher_service.py` — 22 mocked unit tests (service lifecycle, concurrency, errors)
- `backend/tests/test_teacher_api.py` — 14 API integration tests (endpoints, auth, validation)
- `backend/tests/test_teacher_inference.py` — 8 tests (inference module, Step 2)

Total: 42 teacher-related tests, all passing.

## Next Steps (Step 4: Knowledge Extraction)

- Create `knowledge_corpus/` directory with subject-organized JSONL/Parquet datasets
- Implement teacher → educational examples generation pipeline
- Add duplicate detection, provenance tracking, quality scoring, subject classification
- Build reusable ingestion pipeline

