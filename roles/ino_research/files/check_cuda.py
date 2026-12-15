"""Small deterministic CUDA correctness check, not a training benchmark."""
import platform
import sys

import torch
import torchvision

if sys.version_info[:2] != (3, 12) or torch.version.cuda != '12.8' or not torch.cuda.is_available():
    sys.exit('Unexpected Python/CUDA build or no CUDA device')
print('Python', platform.python_version(), 'torch', torch.__version__, 'torchvision', torchvision.__version__,
      'CUDA', torch.version.cuda, torch.cuda.get_device_name(0), torch.cuda.get_device_capability(0))
if not torch.cuda.is_bf16_supported(including_emulation=False):
    sys.exit('No native BF16 support')
torch.manual_seed(123)
a, b = torch.randint(-1, 2, (2, 256, 256)).float()
expected = a @ b
for dtype in (torch.float32, torch.float16, torch.bfloat16):
    x = a.to('cuda', dtype).requires_grad_()
    y = b.to('cuda', dtype)
    result = x @ y
    result.sum().backward()
    torch.cuda.synchronize()
    torch.testing.assert_close(result.detach().float().cpu(), expected, atol=0, rtol=0)
    torch.testing.assert_close(x.grad.float().cpu(), torch.ones_like(a) @ b.T, atol=0, rtol=0)
    print(dtype, '256x256 matmul + backward: exact CPU match')
