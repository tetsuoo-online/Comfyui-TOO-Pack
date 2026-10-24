"""TOO LoRA Merge : fusionne deux LoRAs de même architecture/clés (ex. deux steps d'un même training).

rank = 0 : concaténation exacte (rang = r1 + r2), équivalent à empiler les deux LoRAs.
rank = N : somme des deltas puis réduction au rang N (légère perte possible).
  fast (QR) : QR + SVD d'une petite matrice r x r, exact et très rapide.
  full SVD  : SVD dense de ΔW, mathématiquement identique mais lent.
alpha = rang dans le fichier écrit : à charger avec un seul loader à force 1.0.
"""
import os

import torch
import folder_paths
import comfy.utils
import comfy.model_management as mm
from safetensors.torch import load_file, save_file

PAIRS = [(".lora_down.weight", ".lora_up.weight"), (".lora_A.weight", ".lora_B.weight")]
DTYPES = {"bf16": torch.bfloat16, "fp16": torch.float16, "fp32": torch.float32}


def _modules(sd):
    out = {}
    for k, v in sd.items():
        for ds, us in PAIRS:
            if k.endswith(ds):
                b = k[: -len(ds)]
                if b + us not in sd:
                    raise ValueError(f"Clé manquante : {b + us}")
                alpha = sd.get(b + ".alpha")
                scale = float(alpha) / v.shape[0] if alpha is not None else 1.0
                out[b] = (ds, us, v, sd[b + us], scale)
    return out


def merge_loras(sd_a, sd_b, s1, s2, rank, method, dtype, device, progress=None):
    ma, mb = _modules(sd_a), _modules(sd_b)
    if not ma:
        raise ValueError("Aucune paire lora_down/up ou lora_A/B trouvée (format non géré)")
    if ma.keys() != mb.keys():
        raise ValueError(f"Modules différents : {len(set(ma) ^ set(mb))} modules non communs")
    used = sum(2 + (b + ".alpha" in sd_a) for b in ma)
    res = {}
    for i, (base, (ds, us, d1, u1, c1)) in enumerate(ma.items()):
        _, _, d2, u2, c2 = mb[base]
        d1, u1, d2, u2 = (t.to(device, torch.float32) for t in (d1, u1, d2, u2))
        up = torch.cat([u1 * (s1 * c1), u2 * (s2 * c2)], 1)
        down = torch.cat([d1, d2], 0)
        if rank > 0:
            if down.ndim != 2 or up.ndim != 2:
                raise ValueError(f"{base} : réduction de rang limitée aux couches linéaires (utiliser rank 0)")
            if method == "fast":
                Qu, Ru = torch.linalg.qr(up)
                Qd, Rd = torch.linalg.qr(down.T)
                U, S, Vh = torch.linalg.svd(Ru @ Rd.T, full_matrices=False)
                r = min(rank, S.numel())
                sq = S[:r].sqrt()
                up, down = (Qu @ U[:, :r]) * sq, sq[:, None] * (Vh[:r] @ Qd.T)
            else:
                U, S, Vh = torch.linalg.svd(up @ down, full_matrices=False)
                r = min(rank, S.numel())
                sq = S[:r].sqrt()
                up, down = U[:, :r] * sq, sq[:, None] * Vh[:r]
        res[base + ds] = down.to(dtype).cpu().contiguous()
        res[base + us] = up.to(dtype).cpu().contiguous()
        res[base + ".alpha"] = torch.tensor(float(down.shape[0]))
        if progress:
            progress(i + 1, len(ma))
    return res, len(ma), down.shape[0], len(sd_a) - used


class TOOLoraMerge:
    CATEGORY = "🔵TOO-Pack/utils"
    FUNCTION = "run"
    OUTPUT_NODE = True
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("summary",)

    @classmethod
    def INPUT_TYPES(cls):
        loras = folder_paths.get_filename_list("loras")
        st = {"default": 1.0, "min": -10.0, "max": 10.0, "step": 0.01}
        return {"required": {
            "lora_a": (loras,),
            "strength_a": ("FLOAT", st),
            "lora_b": (loras,),
            "strength_b": ("FLOAT", st),
            "rank": ("INT", {"default": 0, "min": 0, "max": 1024,
                             "tooltip": "0 = concaténation exacte (rang A+B). N = réduction au rang N."}),
            "method": (["fast (QR)", "full SVD"], {"tooltip": "Utilisé seulement si rank > 0."}),
            "dtype": (["bf16", "fp16", "fp32"],),
            "filename_prefix": ("STRING", {"default": "merged/lora_merge"}),
        }}

    def run(self, lora_a, strength_a, lora_b, strength_b, rank, method, dtype, filename_prefix):
        root = os.path.abspath(folder_paths.get_folder_paths("loras")[0])
        prefix = filename_prefix.strip().replace("\\", "/").strip("/") or "lora_merge"
        base = os.path.abspath(os.path.join(root, prefix))
        try:
            inside = os.path.commonpath([root, base]) == root
        except ValueError:
            inside = False
        if not inside:
            raise ValueError("filename_prefix doit rester dans le dossier loras")

        sd_a = load_file(folder_paths.get_full_path_or_raise("loras", lora_a))
        sd_b = load_file(folder_paths.get_full_path_or_raise("loras", lora_b))

        pbar = []

        def progress(i, total):
            if not pbar:
                pbar.append(comfy.utils.ProgressBar(total))
            pbar[0].update_absolute(i, total)
            mm.throw_exception_if_processing_interrupted()

        res, n, r, ignored = merge_loras(
            sd_a, sd_b, strength_a, strength_b, rank,
            "fast" if method.startswith("fast") else "full",
            DTYPES[dtype], mm.get_torch_device(), progress)

        os.makedirs(os.path.dirname(base), exist_ok=True)
        k = 1
        while os.path.exists(f"{base}_{k:05d}.safetensors"):
            k += 1
        path = f"{base}_{k:05d}.safetensors"
        save_file(res, path)

        summary = f"{os.path.relpath(path, root)} | {n} modules | rang {r} | {dtype} | {os.path.getsize(path) / 1e6:.0f} Mo"
        if ignored:
            summary += f" | {ignored} clés ignorées"
        print(f"[TOO LoRA Merge] {summary}")
        return (summary,)


NODE_CLASS_MAPPINGS = {"TOOLoraMerge": TOOLoraMerge}
NODE_DISPLAY_NAME_MAPPINGS = {"TOOLoraMerge": "TOO LoRA Merge"}
