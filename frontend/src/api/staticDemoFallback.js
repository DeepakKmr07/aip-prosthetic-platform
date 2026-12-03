/**
 * Serverless 24/7 Edge Demo Engine (/demo-data/*.json)
 * Automatically powers the full Clinical Studio (AIP-2026-002, AIP-2026-001, 3D meshes,
 * Layer 1-6 workflows, ISO 10328 evaluation, binary STL & Annex XIII dossier downloads)
 * whenever the workstation Python tunnel is offline or unreachable.
 */

const state = {
  loaded: false,
  cases: [],
  details: {},
  specs: {},
  datasetsSummary: null,
  jsonCache: {},
  nextCaseId: 100,
  nextBuildId: 100,
};

async function fetchDemoJson(path) {
  if (state.jsonCache[path]) {
    return state.jsonCache[path];
  }
  const res = await fetch(path);
  if (!res.ok) {
    throw new Error(`Demo asset missing: ${path} (${res.status})`);
  }
  const data = await res.json();
  state.jsonCache[path] = data;
  return data;
}

async function ensureSeeded() {
  if (state.loaded) return;
  const [casesList, c1, c2, specsEn, specsIt, ds] = await Promise.all([
    fetchDemoJson('/demo-data/cases.json'),
    fetchDemoJson('/demo-data/case_1.json'),
    fetchDemoJson('/demo-data/case_2.json'),
    fetchDemoJson('/demo-data/specs_en.json'),
    fetchDemoJson('/demo-data/specs_it.json'),
    fetchDemoJson('/demo-data/datasets_summary.json'),
  ]);
  state.cases = structuredClone(casesList);
  state.details = {
    1: structuredClone(c1),
    2: structuredClone(c2),
  };
  state.specs = { en: specsEn, it: specsIt };
  state.datasetsSummary = structuredClone(ds);
  state.loaded = true;
}

function sourceTemplateId(caseId) {
  const detail = state.details[caseId];
  if (!detail) return 1;
  if (detail._templateId) return detail._templateId;
  return detail.amputation_level === 'tf' ? 2 : 1;
}

function syncListItem(caseId) {
  const detail = state.details[caseId];
  if (!detail) return;
  const summary = {
    id: detail.id,
    case_code: detail.case_code,
    patient_ref: detail.patient_ref,
    amputation_level: detail.amputation_level,
    side: detail.side,
    age: detail.age,
    sex: detail.sex,
    etiology: detail.etiology,
    weight_kg: detail.weight_kg,
    activity_k_level: detail.activity_k_level,
    iso_p_class: detail.iso_p_class,
    liner_type: detail.liner_type,
    liner_thickness_mm: detail.liner_thickness_mm,
    suspension_type: detail.suspension_type,
    soft_tissue_profile: detail.soft_tissue_profile,
    prescribing_clinician: detail.prescribing_clinician,
    tecnico_ortopedico_id: detail.tecnico_ortopedico_id,
    status: detail.status,
    created_at: detail.created_at,
    updated_at: new Date().toISOString(),
  };
  const idx = state.cases.findIndex((c) => c.id === caseId);
  if (idx >= 0) {
    state.cases[idx] = summary;
  } else {
    state.cases.unshift(summary);
  }
}

function computeIsoClass(weightKg) {
  if (weightKg <= 60) return 'P3';
  if (weightKg <= 80) return 'P4';
  if (weightKg <= 100) return 'P5';
  if (weightKg <= 125) return 'P6';
  return 'P7';
}

