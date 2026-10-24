import { app } from "../../scripts/app.js";
import { ComfyWidgets } from "../../scripts/widgets.js";

const MAX_RULES = 20; // doit rester identique à MAX_RULES dans too_regex_replace_adv.py

function applySize(node) {
    node.setSize(node.computeSize());
    node.setDirtyCanvas(true, true);
}

function hideWidget(node, widget) {
    if (!widget || widget.hidden) return;
    widget.hidden = true;
    widget.origType = widget.type;
    widget.origComputeSize = widget.computeSize;
    widget.type = "hidden";
    widget.computeSize = () => [0, -4];
}

function showWidget(node, widget) {
    if (!widget || !widget.hidden) return;
    widget.hidden = false;
    widget.type = widget.origType;
    widget.computeSize = widget.origComputeSize;
}

function isWired(node, widget) {
    return !!node.inputs?.some(i => i.widget?.name === widget?.name);
}

function removeWidget(node, widget) {
    if (!widget) return;
    const idx = node.widgets.indexOf(widget);
    if (idx > -1) {
        widget.onRemove?.();
        node.widgets.splice(idx, 1);
    }
}

// remplace un widget STRING par une variante multiligne (ou l'inverse), en
// conservant sa position et sa valeur. Utilise ComfyWidgets pour que le
// widget reste reconnu par ComfyUI comme un vrai STRING (convertible en input).
function makeStringWidget(node, name, multiline, value, atIndex) {
    const w = ComfyWidgets["STRING"](node, name, ["STRING", { multiline, default: "" }], app).widget;
    w.value = value ?? "";
    w._multiline = multiline;
    if (atIndex !== undefined) {
        const curIdx = node.widgets.indexOf(w);
        node.widgets.splice(curIdx, 1);
        node.widgets.splice(atIndex, 0, w);
    }
    return w;
}

function setTextWidgetMultiline(node, name, multiline) {
    const widget = node.widgets.find(w => w.name === name);
    if (!widget) return widget;
    if (isWired(node, widget)) return widget; // valeur pilotée par un câble : la forme n'a pas de sens
    if (widget._multiline === multiline) return widget;
    const idx = node.widgets.indexOf(widget);
    const value = widget.value;
    removeWidget(node, widget);
    return makeStringWidget(node, name, multiline, value, idx);
}

function ruleWidgetNames(n) {
    return [
        `rule_${n}_mode`, `rule_${n}_search`, `rule_${n}_replace`,
        `rule_${n}_start`, `rule_${n}_end`, `rule_${n}_include_bounds`,
    ];
}

function updateRuleVisibility(node, n) {
    const modeWidget = node.widgets.find(w => w.name === `rule_${n}_mode`);
    if (!modeWidget) return;
    const mode = modeWidget.value;

    const startW = node.widgets.find(w => w.name === `rule_${n}_start`);
    const endW = node.widgets.find(w => w.name === `rule_${n}_end`);
    const boundsW = node.widgets.find(w => w.name === `rule_${n}_include_bounds`);

    if (mode === "between") {
        hideWidget(node, node.widgets.find(w => w.name === `rule_${n}_search`));
        hideWidget(node, node.widgets.find(w => w.name === `rule_${n}_replace`));
        showWidget(node, startW);
        showWidget(node, endW);
        showWidget(node, boundsW);
    } else {
        setTextWidgetMultiline(node, `rule_${n}_search`, mode === "multiline");
        setTextWidgetMultiline(node, `rule_${n}_replace`, mode === "multiline");
        showWidget(node, node.widgets.find(w => w.name === `rule_${n}_search`));
        showWidget(node, node.widgets.find(w => w.name === `rule_${n}_replace`));
        hideWidget(node, startW);
        hideWidget(node, endW);
        hideWidget(node, boundsW);
    }
}

function setRuleVisible(node, n, visible) {
    for (const name of ruleWidgetNames(n)) {
        const w = node.widgets.find(x => x.name === name);
        if (!w) continue;
        if (visible) showWidget(node, w); else hideWidget(node, w);
    }
    const btn = node.widgets.find(x => x.name === `rule_${n}_remove_btn`);
    if (btn) { if (visible) showWidget(node, btn); else hideWidget(node, btn); }
    if (visible) updateRuleVisibility(node, n);
}

function getVisibleSet(node) {
    return new Set(node.properties.visible_rules || [1]);
}

function saveVisibleSet(node, set) {
    node.properties.visible_rules = [...set].sort((a, b) => a - b);
}

function refreshAllVisibility(node) {
    const vis = getVisibleSet(node);
    for (let n = 1; n <= MAX_RULES; n++) setRuleVisible(node, n, vis.has(n));
    applySize(node);
}

function resetRuleValues(node, n) {
    for (const name of ruleWidgetNames(n)) {
        const w = node.widgets.find(x => x.name === name);
        if (!w) continue;
        if (name.endsWith("_mode")) w.value = "simple";
        else if (name.endsWith("_include_bounds")) w.value = true;
        else w.value = "";
    }
}

function wireModeCallback(node, n) {
    const w = node.widgets.find(x => x.name === `rule_${n}_mode`);
    if (!w || w._wired) return;
    w._wired = true;
    const orig = w.callback;
    w.callback = (...args) => {
        orig?.apply(w, args);
        updateRuleVisibility(node, n);
        applySize(node);
    };
}

app.registerExtension({
    name: "TOOPack.RegexReplaceAdvanced",
    nodeCreated(node) {
        if (node.comfyClass !== "RegexReplaceAdvanced") return;

        node.properties = node.properties || {};

        for (let n = 1; n <= MAX_RULES; n++) {
            wireModeCallback(node, n);

            const btn = node.addWidget("button", `rule_${n}_remove_btn`, null, () => {
                const vis = getVisibleSet(node);
                vis.delete(n);
                saveVisibleSet(node, vis);
                resetRuleValues(node, n);
                refreshAllVisibility(node);
            });
            btn.label = `x Remove rule ${n}`;
        }

        node.addWidget("button", "+ Add rule", null, () => {
            const vis = getVisibleSet(node);
            let n = 1;
            while (vis.has(n) && n <= MAX_RULES) n++;
            if (n > MAX_RULES) return;
            vis.add(n);
            saveVisibleSet(node, vis);
            refreshAllVisibility(node);
        });

        // laisse ComfyUI restaurer les valeurs sauvegardées (schéma fixe, donc
        // ça marche nativement) avant d'appliquer l'affichage.
        setTimeout(() => refreshAllVisibility(node), 1);
    }
});
