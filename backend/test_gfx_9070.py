import os
os.environ["TORCH_BLAS_PREFER_HIPBLASLT"] = "0"

import torch

# Try to select RX 9070 XT specifically
device_count = torch.cuda.device_count()
print("Device count:", device_count)
for i in range(device_count):
    name = torch.cuda.get_device_name(i)
    print("  %d: %s" % (i, name))
    if "9070" in name.lower():
        print("    ^ RX 9070 XT found at index %d" % i)
        torch.cuda.set_device(i)
        print("    ^ Set as active device")
        break

# Try with the RX 9070 XT
try:
    x = torch.randn(3, 3).cuda()
    y = torch.randn(3, 3).cuda()
    z = x @ y
    print("GPU matmul succeeded on RX 9070 XT:", z.shape)
except Exception as e:
    print("GPU matmul failed:", type(e).__name__, str(e))
