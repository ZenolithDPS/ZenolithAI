import sys
print("Python:", sys.version)
try:
    import torch
    print("torch:", torch.__version__)
except ImportError as e:
    print("torch: NOT INSTALLED -", e)
try:
    import transformers
    print("transformers:", transformers.__version__)
except ImportError as e:
    print("transformers: NOT INSTALLED -", e)
try:
    import peft
    print("peft:", peft.__version__)
except ImportError as e:
    print("peft: NOT INSTALLED -", e)
try:
    import trl
    print("trl:", trl.__version__)
except ImportError as e:
    print("trl: NOT INSTALLED -", e)
try:
    import unsloth
    print("unsloth:", unsloth.__version__)
except ImportError as e:
    print("unsloth: NOT INSTALLED -", e)
