import os
os.environ["TORCH_BLAS_PREFER_HIPBLASLT"] = "0"
os.environ["HSA_OVERRIDE_GFX_VERSION"] = "10.3.0"

import torch
print("torch:", torch.__version__)
print("HIP:", torch.version.hip)
print("CUDA available:", torch.cuda.is_available())
print("Device count:", torch.cuda.device_count())
for i in range(torch.cuda.device_count()):
    print(f"  {i}: {torch.cuda.get_device_name(i)}")

# Test a simple operation
try:
    x = torch.randn(3, 3).cuda()
    y = torch.randn(3, 3).cuda()
    z = x @ y
    print("GPU matmul succeeded:", z.shape)
except Exception as e:
    print("GPU matmul failed:", type(e).__name__, e)
