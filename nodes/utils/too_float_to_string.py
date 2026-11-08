"""
TOO Float To String — Custom ComfyUI Node
==========================================

Affiche un flottant en chaîne avec un nombre fixe de décimales.
Ex: decimals=2 → 1.2 devient "1.20", 13.4 devient "13.40", 1.0 devient "1.00"

Installation: déposer ce fichier dans ComfyUI/custom_nodes/
(ou dans un sous-dossier TOO-Pack/ pour centraliser tes nodes TOO).
"""


class TOOFloatToString:
    """Float to String — nombre fixe de décimales après la virgule."""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "input_float": ("FLOAT", {"default": 1.0}),
                "decimals": ("INT", {"default": 2, "min": 0, "step": 1}),
            }
        }

    RETURN_TYPES = ("STRING",)
    FUNCTION = "execute"
    CATEGORY = "🔵TOO-Pack/utils"

    def execute(self, input_float, decimals):
        return (f"{input_float:.{decimals}f}",)


NODE_CLASS_MAPPINGS = {
    "TOOFloatToString": TOOFloatToString
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "TOOFloatToString": "TOO Float To String"
}