function evaluateIsoGuardrails(detail, payload) {
  const mins = { mjf_pa12: 6.0, fdm_pla: 7.0, cf_reinforced: 4.5, cnc_carve: 6.0 };
  const matNames = {
    mjf_pa12: 'HP MJF 3D Print — PA12 Nylon',
    fdm_pla: 'FDM Trial Check Socket — PLA / PETG',
    cf_reinforced: 'Carbon-Reinforced Nylon Matrix',
    cnc_carve: 'CNC EVA/PP Positive Carve Mold',
  };
  const mat = payload.material_id || 'mjf_pa12';
  const minWall = mins[mat] ?? 6.0;
  const issues = [];
  const latestLm = [...(detail.landmarks || [])].reverse()[0];
  const latestRev = [...(detail.revisions || [])].reverse()[0];

  if (!latestLm || !latestLm.verified_by_clinician) {
    issues.push('Anatomical landmarks & canonical registration have not been verified by a clinician.');
  }
  if (!latestRev || !latestRev.is_approved) {
    issues.push('CAD revision is not signed/approved by the prescribing clinician.');
  }
  if (Number(payload.wall_thickness_mm || 6.5) < minWall) {
    issues.push(`Wall thickness ${payload.wall_thickness_mm} mm is below ISO 10328 ${mat} baseline (${minWall} mm).`);
  }
  if (payload.adjustable_panel_enabled && Number(payload.panel_max_stop_mm || 0) <= Number(payload.panel_min_stop_mm || 0)) {
    issues.push('Adjustable panel max stop must exceed min stop.');
  }
  if (!payload.clinician_signoff) {
    issues.push('Clinician safety sign-off checkbox is required before CAM export.');
  }

  return {
    passed: issues.length === 0,
    issues,
    material_name: matNames[mat] || mat,
    min_wall_mm: minWall,
    is_positive_mold: mat === 'cnc_carve',
    iso_p_class: detail.iso_p_class || 'P4',
    iso_note: `${matNames[mat] || mat} validated baseline: >= ${minWall.toFixed(1)} mm wall thickness with 4-hole M6 distal pyramid mounting boss.`,
  };
}

function buildBinaryStlFromMesh(mesh) {
  const verts = mesh.vertices || [];
  const faces = mesh.faces || [];
  const buf = new ArrayBuffer(84 + faces.length * 50);
  const view = new DataView(buf);
  const header = 'AiP Prosthetic Socket STL (24/7 Edge Export)';
  for (let i = 0; i < Math.min(80, header.length); i += 1) {
    view.setUint8(i, header.charCodeAt(i));
  }
  view.setUint32(80, faces.length, true);
  let offset = 84;
  for (let f = 0; f < faces.length; f += 1) {
    const [ia, ib, ic] = faces[f];
    const a = verts[ia] || [0, 0, 0];
    const b = verts[ib] || [0, 0, 0];
    const c = verts[ic] || [0, 0, 0];
    const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
    const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
    let nx = uy * vz - uz * vy;
    let ny = uz * vx - ux * vz;
    let nz = ux * vy - uy * vx;
    const len = Math.hypot(nx, ny, nz) || 1;
    nx /= len; ny /= len; nz /= len;
    view.setFloat32(offset, nx, true);
    view.setFloat32(offset + 4, ny, true);
    view.setFloat32(offset + 8, nz, true);
    view.setFloat32(offset + 12, a[0], true);
    view.setFloat32(offset + 16, a[1], true);
    view.setFloat32(offset + 20, a[2], true);
    view.setFloat32(offset + 24, b[0], true);
    view.setFloat32(offset + 28, b[1], true);
    view.setFloat32(offset + 32, b[2], true);
    view.setFloat32(offset + 36, c[0], true);
    view.setFloat32(offset + 40, c[1], true);
    view.setFloat32(offset + 44, c[2], true);
    view.setUint16(offset + 48, 0, true);
    offset += 50;
  }
  return new Blob([buf], { type: 'application/octet-stream' });
}

function buildAnnexHtml(detail, build) {
  return `<!DOCTYPE html><html><head><meta charset="utf-8"><title>EU MDR Annex XIII — ${detail.case_code}</title>
<style>body{font-family:Inter,Arial,sans-serif;max-width:820px;margin:32px auto;padding:0 20px;color:#0f172a;line-height:1.5}
h1{color:#0f766e;border-bottom:2px solid #0f766e;padding-bottom:8px}table{width:100%;border-collapse:collapse;margin:16px 0}
td,th{border:1px solid #cbd5e1;padding:8px 10px;text-align:left;font-size:13px}th{background:#f1f5f9}</style></head>
<body><h1>EU MDR (2017/745) Annex XIII — Custom-Made Device Statement</h1>
<p><strong>Case Code:</strong> ${detail.case_code} &bull; <strong>Patient Ref:</strong> ${detail.patient_ref} &bull; <strong>ISO 10328 Class:</strong> ${detail.iso_p_class}</p>
<table><tr><th>Parameter</th><th>Clinical Specification</th></tr>
<tr><td>Amputation / Side</td><td>${detail.amputation_level.toUpperCase()} (${detail.side}) — ${detail.etiology}</td></tr>
<tr><td>Suspension & Liner</td><td>${detail.suspension_type} / ${detail.liner_type} (${detail.liner_thickness_mm} mm)</td></tr>
<tr><td>Prescribing Clinician</td><td>${detail.prescribing_clinician} (${detail.tecnico_ortopedico_id})</td></tr>
<tr><td>Material & Wall Thickness</td><td>${build.material_id} — ${build.wall_thickness_mm} mm (Distal 4-hole M6 Boss)</td></tr>
<tr><td>Compliance</td><td>Custom-made device statement (no CE marking). Archive retention >= 10 years.</td></tr>
</table><p style="font-size:12px;color:#64748b">&copy; 2026 Deepak Kumar — AiP Clinical Studio</p></body></html>`;
}

