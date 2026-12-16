// The page's read boundary for codes (phase 1 of the English names, ~/.claude/plans/ofis-ingilizce-altyapi-asama-1.md
// section B): the server's JSON may carry a code in any spelling (today's Turkish one, the English one, an older
// one); these helpers turn every code the page compares into the write form of web/names.js, once, where the JSON
// arrives (app.js applyState, the job detail). The rest of the page then compares only with the names.js constants.
// Pure (no DOM); unknown values and free text pass through unchanged; the input is never modified.
import { canon } from './names.js';

// A job row of /api/state (tasks, board, projects[].tasks) and of GET /api/task: field -> names area.
const IS_ALANLARI = { status: 'status', tier: 'tier', step_kind: 'step', uzmanlik: 'specialty',
  kontrol_sonuc: 'check_result', kimlik: 'billing' };
// A session row (/api/state.sessions): its job's codes.
const OTURUM_ALANLARI = { job_status: 'status', tier: 'tier', step_kind: 'step', uzmanlik: 'specialty' };
// A pending card (/api/state.decisions).
const KART_ALANLARI = { kind: 'kind', risk: 'risk' };

function alanlar(obj, harita) {
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return obj;
  let out = null;
  for (const [key, area] of Object.entries(harita)) {
    if (typeof obj[key] !== 'string') continue;
    const v = canon(area, obj[key]);
    if (v !== obj[key]) (out || (out = { ...obj }))[key] = v;
  }
  return out || obj;
}

const liste = (xs, harita) => (Array.isArray(xs) ? xs.map((x) => alanlar(x, harita)) : xs);

// A map keyed by codes of one area ({tier: model}, {specialty: memory}) with its keys in the write form (a key already
// in the write form wins over another spelling of it).
function anahtarlar(m, area) {
  if (!m || typeof m !== 'object' || Array.isArray(m)) return m;
  const out = {};
  for (const [k, v] of Object.entries(m)) {
    const c = canon(area, k);
    if (c === k || !Object.prototype.hasOwnProperty.call(m, c)) out[c] = v;
  }
  return out;
}

export const kanonIs = (t) => alanlar(t, IS_ALANLARI);

// GET /api/task: the job's codes, its cards' status and its workflow step (durum: a job status, tur: a step kind).
export function kanonIsDetayi(d) {
  if (!d || typeof d !== 'object') return d;
  const out = { ...kanonIs(d) };
  if (Array.isArray(d.decisions)) out.decisions = liste(d.decisions, { status: 'card_status' });
  if (d.workflow && typeof d.workflow === 'object') out.workflow = alanlar(d.workflow, { durum: 'status', tur: 'step' });
  return out;
}

// /api/state (and the demo's state): every code the page compares, in the write form.
export function kanonDurum(s) {
  if (!s || typeof s !== 'object') return s;
  const out = { ...s };
  if (Array.isArray(s.tasks)) out.tasks = liste(s.tasks, IS_ALANLARI);
  if (Array.isArray(s.board)) out.board = liste(s.board, IS_ALANLARI);
  if (Array.isArray(s.projects)) {
    out.projects = s.projects.map((p) => (p && Array.isArray(p.tasks) ? { ...p, tasks: liste(p.tasks, IS_ALANLARI) } : p));
  }
  if (Array.isArray(s.sessions)) out.sessions = liste(s.sessions, OTURUM_ALANLARI);
  if (Array.isArray(s.decisions)) out.decisions = liste(s.decisions, KART_ALANLARI);
  if (Array.isArray(s.workflows)) out.workflows = liste(s.workflows, { durum: 'status' });
  if (s.api_kredisi && typeof s.api_kredisi === 'object') out.api_kredisi = alanlar(s.api_kredisi, { varsayilan: 'billing' });
  if (s.katmanlar && typeof s.katmanlar === 'object') {
    const k = s.katmanlar;
    out.katmanlar = { ...k, genel: anahtarlar(k.genel, 'tier') };
    if (k.projeler && typeof k.projeler === 'object') {
      out.katmanlar.projeler = Object.fromEntries(Object.entries(k.projeler).map(([p, m]) => [p, anahtarlar(m, 'tier')]));
    }
  }
  if (s.hafiza && typeof s.hafiza === 'object') out.hafiza = anahtarlar(s.hafiza, 'specialty'); // bin/hafiza.py ozet
  return out;
}
