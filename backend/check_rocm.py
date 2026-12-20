import subprocess
import json

# Check ROCm installation in WSL2
result = subprocess.run(
    ["wsl", "-d", "Ubuntu", "bash", "-c", "ls /opt/rocm* 2>/dev/null; echo '---ROCm---'; ls /opt/amdgpu* 2>/dev/null; echo '---amdgpu---'; /home/daeliacyberpunk/.venv-zenolith-train/bin/python -c \"import torch; print('ROCm:', torch.version.hip); print('CUDA:', torch.version.cuda); print('Devices:', torch.cuda.device_count()); [print(f'  {i}: {torch.cuda.get_device_name(i)}') for i in range(torch.cuda.device_count())]\" 2>&1"],
    capture_output=True, text=True, timeout=30000
)
print("STDOUT:", result.stdout)
print("STDERR:", result.stderr)
