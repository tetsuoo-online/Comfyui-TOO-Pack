"""TOO LoRA Merge : fusionne 2 à 6 LoRAs de même architecture/clés (ex. plusieurs steps d'un même training).

rank = 0 : concaténation exacte (rang = somme des rangs), équivalent à empiler les LoRAs.
rank = N : somme des deltas puis réduction au rang N (légère perte possible).
  fast (QR) : QR + SVD d'une petite matrice, exact et très rapide.
  full SVD  : SVD dense de ΔW, mathématiquement identique mais lent.
Un emplacement est ignoré si sa force vaut 0 ou si son LoRA vaut "None" (lora_a à lora_f).
alpha = rang dans le fichier écrit : à charger avec un seul loader à force 1.0.
"""
import json
import os

import torch
import folder_paths
import comfy.utils
import comfy.model_management as mm
from safetensors.torch import load_file, save_file

PAIRS = [(".lora_down.weight", ".lora_up.weight"), (".lora_A.weight", ".lora_B.weight")]
DTYPES = {"bf16": torch.bfloat16, "fp16": torch.float16, "fp32": torch.float32}
SLOTS = "abcdef"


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


def merge_loras(items, rank, method, dtype, device, progress=None):
    """items : liste de (nom, state_dict, force)."""
    mods = [_modules(sd) for _, sd, _ in items]
    if not mods[0]:
        raise ValueError("Aucune paire lora_down/up ou lora_A/B trouvée (format non géré)")
    for (name, _, _), m in zip(items[1:], mods[1:]):
        if m.keys() != mods[0].keys():
            raise ValueError(f"Modules différents entre {items[0][0]} et {name} : "
                             f"{len(set(m) ^ set(mods[0]))} modules non communs")
    ignored = sum(len(sd) - sum(2 + (b + ".alpha" in sd) for b in m) for (_, sd, _), m in zip(items, mods))
    res = {}
    for i, base in enumerate(mods[0]):
        ds, us = mods[0][base][:2]
        ups, downs = [], []
        for (_, _, s), m in zip(items, mods):
            _, _, d, u, c = m[base]
            downs.append(d.to(device, torch.float32))
            ups.append(u.to(device, torch.float32) * (s * c))
        up, down = torch.cat(ups, 1), torch.cat(downs, 0)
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
            progress(i + 1, len(mods[0]))
    return res, len(mods[0]), down.shape[0], ignored


class TOOLoraMerge:
    CATEGORY = "🔵TOO-Pack/utils"
    FUNCTION = "run"
    OUTPUT_NODE = True
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("summary",)

    @classmethod
    def INPUT_TYPES(cls):
        loras = folder_paths.get_filename_list("loras")
        st = {"default": 1.0, "min": -10.0, "max": 10.0, "step": 0.01, "tooltip": "0 = emplacement ignoré"}
        optional = {}
        for k in SLOTS:
            optional[f"lora_{k}"] = (["None"] + loras,)
            optional[f"strength_{k}"] = ("FLOAT", st)
        return {
            "required": {
                "filename_prefix": ("STRING", {"default": "merged/lora_merge"}),
                "rank": ("INT", {"default": 0, "min": 0, "max": 1024,
                                 "tooltip": "0 = concaténation exacte (rang = somme des rangs). N = réduction au rang N."}),
                "method": (["fast (QR)", "full SVD"], {"tooltip": "Utilisé seulement si rank > 0."}),
                "dtype": (["bf16", "fp16", "fp32"],),
                "save_txt": ("BOOLEAN", {"default": True, "tooltip": "Écrit la recette dans un .txt à côté du LoRA."}),
            },
            "optional": optional,
        }

    def run(self, filename_prefix, rank, method, dtype, save_txt,
            lora_a="None", strength_a=1.0, lora_b="None", strength_b=1.0,
            lora_c="None", strength_c=1.0, lora_d="None", strength_d=1.0,
            lora_e="None", strength_e=1.0, lora_f="None", strength_f=1.0):
        root = os.path.abspath(folder_paths.get_folder_paths("loras")[0])
        prefix = filename_prefix.strip().replace("\\", "/").strip("/") or "lora_merge"
        base = os.path.abspath(os.path.join(root, prefix))
        try:
            inside = os.path.commonpath([root, base]) == root
        except ValueError:
            inside = False
        if not inside:
            raise ValueError("filename_prefix doit rester dans le dossier loras")

        slots = [(lora_a, strength_a), (lora_b, strength_b), (lora_c, strength_c),
                 (lora_d, strength_d), (lora_e, strength_e), (lora_f, strength_f)]
        active = [(n, s) for n, s in slots if n != "None" and s != 0]
        if not active:
            raise ValueError("Aucun LoRA actif (force à 0 ou None sur tous les emplacements)")
        items = [(n, load_file(folder_paths.get_full_path_or_raise("loras", n)), s) for n, s in active]

        pbar = []

        def progress(i, total):
            if not pbar:
                pbar.append(comfy.utils.ProgressBar(total))
            pbar[0].update_absolute(i, total)
            mm.throw_exception_if_processing_interrupted()

        res, n, r, ignored = merge_loras(
            items, rank, "fast" if method.startswith("fast") else "full",
            DTYPES[dtype], mm.get_torch_device(), progress)

        os.makedirs(os.path.dirname(base), exist_ok=True)
        k = 1
        while os.path.exists(f"{base}_{k:05d}.safetensors"):
            k += 1
        path = f"{base}_{k:05d}.safetensors"
        recipe = {"loras": [{"file": f, "strength": s} for f, s in active], "rank": rank,
                  "method": method if rank > 0 else "concat", "dtype": dtype, "result_rank": r}
        save_file(res, path, metadata={"too_merge_recipe": json.dumps(recipe, ensure_ascii=False)})

        recipe_txt = "\n".join(f"{f} @ {s:g}" for f, s in active)
        recipe_txt += (f"\nrank {rank}, {method}" if rank > 0 else "\nrank 0 (concaténation exacte)") + f" | {dtype}"
        if save_txt:
            with open(path[: -len(".safetensors")] + ".txt", "w", encoding="utf-8") as fh:
                fh.write(recipe_txt + "\n")

        summary = (f"{os.path.relpath(path, root)} | {len(items)} LoRAs | {n} modules | rang {r} | "
                   f"{dtype} | {os.path.getsize(path) / 1e6:.0f} Mo")
        if ignored:
            summary += f" | {ignored} clés ignorées"
        summary += "\n" + recipe_txt
        print(f"[TOO LoRA Merge] {summary}")
        return (summary,)


NODE_CLASS_MAPPINGS = {"TOOLoraMerge": TOOLoraMerge}
NODE_DISPLAY_NAME_MAPPINGS = {"TOOLoraMerge": "TOO LoRA Merge"}
