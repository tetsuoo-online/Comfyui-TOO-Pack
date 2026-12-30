import os
import torch
import folder_paths
import comfy.sd
from aiohttp import web
from server import PromptServer

MODEL_TYPES = ["checkpoints", "diffusion_models"]
WEIGHT_DTYPES = ["default", "fp8_e4m3fn", "fp8_e4m3fn_fast", "fp8_e5m2"]


def _norm(p):
    return p.replace("\\", "/")


def _dir_of(name):
    return _norm(name).rpartition("/")[0]


def _build_choices():
    """Entrées du combo : '<type> (root)', '<type>/<dossier>' (dossiers contenant des modèles)."""
    choices = []
    for t in MODEL_TYPES:
        try:
            names = folder_paths.get_filename_list(t)
        except Exception:
            names = []
        dirs = {_dir_of(n) for n in names}
        if "" in dirs:
            choices.append(f"{t} (root)")
        choices += [f"{t}/{d}" for d in sorted((d for d in dirs if d), key=str.lower)]
    return choices


def _parse_choice(choice):
    """-> (model_type, folder) ; folder == '' pour la racine"""
    for t in MODEL_TYPES:
        if choice == f"{t} (root)":
            return t, ""
        if choice.startswith(t + "/"):
            return t, choice[len(t) + 1:]
    raise ValueError(f"[TOOModelQueue] Invalid folder_filter: {choice}")


class TOOModelQueue:
    """
    Sort un modèle par exécution : à chaque run, le node passe au modèle suivant de la liste
    (dans l'ordre, en boucle). Avec Batch count = N, les N modèles sont testés l'un après l'autre,
    un seul étant en mémoire à la fois. Le compteur est réinitialisé si la liste change
    ou au redémarrage de ComfyUI.
    Si model_list est rempli, folder_filter est ignoré : le type (checkpoints / diffusion_models)
    est détecté pour chaque chemin.
    """

    _counters = {}  # unique_id -> (signature, next_index)

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "folder_filter": (_build_choices(), {
                    "tooltip": "Type + folder (models directly inside it, no subfolders). Ignored if model_list is filled."
                }),
                "model_list": ("STRING", {
                    "multiline": True,
                    "default": "",
                    "tooltip": "One relative path per line ('#' = comment), looked up in checkpoints then diffusion_models. "
                               "If filled, folder_filter is ignored."
                }),
                "weight_dtype": (WEIGHT_DTYPES, {
                    "tooltip": "Only used for diffusion_models"
                }),
            },
            "hidden": {
                "unique_id": "UNIQUE_ID",
            },
        }

    RETURN_TYPES = ("MODEL", "STRING")
    RETURN_NAMES = ("model", "model_info")
    FUNCTION = "load"
    CATEGORY = "🔵TOO-Pack/utils"

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        # Toujours ré-exécuter : le modèle change à chaque run
        return float("nan")

    @staticmethod
    def _resolve(folder_filter, model_list):
        """-> liste de (model_type, name)"""
        lines = [l.strip() for l in model_list.split("\n")
                 if l.strip() and not l.strip().startswith("#")]
        if lines:
            found = []
            for n in lines:
                for t in MODEL_TYPES:
                    p = folder_paths.get_full_path(t, n)
                    if p and os.path.isfile(p):
                        found.append((t, n))
                        break
                else:
                    print(f"[TOOModelQueue] Not found in {' / '.join(MODEL_TYPES)}: {n}")
            return found
        model_type, folder = _parse_choice(folder_filter)
        names = [n for n in folder_paths.get_filename_list(model_type) if _dir_of(n) == folder]
        return [(model_type, n) for n in sorted(names, key=lambda n: _norm(n).lower())]

    def load(self, folder_filter, model_list, weight_dtype, unique_id=None):
        entries = self._resolve(folder_filter, model_list)
        if not entries:
            raise ValueError("[TOOModelQueue] No model found (check model_list / folder_filter)")

        signature = tuple(entries)
        key = str(unique_id)
        prev_sig, idx = self._counters.get(key, (None, 0))
        if prev_sig != signature:
            idx = 0
        i = idx % len(entries)
        self._counters[key] = (signature, i + 1)
        PromptServer.instance.send_sync(
            "too.model_queue.counter",
            {"node_id": key, "index": i + 1, "count": len(entries)},
        )

        model_type, name = entries[i]
        path = folder_paths.get_full_path(model_type, name)
        print(f"[TOOModelQueue] {i + 1}/{len(entries)}: {name} ({model_type})")

        if model_type == "checkpoints":
            model = comfy.sd.load_checkpoint_guess_config(
                path,
                output_vae=False,
                output_clip=False,
                embedding_directory=folder_paths.get_folder_paths("embeddings"),
            )[0]
        else:
            model_options = {}
            if weight_dtype == "fp8_e4m3fn":
                model_options["dtype"] = torch.float8_e4m3fn
            elif weight_dtype == "fp8_e4m3fn_fast":
                model_options["dtype"] = torch.float8_e4m3fn
                model_options["fp8_optimizations"] = True
            elif weight_dtype == "fp8_e5m2":
                model_options["dtype"] = torch.float8_e5m2
            model = comfy.sd.load_diffusion_model(path, model_options=model_options)

        return (model, name)


class TOOModelListHelper:
    """Liste les modèles d'un dossier (même ordre que TOO Model Queue), un chemin par ligne."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "folder_filter": (_build_choices(), {
                    "tooltip": "Type + folder (models directly inside it, no subfolders)."
                }),
                "show_result": ("BOOLEAN", {"default": True}),
            },
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("model_list",)
    FUNCTION = "list_models"
    CATEGORY = "🔵TOO-Pack/utils"
    OUTPUT_NODE = True

    def list_models(self, folder_filter, show_result=True):
        entries = TOOModelQueue._resolve(folder_filter, "")
        result = "\n".join(n for _, n in entries)
        return {"ui": {"too_model_list": [result]}, "result": (result,)}


@PromptServer.instance.routes.post("/too/model_queue/reset")
async def reset_model_queue(request):
    """Remet à 0 le compteur du node TOOModelQueue dont l'id est fourni."""
    try:
        data = await request.json()
        node_id = str(data.get("node_id", ""))
        keys = [k for k in TOOModelQueue._counters
                if k == node_id or k.endswith(":" + node_id)]
        count = None
        for k in keys:
            signature, _ = TOOModelQueue._counters.pop(k)
            count = len(signature)
        return web.json_response({"success": True, "reset": len(keys), "count": count})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)})


NODE_CLASS_MAPPINGS = {
    "TOOModelQueue": TOOModelQueue,
    "TOOModelListHelper": TOOModelListHelper,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "TOOModelQueue": "TOO Model Queue",
    "TOOModelListHelper": "TOO Model List Helper",
}
