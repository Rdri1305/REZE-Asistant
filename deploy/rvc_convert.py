"""Script auxiliar ejecutado en el entorno Python 3.10 para convertir audio con RVC."""

import sys

import torch

# PyTorch >= 2.6 cambió weights_only=True por defecto, lo que rompe fairseq/hubert_base.pt.
_orig_torch_load = torch.load


def _torch_load_compat(*args, **kwargs):
    kwargs.setdefault("weights_only", False)
    return _orig_torch_load(*args, **kwargs)


torch.load = _torch_load_compat

from rvc_python.infer import RVCInference  # noqa: E402


def main() -> None:
    if len(sys.argv) < 4:
        raise SystemExit("Uso: rvc_convert.py <input_mp3> <output_wav> <model_pth> [index_path]")

    inp, out, model_pth = sys.argv[1], sys.argv[2], sys.argv[3]
    index_pth = sys.argv[4] if len(sys.argv) > 4 else ""

    rvc = RVCInference(device="cpu:0")
    rvc.load_model(model_pth, index_path=index_pth)
    rvc.infer_file(inp, out)


if __name__ == "__main__":
    main()