export async function handleDemoApiRequest(url, options = {}) {
  await ensureSeeded();
  const parsed = new URL(url, 'https://demo.local');
  const path = parsed.pathname;
  const method = (options.method || 'GET').toUpperCase();
  let body = {};
  if (typeof options.body === 'string' && options.body.trim()) {
    try {
      body = JSON.parse(options.body);
    } catch {
      body = {};
    }
  }

  if (path === '/api/auth/status') {
    return { auth_required: false, has_users: true, registration_open: true };
  }
  if (path === '/api/health') {
    return { status: 'ok', service: 'aip-cloud-demo-edge' };
  }
  if (path === '/api/meta/specs') {
    const lang = parsed.searchParams.get('lang') === 'it' ? 'it' : 'en';
    return state.specs[lang];
  }
  if (path === '/api/datasets/summary') {
    return state.datasetsSummary;
  }
  if (path === '/api/cam/slicers') {
    return { engines: [], recommended_engine: 'none', mode: 'edge_demo' };
  }
  if (path === '/api/cases' && method === 'GET') {
    return state.cases;
  }
  if (path === '/api/cases' && method === 'POST') {
    const id = state.nextCaseId++;
    const tplId = body.amputation_level === 'tf' ? 2 : 1;
    const tpl = structuredClone(state.details[tplId]);
    const created = {
      ...tpl,
      ...body,
      id,
      _templateId: tplId,
      case_code: `AIP-2026-${String(id).padStart(3, '0')}`,
      iso_p_class: computeIsoClass(Number(body.weight_kg || 75)),
      status: 'intake',
      meshes: [],
      landmarks: [],
      revisions: [],
      cam_builds: [],
      followups: [],
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    state.details[id] = created;
    syncListItem(id);
    return state.cases[0];
  }

  let m;
  if ((m = path.match(/^\/api\/cases\/(\d+)$/))) {
    const id = Number(m[1]);
    const detail = state.details[id];
    if (!detail) throw new Error(`Case ${id} not found`);
    if (method === 'GET') return detail;
    if (method === 'PATCH') {
      Object.assign(detail, body);
      if (body.weight_kg) detail.iso_p_class = computeIsoClass(Number(body.weight_kg));
      syncListItem(id);
      return state.cases.find((c) => c.id === id);
    }
    if (method === 'DELETE') {
      const code = detail.case_code;
      delete state.details[id];
      state.cases = state.cases.filter((c) => c.id !== id);
      return { deleted: true, case_id: id, case_code: code, files_removed: 0 };
    }
  }

  if ((m = path.match(/^\/api\/cases\/(\d+)\/(upload-scan|generate-sample-scan)$/))) {
    const id = Number(m[1]);
    const detail = state.details[id];
    const tpl = state.details[sourceTemplateId(id)];
    const rawMesh = tpl.meshes.find((x) => x.role === 'raw_up') || tpl.meshes[0];
    detail.meshes = [structuredClone({ ...rawMesh, case_id: id })];
    detail.status = 'scan_ingested';
    syncListItem(id);
    return detail.meshes[0];
  }

  if ((m = path.match(/^\/api\/cases\/(\d+)\/meshes\/([^/]+)\/json$/))) {
    const id = Number(m[1]);
    const role = decodeURIComponent(m[2]);
    const heatmapVs = parsed.searchParams.get('heatmap_vs');
    const srcId = sourceTemplateId(id);
    let key = role;
    if (role === 'final_rp' && heatmapVs === 'canonical_up') key = 'final_rp_vs_canonical_up';
    else if (role === 'final_rp' && heatmapVs === 'ai_rp') key = 'final_rp_vs_ai_rp';
    return fetchDemoJson(`/demo-data/case_${srcId}_mesh_${key}.json`);
  }

  if ((m = path.match(/^\/api\/cases\/(\d+)\/trimline-preview$/))) {
    return fetchDemoJson(`/demo-data/case_${sourceTemplateId(Number(m[1]))}_trimline.json`);
  }
  if ((m = path.match(/^\/api\/cases\/(\d+)\/slice-profile$/))) {
    return fetchDemoJson(`/demo-data/case_${sourceTemplateId(Number(m[1]))}_slices.json`);
  }

  if ((m = path.match(/^\/api\/cases\/(\d+)\/landmarks(\/auto)?$/))) {
    const id = Number(m[1]);
    const detail = state.details[id];
    const tpl = state.details[sourceTemplateId(id)];
    const baseLm = structuredClone(tpl.landmarks[0]);
    if (path.endsWith('/auto')) {
      baseLm.verified_by_clinician = false;
      detail.landmarks = [{ ...baseLm, case_id: id }];
      detail.meshes = structuredClone(tpl.meshes.filter((x) => x.role === 'raw_up' || x.role === 'canonical_up'));
      detail.status = 'registered';
    } else {
      detail.landmarks = [{
        ...(detail.landmarks[0] || baseLm),
        case_id: id,
        landmarks_json: body.landmarks || baseLm.landmarks_json,
        verified_by_clinician: Boolean(body.verified_by_clinician),
      }];
    }
    syncListItem(id);
    return detail.landmarks[0];
  }

  if ((m = path.match(/^\/api\/cases\/(\d+)\/ai-propose$/))) {
    const id = Number(m[1]);
    const detail = state.details[id];
    const tpl = state.details[sourceTemplateId(id)];
    const rev = structuredClone([...(tpl.revisions || [])].reverse()[0]);
    rev.is_approved = false;
    detail.revisions = [{ ...rev, case_id: id }];
    detail.meshes = structuredClone(tpl.meshes.filter((x) => x.role !== 'compiled_shell'));
    detail.status = 'cad_ready';
    syncListItem(id);
    return {
      revision: detail.revisions[0],
      rationale: ['Biomechanical soft-tissue compression & bony-relief priors applied cleanly (Cloud Edge Mode).'],
      uncertainty: { confidence_band: 'moderate', mean_std_mm: 0.42 },
    };
  }

  if ((m = path.match(/^\/api\/cases\/(\d+)\/revisions\/current$/))) {
    const id = Number(m[1]);
    const detail = state.details[id];
    const rev = [...(detail.revisions || [])].reverse()[0] || {};
    Object.assign(rev, {
      zone_params_json: body.zone_params || rev.zone_params_json || {},
      alignment_params_json: body.alignment_params || rev.alignment_params_json || {},
      trimline_params_json: body.trimline_params || rev.trimline_params_json || {},
      brush_strokes_json: body.brush_strokes || [],
      is_approved: Boolean(body.approve),
      approved_by: body.approve ? (body.approved_by || detail.prescribing_clinician) : '',
      delta_metrics_json: {
        ...(rev.delta_metrics_json || {}),
        max_edit_delta_mm: 1.4,
        mean_abs_delta_mm: 0.35,
      },
    });
    detail.revisions = [rev];
    if (body.approve) detail.status = 'cad_approved';
    syncListItem(id);
    return rev;
  }

  if ((m = path.match(/^\/api\/cases\/(\d+)\/cam\/evaluate$/))) {
    const id = Number(m[1]);
    return evaluateIsoGuardrails(state.details[id], body);
  }

  if ((m = path.match(/^\/api\/cases\/(\d+)\/cam\/compile$/))) {
    const id = Number(m[1]);
    const detail = state.details[id];
    const evalRes = evaluateIsoGuardrails(detail, body);
    if (!evalRes.passed) {
      const err = new Error(`ISO 10328 safety check blocked compilation: ${evalRes.issues.join(' ')}`);
      err.status = 422;
      throw err;
    }
    const tpl = state.details[sourceTemplateId(id)];
    const shell = tpl.meshes.find((x) => x.role === 'compiled_shell');
    if (shell && !detail.meshes.some((x) => x.role === 'compiled_shell')) {
      detail.meshes.push(structuredClone({ ...shell, case_id: id }));
    }
    const build = {
      id: state.nextBuildId++,
      case_id: id,
      material_id: body.material_id || 'mjf_pa12',
      wall_thickness_mm: Number(body.wall_thickness_mm || 6.5),
      distal_boss_enabled: body.distal_boss_enabled !== false,
      adjustable_panel_enabled: Boolean(body.adjustable_panel_enabled),
      clinician_signoff: true,
      guardrail_passed: true,
      guardrail_issues_json: [],
      stl_path: `${detail.case_code}.stl`,
      threemf_path: `${detail.case_code}.3mf`,
      annex_xiii_path: `${detail.case_code}_annex.html`,
      dossier_json_path: `${detail.case_code}_dossier.json`,
      slicer_profile_path: `${detail.case_code}.ini`,
      created_at: new Date().toISOString(),
    };
    detail.cam_builds = [...(detail.cam_builds || []), build];
    detail.status = 'cam_ready';
    syncListItem(id);
    return build;
  }

  if ((m = path.match(/^\/api\/cases\/(\d+)\/cam\/builds\/(\d+)\/slice$/))) {
    return {
      status: 'binary_missing',
      message: 'Generated locked ISO 10328 PrusaSlicer .ini profile (install PrusaSlicer locally for G-Code slicing).',
    };
  }
  if ((m = path.match(/^\/api\/cases\/(\d+)\/cam\/builds\/(\d+)\/dispatch$/))) {
    return {
      status: 'central_fab_ready',
      message: 'Verified safety interlock cleanly in Edge Demo mode. Connect local clinic workstation to dispatch directly to LAN printers.',
    };
  }

  if (path === '/api/troubleshoot') {
    return {
      symptom_summary: (body.symptoms || []).join(', ') || 'General socket comfort check',
      recommendations: [
        { zone: 'patellar_tendon_bar / Scarpa', delta_mm: 1.0, explanation: 'Apply targeted relief over bony prominence while preserving total-contact hydrostatic seal.' },
      ],
    };
  }

  if ((m = path.match(/^\/api\/cases\/(\d+)\/followups$/))) {
    const id = Number(m[1]);
    const detail = state.details[id];
    const visit = {
      id: Date.now(),
      visit_number: (detail.followups || []).length + 1,
      socket_stage: 'check_socket',
      scs_score: 8.8,
      peq_score: 82.0,
      daily_wear_hours: 10,
      steps_per_day: 4500,
      symptoms_json: [],
      notes: 'Logged in Cloud Edge session',
      mdc_exceeded: false,
      troubleshooting_advice_json: [],
      created_at: new Date().toISOString(),
    };
    detail.followups = [...(detail.followups || []), visit];
    return visit;
  }

  if ((m = path.match(/^\/api\/cases\/(\d+)\/promote-to-training$/))) {
    return { case_code: state.details[Number(m[1])]?.case_code || 'CASE', status: 'queued_for_local_training' };
  }

  if (path === '/api/datasets/generate-synthetic') {
    return { generated: body.count || 24, status: 'simulated_edge_preview' };
  }
  if (path === '/api/models/train') {
    return { version: 'ssm-edge-demo-v1', cv_p95_mm: 1.18 };
  }

  return { ok: true };
}

export async function downloadDemoFile(path, { defaultFilename = 'download.bin', openInNewTab = false } = {}) {
  await ensureSeeded();
  const m = path.match(/^\/api\/cases\/(\d+)\/cam\/builds\/(\d+)\/download\/([^/?]+)/);
  if (!m) throw new Error('Artifact not available in demo mode');
  const caseId = Number(m[1]);
  const buildId = Number(m[2]);
  const artifact = m[3];
  const detail = state.details[caseId];
  const build = (detail?.cam_builds || []).find((b) => b.id === buildId) || detail?.cam_builds?.[0] || {
    material_id: 'mjf_pa12',
    wall_thickness_mm: 6.5,
  };

  let blob;
  if (artifact === 'annex_xiii') {
    blob = new Blob([buildAnnexHtml(detail, build)], { type: 'text/html;charset=utf-8' });
  } else if (artifact === 'dossier_json') {
    blob = new Blob([JSON.stringify({ case: detail.case_code, patient_ref: detail.patient_ref, build, standard: 'EU MDR 2017/745 Annex XIII' }, null, 2)], { type: 'application/json' });
  } else if (artifact === 'slicer_ini') {
    blob = new Blob([`; AiP Locked ISO 10328 Profile (${build.material_id})\nperimeters = 6\nfill_density = 40%\n`], { type: 'text/plain' });
  } else {
    const mesh = await fetchDemoJson(`/demo-data/case_${sourceTemplateId(caseId)}_mesh_compiled_shell.json`);
    blob = buildBinaryStlFromMesh(mesh);
  }

  const objUrl = URL.createObjectURL(blob);
  if (openInNewTab) {
    window.open(objUrl, '_blank', 'noopener,noreferrer');
  } else {
    const a = document.createElement('a');
    a.href = objUrl;
    a.download = defaultFilename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }
  setTimeout(() => URL.revokeObjectURL(objUrl), 20000);
}
