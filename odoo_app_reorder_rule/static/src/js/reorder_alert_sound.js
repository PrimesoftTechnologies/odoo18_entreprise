/** @odoo-module **/

const SOUND_URL = "/odoo_app_reorder_rule/static/src/sounds/reorder_alert.wav";
const MIN_GAP_MS = 700;

let audio = null;
let unlocked = false;
let lastPlayed = 0;

function getAudio() {
    if (!audio) {
        audio = new Audio(SOUND_URL);
        audio.preload = "auto";
    }
    return audio;
}

// Browsers block sound until the user has interacted with the page once.
// On the first click/key/touch we "unlock" audio silently.
function unlock() {
    if (unlocked) {
        return;
    }
    const a = getAudio();
    a.muted = true;
    const p = a.play();
    const done = () => {
        a.pause();
        a.currentTime = 0;
        a.muted = false;
        unlocked = true;
    };
    if (p && p.then) {
        p.then(done).catch(() => {
            a.muted = false;
        });
    } else {
        done();
    }
}

["click", "keydown", "touchstart"].forEach((evt) =>
    document.addEventListener(evt, unlock, { capture: true, passive: true })
);

function beepFallback() {
    try {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        const ctx = new Ctx();
        [988, 1319, 1760].forEach((freq, i) => {
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.frequency.value = freq;
            gain.gain.setValueAtTime(0.25, ctx.currentTime + i * 0.16);
            gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + i * 0.16 + 0.4);
            osc.connect(gain);
            gain.connect(ctx.destination);
            osc.start(ctx.currentTime + i * 0.16);
            osc.stop(ctx.currentTime + i * 0.16 + 0.45);
        });
    } catch (e) {
        // ignore
    }
}

export function playAlertSound() {
    const now = Date.now();
    if (now - lastPlayed < MIN_GAP_MS) {
        return;
    }
    lastPlayed = now;
    try {
        const a = getAudio();
        a.currentTime = 0;
        a.muted = false;
        const p = a.play();
        if (p && p.catch) {
            p.catch(() => beepFallback());
        }
    } catch (e) {
        beepFallback();
    }
}
