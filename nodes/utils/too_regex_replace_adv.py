import re

MAX_RULES = 20  # doit rester identique à MAX_RULES dans too_regex_replace_adv.js


class RegexReplaceAdvanced:
    @classmethod
    def INPUT_TYPES(s):
        required = {
            "text": ("STRING", {"multiline": True, "forceInput": True}),
            "rule_1_mode": (["simple", "multiline", "between"],),
            "rule_1_search": ("STRING", {"default": ""}),
            "rule_1_replace": ("STRING", {"default": ""}),
            "rule_1_start": ("STRING", {"default": ""}),
            "rule_1_end": ("STRING", {"default": ""}),
            "rule_1_include_bounds": ("BOOLEAN", {"default": True}),
        }
        optional = {}
        for i in range(2, MAX_RULES + 1):
            optional[f"rule_{i}_mode"] = (["simple", "multiline", "between"],)
            optional[f"rule_{i}_search"] = ("STRING", {"default": ""})
            optional[f"rule_{i}_replace"] = ("STRING", {"default": ""})
            optional[f"rule_{i}_start"] = ("STRING", {"default": ""})
            optional[f"rule_{i}_end"] = ("STRING", {"default": ""})
            optional[f"rule_{i}_include_bounds"] = ("BOOLEAN", {"default": True})
        return {"required": required, "optional": optional}

    RETURN_TYPES = ("STRING",)
    FUNCTION = "run"
    CATEGORY = "🔵TOO-Pack/utils"

    def run(self, text, **kwargs):
        for i in range(1, MAX_RULES + 1):
            mode = kwargs.get(f"rule_{i}_mode")
            if mode is None:
                continue
            if mode == "between":
                start = kwargs.get(f"rule_{i}_start", "")
                end = kwargs.get(f"rule_{i}_end", "")
                include_bounds = kwargs.get(f"rule_{i}_include_bounds", True)
                if start and end:
                    text = self._strip_between(text, start, end, include_bounds)
            else:
                search = kwargs.get(f"rule_{i}_search", "")
                replace = kwargs.get(f"rule_{i}_replace", "")
                if search:
                    flags = re.DOTALL if mode == "multiline" else 0
                    text = re.sub(search, replace, text, flags=flags)
        return (text,)

    @staticmethod
    def _strip_between(text, start, end, include_bounds):
        if include_bounds:
            pattern = re.escape(start) + r".*?" + re.escape(end)
        else:
            pattern = f"(?<={re.escape(start)}).*?(?={re.escape(end)})"
        return re.sub(pattern, "", text, flags=re.DOTALL)


NODE_CLASS_MAPPINGS = {
    "RegexReplaceAdvanced": RegexReplaceAdvanced,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "RegexReplaceAdvanced": "TOO Regex Replace Advanced",
}

WEB_DIRECTORY = "./js"
