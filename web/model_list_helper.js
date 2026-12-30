import { app } from "../../scripts/app.js";
import { ComfyWidgets } from "../../scripts/widgets.js";

const MAX_TEXT_HEIGHT = 600;

// Ajuste la hauteur uniquement si le nombre de lignes change (préserve la taille manuelle)
function fitToLines(node) {
    const widget = node.widgets.find(w => w.name === "result");
    if (!widget || node.tooResult === undefined) return;

    const lines = node.tooResult.split("\n").length;
    if (lines === node.properties.too_lines) return;
    node.properties.too_lines = lines;

    const lineHeight = parseFloat(getComputedStyle(widget.inputEl).lineHeight) || 16;
    const textHeight = Math.min(lines * lineHeight + 40, MAX_TEXT_HEIGHT);
    const minHeight = node.computeSize()[1];
    node.setSize([node.size[0], minHeight + Math.max(0, textHeight - 50)]);
    node.setDirtyCanvas(true, true);
}

function syncResultWidget(node) {
    const show = node.widgets.find(w => w.name === "show_result").value;
    const index = node.widgets.findIndex(w => w.name === "result");

    if (show && index === -1) {
        const widget = ComfyWidgets.STRING(node, "result", ["STRING", { multiline: true }], app).widget;
        widget.inputEl.readOnly = true;
        widget.inputEl.wrap = "off";
        widget.serialize = false;
        widget.options.serialize = false;
        widget.value = node.tooResult ?? "";
        node.setSize([node.size[0], Math.max(node.properties.too_height ?? node.size[1], node.computeSize()[1])]);
        fitToLines(node);
    } else if (!show && index !== -1) {
        node.widgets[index].onRemove?.();
        node.widgets.splice(index, 1);
        node.setSize([node.size[0], node.computeSize()[1]]);
    } else {
        return;
    }
    node.setDirtyCanvas(true, true);
}

app.registerExtension({
    name: "TOO.ModelListHelper",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "TOOModelListHelper") return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = onNodeCreated?.apply(this, arguments);
            const toggle = this.widgets.find(w => w.name === "show_result");
            const callback = toggle.callback;
            toggle.callback = (...args) => {
                callback?.apply(toggle, args);
                if (!toggle.value && this.widgets.some(w => w.name === "result")) {
                    this.properties.too_height = this.size[1];
                }
                syncResultWidget(this);
            };
            syncResultWidget(this);
            return result;
        };

        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = onConfigure?.apply(this, arguments);
            syncResultWidget(this);
            return result;
        };

        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            onExecuted?.apply(this, arguments);
            this.tooResult = message.too_model_list?.[0] ?? "";
            const widget = this.widgets.find(w => w.name === "result");
            if (widget) widget.value = this.tooResult;
            fitToLines(this);
        };
    },
});
