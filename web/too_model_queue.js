import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const BASE_LABEL = "Reset counter";

app.registerExtension({
    name: "TOO.ModelQueue",

    async setup() {
        // Le serveur envoie "index/count" après chaque run du node
        api.addEventListener("too.model_queue.counter", (e) => {
            const { node_id, index, count } = e.detail;
            const local = String(node_id).split(":").pop();
            for (const node of app.graph?._nodes ?? []) {
                if (node.comfyClass === "TOOModelQueue" && String(node.id) === local) {
                    node._tooSetCounter?.(index, count);
                }
            }
        });
    },

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "TOOModelQueue") return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const r = onNodeCreated?.apply(this, arguments);

            const btn = this.addWidget("button", BASE_LABEL, "reset", async () => {
                let detail = "Counter reset";
                try {
                    const res = await api.fetchApi("/too/model_queue/reset", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ node_id: String(this.id) }),
                    });
                    const out = await res.json();
                    if (out.success) {
                        if (out.count != null) this._tooSetCounter(0, out.count);
                    } else {
                        detail = "Reset failed: " + (out.error || "unknown error");
                    }
                } catch (e) {
                    detail = "Reset failed: " + e.message;
                }
                app.extensionManager?.toast?.add({
                    severity: detail === "Counter reset" ? "info" : "error",
                    summary: "TOO Model Queue",
                    detail,
                    life: 2000,
                });
            });
            btn.serialize = false;

            this._tooSetCounter = (index, count) => {
                // Nombre de modèles déjà chargés dans le cycle : 3 modèles -> 0/3 (reset), 1/3, 2/3, 3/3
                btn.label = `${BASE_LABEL} ${index}/${count}`;
                this.setDirtyCanvas(true, true);
            };

            return r;
        };
    },
});
