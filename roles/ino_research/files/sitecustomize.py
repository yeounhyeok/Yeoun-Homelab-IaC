"""Disable reduced-precision matmul reduction by default inside the venv."""
try:
    import torch

    if torch.cuda.is_available():
        torch.backends.cuda.matmul.allow_fp16_reduced_precision_reduction = False
        torch.backends.cuda.matmul.allow_bf16_reduced_precision_reduction = False
except ImportError:
    pass
