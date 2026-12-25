"""ViTMatte-S -> ONNX with a fixed square tile.  export_vitmatte.py tile frame.png

Input `image` 1x4xTxT: RGB in -1..1 plus the trimap (0 background, 0.5 unsure, 1 presenter). Output `alpha` 1x1xTxT."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "src"), str(Path(__file__).resolve().parent)]
from export_common import diff, low_priority, ops, optimise, to_fp16

FOLDER = Path(__file__).resolve().parents[1] / "models/vitmatte_s"


def relative_positions(attn, queries, rel_pos_h, rel_pos_w, q_size, k_size):
    """Same as the library function, with matmul instead of einsum (einsum has no DirectML kernel for this shape)."""
    from transformers.models.vitdet import modeling_vitdet as v
    qh, qw = q_size
    rh = v.get_rel_pos(qh, k_size[0], rel_pos_h)                         # qh, kh, C
    rw = v.get_rel_pos(qw, k_size[1], rel_pos_w)                         # qw, kw, C
    b, _, c = queries.shape
    q = queries.reshape(b, qh, qw, c)
    lh = torch.matmul(q, rh.transpose(1, 2))                             # b, qh, qw, kh
    lw = torch.matmul(q.transpose(1, 2), rw.transpose(1, 2)).transpose(1, 2)   # b, qh, qw, kw
    a = attn.view(b, qh, qw, k_size[0], k_size[1]) + lh[..., None] + lw[..., None, :]
    return a.view(b, qh * qw, k_size[0] * k_size[1])


class Wrap(torch.nn.Module):
    def __init__(self, net):
        super().__init__()
        self.net = net

    def forward(self, image):
        return self.net(image).alphas


def main():
    low_priority()
    torch.set_num_threads(8)
    from transformers import VitMatteForImageMatting
    from transformers.models.vitdet import modeling_vitdet as v
    t = int(sys.argv[1])
    net = Wrap(VitMatteForImageMatting.from_pretrained(FOLDER, local_files_only=True)).eval()
    frame = cv2.cvtColor(cv2.imread(sys.argv[2]), cv2.COLOR_BGR2RGB)
    x0, y0 = (int(n) for n in sys.argv[3].split(",")) if len(sys.argv) > 3 else (0, 0)
    crop = frame[y0:y0 + t, x0:x0 + t].astype(np.float32) / 127.5 - 1
    tri = np.zeros((t, t), np.float32)                                    # plausible trimap for the numeric comparison
    tri[:, t // 3:] = 0.5
    tri[:, 2 * t // 3:] = 1
    x = torch.from_numpy(np.concatenate([crop.transpose(2, 0, 1), tri[None]])[None])
    stem = FOLDER / f"vitmatte_s_{t}"
    with torch.inference_mode():
        s = time.time()
        ref = net(x).numpy()
        print(f"torch original {time.time() - s:.1f}s")
        np.savez_compressed(str(stem) + "_torch_ref.npz", image=x.numpy(), alpha=ref)
        v.add_decomposed_relative_positions = relative_positions
        v.get_rel_pos = getattr(v.get_rel_pos, "__wrapped__", v.get_rel_pos)
        print("rewritten vs original:", diff(net(x).numpy(), ref))
    raw, fp32, fp16 = (Path(str(stem) + s) for s in ("_raw.onnx", "_fp32.onnx", "_fp16.onnx"))
    torch.onnx.export(net, (x,), str(raw), input_names=["image"], output_names=["alpha"], opset_version=18,
                      dynamo=True, external_data=False)
    optimise(raw, fp32)
    to_fp16(fp32, fp16)
    raw.unlink()
    print(ops(fp32))
    print({p.name: f"{p.stat().st_size / 1e6:.0f} MB" for p in (fp32, fp16)})


if __name__ == "__main__":
    main()
