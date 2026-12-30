import { app } from "../../scripts/app.js";

// Classes de nodes auxquelles ajouter la courbe (comfyClass)
const TARGETS = new Set(["ManualSigmas"]);
const TEXT_WIDGET = "sigmas";
const PLOT_HEIGHT = 150;

function parseSigmas(text) {
    return String(text ?? "")
        .split(/[,\s]+/)
        .map(s => parseFloat(s))
        .filter(v => Number.isFinite(v));
}

function drawPlot(ctx, x, y, w, h, values) {
    const padL = 34, padR = 10, padT = 12, padB = 18;
    const px = x + padL, py = y + padT;
    const pw = w - padL - padR, ph = h - padT - padB;

    ctx.save();
    ctx.fillStyle = "#1a1a1a";
    ctx.fillRect(x, y, w, h);

    if (values.length < 2) {
        ctx.fillStyle = "#888";
        ctx.font = "11px sans-serif";
        ctx.textAlign = "center";
        ctx.fillText("2 valeurs minimum", x + w / 2, y + h / 2);
        ctx.restore();
        return;
    }

    const vmax = Math.max(1, ...values);
    const vmin = Math.min(0, ...values);
    const sx = i => px + (i / (values.length - 1)) * pw;
    const sy = v => py + ph - ((v - vmin) / (vmax - vmin)) * ph;

    // grille + axe Y
    ctx.strokeStyle = "#333";
    ctx.fillStyle = "#888";
    ctx.font = "9px sans-serif";
    ctx.textAlign = "right";
    ctx.lineWidth = 1;
    for (let k = 0; k <= 4; k++) {
        const v = vmin + ((vmax - vmin) * k) / 4;
        const yy = sy(v);
        ctx.beginPath();
        ctx.moveTo(px, yy);
        ctx.lineTo(px + pw, yy);
        ctx.stroke();
        ctx.fillText(v.toFixed(2), px - 4, yy + 3);
    }

    // courbe
    ctx.strokeStyle = "#7ec8ff";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    values.forEach((v, i) => (i ? ctx.lineTo(sx(i), sy(v)) : ctx.moveTo(sx(i), sy(v))));
    ctx.stroke();

    // points + valeurs + index des steps
    ctx.fillStyle = "#7ec8ff";
    ctx.textAlign = "center";
    const labels = values.length <= 20;
    values.forEach((v, i) => {
        ctx.beginPath();
        ctx.arc(sx(i), sy(v), 2.5, 0, Math.PI * 2);
        ctx.fill();
        if (labels) {
            ctx.fillStyle = "#aaa";
            ctx.fillText(v.toFixed(3), sx(i), sy(v) - 6);
            ctx.fillText(String(i), sx(i), y + h - 5);
            ctx.fillStyle = "#7ec8ff";
        }
    });
    ctx.restore();
}

app.registerExtension({
    name: "Tetsuoo.SigmasPlot",

    nodeCreated(node) {
        if (!TARGETS.has(node.comfyClass)) return;

        const textWidget = node.widgets?.find(w => w.name === TEXT_WIDGET);
        if (!textWidget) return;

        const plot = {
            name: "sigmas_plot",
            type: "sigmas_plot",
            value: null,
            options: { serialize: false },
            serialize: false,
            computeSize: width => [width, PLOT_HEIGHT + 8],
            draw(ctx, n, width, y) {
                drawPlot(ctx, 10, y + 4, width - 20, PLOT_HEIGHT, parseSigmas(textWidget.value));
            },
        };
        node.addCustomWidget(plot);

        // redessin immédiat à chaque modification du texte
        const orig = textWidget.callback;
        textWidget.callback = function (...args) {
            const r = orig?.apply(this, args);
            node.setDirtyCanvas(true, true);
            return r;
        };

        const min = node.computeSize();
        node.setSize([Math.max(node.size[0], 380), Math.max(node.size[1], min[1])]);
    },
});
