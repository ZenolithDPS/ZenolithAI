import subprocess
result = subprocess.run(
    ["wsl", "-d", "Ubuntu", "/home/daeliacyberpunk/.venv-zenolith-train/bin/pip", "list"],
    capture_output=True, text=True, timeout=30000
)
print(result.stdout)
if result.stderr:
    print("STDERR:", result.stderr[:500])
