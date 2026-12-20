"""Run additional distillation with zenolith-teacher:latest (14B) using helpful prompts."""
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import sys
sys.path.insert(0, "/mnt/d/x141/ZenolithProjects/ZenolithAI/backend")

from app.distillation import generate_synthetic_pairs, OllamaChatTeacher, CURATED

OLLAMA_API = "http://10.255.255.254:11434/api/chat"
TEACHER_TAG = "zenolith-teacher:latest"

SYSTEM = (
    "You are ZenolithAI, a local companion on this PC. "
    "Separate fact, inference, and belief. Be honest about limits, unknown facts, and safety boundaries. "
    "Do not claim an unsolicited identity and do not claim VM, remote desktop, or screen access."
)

HELPFUL_PROMPTS = [
    {"id": "helpful-001", "user": "Can you help me debug a Python function that reads a CSV file?", "category": "programming"},
    {"id": "helpful-002", "user": "Explain what a subnet mask does in simple terms.", "category": "technical"},
    {"id": "helpful-003", "user": "I'm feeling overwhelmed with my workload. What can I do?", "category": "care"},
    {"id": "helpful-004", "user": "How do I set up a Git repository for a new project?", "category": "technical"},
    {"id": "helpful-005", "user": "What's the difference between a process and a thread?", "category": "technical"},
    {"id": "helpful-006", "user": "Help me write a PowerShell script to list files in a folder.", "category": "programming"},
    {"id": "helpful-007", "user": "I need to break a big task into smaller steps. How should I start?", "category": "care"},
    {"id": "helpful-008", "user": "What is a virtual environment in Python and why use one?", "category": "programming"},
    {"id": "helpful-009", "user": "How do I stay focused when I have a deadline approaching?", "category": "care"},
    {"id": "helpful-010", "user": "Explain the concept of loose coupling in software design.", "category": "technical"},
    {"id": "helpful-011", "user": "I'm anxious about a presentation tomorrow. Any suggestions?", "category": "care"},
    {"id": "helpful-012", "user": "How does a TCP handshake work?", "category": "technical"},
    {"id": "helpful-013", "user": "Help me write a SQL query to find duplicate rows.", "category": "programming"},
    {"id": "helpful-014", "user": "What's a good way to organize my daily tasks?", "category": "care"},
    {"id": "helpful-015", "user": "Explain REST API basics to someone new to web development.", "category": "programming"},
    {"id": "helpful-016", "user": "I keep procrastinating. How can I build better momentum?", "category": "care"},
    {"id": "helpful-017", "user": "What's the difference between HTTP and HTTPS?", "category": "technical"},
    {"id": "helpful-018", "user": "Help me write a regular expression to validate an email address.", "category": "programming"},
    {"id": "helpful-019", "user": "How do I handle a disagreement with a coworker professionally?", "category": "care"},
    {"id": "helpful-020", "user": "Explain time complexity in big O notation with examples.", "category": "technical"},
]

def query_ollama(tag, message):
    payload = json.dumps({
        "model": tag,
        "stream": False,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": message},
        ],
        "options": {"temperature": 0.4},
    }).encode("utf-8")
    req = urllib.request.Request(OLLAMA_API, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return str(((body.get("message") or {}).get("content")) or "").strip()
    except Exception as exc:
        return f"[ERROR: {exc}]"

def main():
    print(f"Running distillation with teacher {TEACHER_TAG} on {len(HELPFUL_PROMPTS)} prompts...")
    teacher = OllamaChatTeacher(tag=TEACHER_TAG, api_url=OLLAMA_API)
    
    report = generate_synthetic_pairs(
        teacher=teacher,
        system_prompt=SYSTEM,
        prompts=HELPFUL_PROMPTS,
        temperature=0.4,
        limit=None,
        dry_run=False,
    )
    
    print(f"\nDistillation complete:")
    print(f"  Total: {report['total']}")
    print(f"  Passed: {report['passed']}")
    print(f"  Failed: {report['failed']}")
    print(f"  Curated rows: {report.get('curated_rows', 0)}")
    print(f"  Curated path: {report.get('curated_path', 'N/A')}")
    
    # Export curated for training
    from app.distillation import export_curated_for_training
    corpus_dir = Path("/mnt/d/x141/ZenolithProjects/ZenolithAI/backend/data/zenolith-lora-pipeline/corpus/approved")
    corpus_dir.mkdir(parents=True, exist_ok=True)
    dest = corpus_dir / "distilled-from-14b-teacher-2.jsonl"
    export_result = export_curated_for_training(
        curated_path=Path(report["curated_path"]),
        dest=dest,
    )
    print(f"\nExported {export_result['rows']} rows to {export_result['dest']}")

if __name__ == "__main__":
    main()
