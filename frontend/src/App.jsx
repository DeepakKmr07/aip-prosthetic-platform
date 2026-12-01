import React, { Suspense, lazy, useCallback, useEffect, useState } from 'react';
import { Database, Globe, ShieldAlert } from 'lucide-react';
import { api } from './api/client';
import Layer1Intake from './components/Layer1Intake';
import Layer2Landmarks from './components/Layer2Landmarks';
import Layer3AiCopilot from './components/Layer3AiCopilot';
import Layer4CadStudio from './components/Layer4CadStudio';
import Layer5CamCompiler from './components/Layer5CamCompiler';
import Layer6Outcomes from './components/Layer6Outcomes';
import SidebarCases from './components/SidebarCases';
import { useI18n } from './i18n/I18nContext';

const Viewport3D = lazy(() => import('./components/Viewport3D'));
const DataAiLabModal = lazy(() => import('./components/DataAiLabModal'));

export default function App() {
  const { lang, setLang, t } = useI18n();
  const [specs, setSpecs] = useState(null);
  const [cases, setCases] = useState([]);
  const [activeCaseId, setActiveCaseId] = useState(null);
  const [activeCase, setActiveCase] = useState(null);
  const [activeLayer, setActiveLayer] = useState(4);

  const [viewMode, setViewMode] = useState('heatmap_up');
  const [toolMode, setToolMode] = useState('orbit');
  const [primaryMeshPayload, setPrimaryMeshPayload] = useState(null);
  const [ghostMeshPayload, setGhostMeshPayload] = useState(null);
  const [trimlinePoints, setTrimlinePoints] = useState([]);
  const [sliceProfile, setSliceProfile] = useState([]);

  // Layer 2 interactive landmark state
  const [landmarks, setLandmarks] = useState(null);
  const [selectedLandmark, setSelectedLandmark] = useState(null);

  // Layer 3 & 4 interactive CAD state
  const [aiRationale, setAiRationale] = useState([]);
  const [aiUncertainty, setAiUncertainty] = useState(null);
  const [zoneParams, setZoneParams] = useState({});
  const [alignmentParams, setAlignmentParams] = useState({});
  const [trimlineParams, setTrimlineParams] = useState({});
  const [brushStrokes, setBrushStrokes] = useState([]);
  const [brushMode, setBrushMode] = useState('sculpt');
  const [brushRadius, setBrushRadius] = useState(22);
  const [brushDisplacement, setBrushDisplacement] = useState(-1.5);

  // Data/AI Lab & status
  const [datasetsSummary, setDatasetsSummary] = useState(null);
  const [localSlicers, setLocalSlicers] = useState(null);
  const [showDataLab, setShowDataLab] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loadingMesh, setLoadingMesh] = useState(false);
  const [toast, setToast] = useState(null);

  const notify = (text, isError = false) => {
    setToast({ text, isError });
    setTimeout(() => setToast(null), 4500);
  };

  const loadBootstrap = useCallback(async () => {
    const [sp, list, ds, sl] = await Promise.all([
      api.getSpecs(lang),
      api.listCases(),
      api.getDatasetsSummary(),
      api.getLocalSlicers().catch(() => null),
    ]);
    setSpecs(sp);
    setCases(list);
    setDatasetsSummary(ds);
    setLocalSlicers(sl);
    if (list.length > 0 && !activeCaseId) {
      setActiveCaseId(list[0].id);
    }
  }, [activeCaseId, lang]);

  useEffect(() => {
    loadBootstrap().catch((err) => notify(err.message, true));
  }, []);

  // Refresh localized specs when language changes
  useEffect(() => {
    api.getSpecs(lang).then(setSpecs).catch(() => {});
  }, [lang]);

  const refreshActiveCase = useCallback(async (id = activeCaseId) => {
    if (!id) return;
    const detail = await api.getCase(id);
    setActiveCase(detail);

    const latestLm = [...(detail.landmarks || [])].reverse()[0];
    setLandmarks(latestLm ? latestLm.landmarks_json : null);

    const latestRev = [...(detail.revisions || [])].reverse()[0];
    if (latestRev) {
      setZoneParams(latestRev.zone_params_json || {});
      setAlignmentParams(latestRev.alignment_params_json || {});
      setTrimlineParams(latestRev.trimline_params_json || {});
      setBrushStrokes(latestRev.brush_strokes_json || []);
    } else {
      setZoneParams({});
      setAlignmentParams({});
      setTrimlineParams({});
      setBrushStrokes([]);
    }

    // Choose smartest available viewMode if current mode isn't stored on case
    const roles = new Set((detail.meshes || []).map((m) => m.role));
    if (!roles.has('final_rp') && (viewMode === 'heatmap_up' || viewMode === 'heatmap_ai' || viewMode === 'final_rp')) {
      if (roles.has('canonical_up')) setViewMode('canonical_up');
      else if (roles.has('raw_up')) setViewMode('raw_up');
    }

    const list = await api.listCases();
    setCases(list);
  }, [activeCaseId, viewMode]);

  useEffect(() => {
    if (activeCaseId) {
      refreshActiveCase(activeCaseId).catch((err) => notify(err.message, true));
    }
  }, [activeCaseId]);

  // Fetch 3D geometry payload whenever activeCase or viewMode updates
  const loadViewportMesh = useCallback(async (detail = activeCase, mode = viewMode) => {
    if (!detail) return;
    const roles = new Set((detail.meshes || []).map((m) => m.role));
    let targetRole = mode;
    let heatmapVs = null;
    if (mode === 'heatmap_up') {
      targetRole = 'final_rp';
      heatmapVs = 'canonical_up';
    } else if (mode === 'heatmap_ai') {
      targetRole = 'final_rp';
      heatmapVs = 'ai_rp';
    }

    if (!roles.has(targetRole)) {
      if (roles.has('canonical_up')) targetRole = 'canonical_up';
      else if (roles.has('raw_up')) targetRole = 'raw_up';
      else {
        setPrimaryMeshPayload(null);
        setGhostMeshPayload(null);
        setTrimlinePoints([]);
        return;
      }
      heatmapVs = null;
    }

    setLoadingMesh(true);
    try {
      const meshData = await api.getMeshJson(detail.id, targetRole, heatmapVs);
      setPrimaryMeshPayload(meshData);

      if (roles.has('canonical_up') && targetRole !== 'canonical_up') {
        const ghost = await api.getMeshJson(detail.id, 'canonical_up');
        setGhostMeshPayload(ghost);
      } else {
        setGhostMeshPayload(null);
      }

      if (roles.has('final_rp')) {
        const [trimRes, sliceRes] = await Promise.all([
          api.getTrimlinePreview(detail.id).catch(() => ({ points: [] })),
          api.getSliceProfile(detail.id).catch(() => ({ rings: [] })),
        ]);
        setTrimlinePoints(trimRes.points || []);
        setSliceProfile(sliceRes.rings || []);
      } else {
        setTrimlinePoints([]);
        setSliceProfile([]);
      }
    } finally {
      setLoadingMesh(false);
    }
  }, [activeCase, viewMode]);

  useEffect(() => {
    if (activeCase) {
      loadViewportMesh(activeCase, viewMode).catch(() => {});
    }
  }, [activeCase, viewMode]);

  // Action handlers
  const handleCreateCase = async (payload) => {
    const created = await api.createCase(payload);
    setActiveCaseId(created.id);
    setActiveLayer(1);
    setViewMode('raw_up');
    await refreshActiveCase(created.id);
    notify(t('toastCreated', { code: created.case_code }));
  };

  const handleDeleteCase = async (caseId) => {
    setBusy(true);
    try {
      const res = await api.deleteCase(caseId);
      const list = await api.listCases();
      setCases(list);
      if (activeCaseId === caseId) {
        const nextId = list[0]?.id ?? null;
        setActiveCaseId(nextId);
        if (!nextId) {
          setActiveCase(null);
          setPrimaryMeshPayload(null);
          setGhostMeshPayload(null);
        }
      }
      notify(t('toastDeletedCase', { code: res.case_code, n: res.files_removed }));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleUploadScan = async (file, autoRepair) => {
    setBusy(true);
    try {
      await api.uploadScan(activeCase.id, file, autoRepair);
      setViewMode('raw_up');
      await refreshActiveCase(activeCase.id);
      notify(t('toastUploaded', { name: file.name }));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleGenerateSample = async (payload) => {
    setBusy(true);
    try {
      await api.generateSampleScan(activeCase.id, payload);
      setViewMode('raw_up');
      await refreshActiveCase(activeCase.id);
      notify(t('toastSample'));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateIntake = async (patch) => {
    try {
      await api.updateCase(activeCase.id, patch);
      await refreshActiveCase(activeCase.id);
      notify(t('toastIntake'));
    } catch (e) {
      notify(e.message, true);
    }
  };

  const handleAutoRegister = async () => {
    setBusy(true);
    try {
      await api.autoLandmarks(activeCase.id);
      setViewMode('canonical_up');
      await refreshActiveCase(activeCase.id);
      notify(t('toastRegistered'));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleLandmarkClick = async (name, pt) => {
    const nextLm = { ...(landmarks || {}), [name]: pt };
    setLandmarks(nextLm);
    try {
      await api.saveLandmarks(activeCase.id, { landmarks: nextLm, verified_by_clinician: true });
      await refreshActiveCase(activeCase.id);
      const dispName = specs?.landmarks?.[activeCase.amputation_level]?.[name]?.label || name;
      notify(t('toastLandmarkMoved', { name: dispName }));
    } catch (e) {
      notify(e.message, true);
    }
  };

  const handleVerifyLandmarks = async () => {
    if (!landmarks) return;
    setBusy(true);
    try {
      await api.saveLandmarks(activeCase.id, { landmarks, verified_by_clinician: true });
      await refreshActiveCase(activeCase.id);
      notify(t('toastLandmarksVerified'));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleRunAiPropose = async (preferredTier) => {
    setBusy(true);
    try {
      const res = await api.aiPropose(activeCase.id, preferredTier, lang);
      setAiRationale(res.rationale || []);
      setAiUncertainty(res.uncertainty_rmse_mm);
      setViewMode('heatmap_up');
      await refreshActiveCase(activeCase.id);
      notify(t('toastAiReady', { tier: res.revision.ai_tier_used }));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleSaveCad = async (payload) => {
    setBusy(true);
    try {
      await api.updateCadRevision(activeCase.id, payload);
      await refreshActiveCase(activeCase.id);
      if (payload.approve) notify(t('toastCadApproved'));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleBrushStroke = async (clinPt) => {
    if (!activeCase || toolMode !== 'brush') return;
    const stroke = {
      center: clinPt,
      radius_mm: Number(brushRadius),
      displacement_mm: brushMode === 'smooth' ? 0.0 : Number(brushDisplacement),
      mode: brushMode,
    };
    const nextStrokes = [...brushStrokes, stroke];
    setBrushStrokes(nextStrokes);
    await handleSaveCad({
      zone_params: zoneParams,
      alignment_params: alignmentParams,
      trimline_params: trimlineParams,
      brush_strokes: nextStrokes,
      approve: false,
    });
  };

  const handleClearBrushStrokes = async () => {
    setBrushStrokes([]);
    await handleSaveCad({
      zone_params: zoneParams,
      alignment_params: alignmentParams,
      trimline_params: trimlineParams,
      brush_strokes: [],
      approve: false,
    });
  };

  const handleCompileCam = async (payload) => {
    setBusy(true);
    try {
      await api.compileCam(activeCase.id, { ...payload, lang });
      setViewMode('compiled_shell');
      await refreshActiveCase(activeCase.id);
      notify(t('toastCamCompiled'));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleSliceBuild = async (buildId, payload) => {
    setBusy(true);
    try {
      const res = await api.sliceBuild(activeCase.id, buildId, { ...payload, lang });
      await refreshActiveCase(activeCase.id);
      notify(t('toastSliced', { msg: res.message }));
      return res;
    } catch (e) {
      notify(e.message, true);
      return null;
    } finally {
      setBusy(false);
    }
  };

  const handleDispatchBuild = async (buildId, payload) => {
    setBusy(true);
    try {
      const res = await api.dispatchBuild(activeCase.id, buildId, { ...payload, lang });
      await refreshActiveCase(activeCase.id);
      notify(t('toastDispatched', { msg: res.message }));
      return res;
    } catch (e) {
      notify(e.message, true);
      return null;
    } finally {
      setBusy(false);
    }
  };

  const handleLogFollowup = async (formData) => {
    setBusy(true);
    try {
      formData.append('lang', lang);
      await api.logFollowup(activeCase.id, formData);
      await refreshActiveCase(activeCase.id);
      notify(t('toastFollowup'));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleApplySuggestedDeltas = async (deltas) => {
    const nextZones = { ...zoneParams };
    const nextTrim = { ...trimlineParams };
    for (const [k, dv] of Object.entries(deltas)) {
      if (k === 'trimline_posterior_delta_pct') {
        nextTrim.posterior_height_pct = Math.max(55, (nextTrim.posterior_height_pct ?? 76) + dv);
      } else if (k === 'trimline_medial_delta_pct') {
        nextTrim.medial_height_pct = Math.max(55, (nextTrim.medial_height_pct ?? 86) + dv);
      } else {
        nextZones[k] = Number(((nextZones[k] ?? 0) + dv).toFixed(2));
      }
    }
    setZoneParams(nextZones);
    setTrimlineParams(nextTrim);
    setActiveLayer(4);
    setViewMode('heatmap_ai');
    await handleSaveCad({
      zone_params: nextZones,
      alignment_params: alignmentParams,
      trimline_params: nextTrim,
      brush_strokes: brushStrokes,
      approve: false,
    });
    notify(t('toastAppliedDiag'));
  };

  const handlePromoteToTraining = async (scsScore) => {
    setBusy(true);
    try {
      const res = await api.promoteToTraining(activeCase.id, scsScore);
      const ds = await api.getDatasetsSummary();
      setDatasetsSummary(ds);
      notify(t('toastPromoted', { code: res.pair_code, status: res.status }));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleGenerateSynthetic = async (payload) => {
    setBusy(true);
    try {
      const res = await api.generateSyntheticDataset(payload);
      setDatasetsSummary(await api.getDatasetsSummary());
      notify(t('toastGenSyn', { n: res.generated, lvl: res.amputation_level.toUpperCase() }));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleImportArchivePair = async (fd) => {
    setBusy(true);
    try {
      const res = await api.importArchivePair(fd);
      setDatasetsSummary(await api.getDatasetsSummary());
      notify(t('toastImportedPair', { code: res.pair_code }));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const handleTrainModel = async (payload) => {
    setBusy(true);
    try {
      const res = await api.trainModel(payload);
      setDatasetsSummary(await api.getDatasetsSummary());
      notify(t('toastTrained', { ver: res.version, p95: res.cv_p95_mm }));
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  const layersList = t('layers');

  return (
    <div className="min-h-screen flex flex-col bg-[#faf8f5] text-slate-900">
      {/* Header Bar */}
      <header className="sticky top-0 z-30 bg-[#faf8f5]/95 backdrop-blur-md border-b border-stone-200 px-4 py-2.5">
        <div className="max-w-[1600px] mx-auto flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex items-center justify-center w-8 h-8 rounded-lg bg-teal-700 text-white font-bold text-sm shadow-xs">
              AiP
            </span>
            <div>
              <h1 className="text-sm sm:text-base font-bold text-stone-900 leading-tight">
                {t('appTitle')}
              </h1>
              <p className="text-[11px] text-stone-500">
                {t('appSubtitle')}
              </p>
            </div>
          </div>

          {/* 6-Layer Pipeline Stepper */}
          <nav className="flex flex-wrap items-center gap-1">
            {layersList.map((l) => (
              <button
                key={l.num}
                onClick={() => {
                  setActiveLayer(l.num);
                  if (l.num !== 2 && l.num !== 4) setToolMode('orbit');
                }}
                className={`px-2.5 py-1.5 rounded-full text-[11px] font-semibold transition ${
                  activeLayer === l.num
                    ? 'bg-teal-700 text-white shadow-xs'
                    : 'bg-white border border-stone-200 text-stone-700 hover:bg-stone-100'
                }`}
              >
                {l.title}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-2">
            {/* Bilingual EN / IT Switcher */}
            <div className="inline-flex items-center rounded-full bg-white border border-stone-200 p-0.5 shadow-2xs" role="group" aria-label="Language">
              <Globe className="w-3.5 h-3.5 text-stone-500 ml-2 mr-1" />
              <button
                type="button"
                onClick={() => setLang('en')}
                className={`px-2.5 py-1 rounded-full text-[11px] font-bold transition ${
                  lang === 'en' ? 'bg-teal-700 text-white' : 'text-stone-600 hover:text-stone-900'
                }`}
              >
                EN
              </button>
              <button
                type="button"
                onClick={() => setLang('it')}
                className={`px-2.5 py-1 rounded-full text-[11px] font-bold transition ${
                  lang === 'it' ? 'bg-teal-700 text-white' : 'text-stone-600 hover:text-stone-900'
                }`}
              >
                IT
              </button>
            </div>

            <button
              onClick={() => setShowDataLab(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-amber-100 hover:bg-amber-200 text-amber-950 border border-amber-300 text-xs font-semibold transition"
            >
              <Database className="w-3.5 h-3.5" /> {t('dataLabBtn')}
            </button>
          </div>
        </div>
      </header>

      {/* Main 3-Column Clinical Workspace */}
      <main className="flex-1 max-w-[1600px] w-full mx-auto p-3 sm:p-4 flex flex-col lg:flex-row gap-3.5 min-h-0">
        <SidebarCases
          cases={cases}
          activeCaseId={activeCaseId}
          onSelectCase={(id) => {
            setActiveCaseId(id);
            setToolMode('orbit');
          }}
          onCreateCase={handleCreateCase}
          onDeleteCase={handleDeleteCase}
        />

        {/* Center 3D CAD Viewport (Code-Split Lazy Load) */}
        <section className="flex-1 min-w-0 min-h-[460px] lg:h-[calc(100vh-100px)]">
          <Suspense
            fallback={
              <div className="h-full bg-[#f4f1eb] rounded-2xl border border-stone-200 flex items-center justify-center text-xs font-semibold text-teal-800">
                {t('updatingGeom')}
              </div>
            }
          >
            <Viewport3D
              activeCase={activeCase}
              specs={specs}
              viewMode={viewMode}
              setViewMode={setViewMode}
              primaryMeshPayload={primaryMeshPayload}
              ghostMeshPayload={ghostMeshPayload}
              landmarks={landmarks}
              selectedLandmark={selectedLandmark}
              trimlinePoints={trimlinePoints}
              toolMode={toolMode}
              setToolMode={setToolMode}
              onLandmarkClick={handleLandmarkClick}
              onBrushStroke={handleBrushStroke}
              brushRadius={brushRadius}
              brushDisplacement={brushDisplacement}
              loadingMesh={loadingMesh}
            />
          </Suspense>
        </section>

        {/* Right Layer Control Panel */}
        <aside className="w-full lg:w-[390px] shrink-0 bg-white rounded-2xl border border-stone-200 shadow-sm p-4 overflow-y-auto lg:h-[calc(100vh-100px)]">
          {!activeCase ? (
            <div className="text-xs text-stone-500 p-4 text-center">{t('selectCasePrompt')}</div>
          ) : (
            <>
              {activeLayer === 1 && (
                <Layer1Intake
                  activeCase={activeCase}
                  onUploadScan={handleUploadScan}
                  onGenerateSample={handleGenerateSample}
                  onUpdateIntake={handleUpdateIntake}
                  busy={busy}
                />
              )}
              {activeLayer === 2 && (
                <Layer2Landmarks
                  activeCase={activeCase}
                  specs={specs}
                  landmarks={landmarks}
                  selectedLandmark={selectedLandmark}
                  setSelectedLandmark={setSelectedLandmark}
                  setToolMode={setToolMode}
                  onAutoRegister={handleAutoRegister}
                  onVerifyLandmarks={handleVerifyLandmarks}
                  busy={busy}
                />
              )}
              {activeLayer === 3 && (
                <Layer3AiCopilot
                  activeCase={activeCase}
                  datasetsSummary={datasetsSummary}
                  aiRationale={aiRationale}
                  aiUncertainty={aiUncertainty}
                  onRunAiPropose={handleRunAiPropose}
                  onOpenDataLab={() => setShowDataLab(true)}
                  busy={busy}
                />
              )}
              {activeLayer === 4 && (
                <Layer4CadStudio
                  activeCase={activeCase}
                  specs={specs}
                  zoneParams={zoneParams}
                  setZoneParams={setZoneParams}
                  alignmentParams={alignmentParams}
                  setAlignmentParams={setAlignmentParams}
                  trimlineParams={trimlineParams}
                  setTrimlineParams={setTrimlineParams}
                  brushStrokes={brushStrokes}
                  onClearBrushStrokes={handleClearBrushStrokes}
                  brushMode={brushMode}
                  setBrushMode={setBrushMode}
                  brushRadius={brushRadius}
                  setBrushRadius={setBrushRadius}
                  brushDisplacement={brushDisplacement}
                  setBrushDisplacement={setBrushDisplacement}
                  setToolMode={setToolMode}
                  sliceProfile={sliceProfile}
                  onSaveCad={handleSaveCad}
                  busy={busy}
                />
              )}
              {activeLayer === 5 && (
                <Layer5CamCompiler
                  activeCase={activeCase}
                  specs={specs}
                  localSlicers={localSlicers}
                  onEvaluateCam={(p) => api.evaluateCam(activeCase.id, { ...p, lang })}
                  onCompileCam={handleCompileCam}
                  onSliceBuild={handleSliceBuild}
                  onDispatchBuild={handleDispatchBuild}
                  busy={busy}
                />
              )}
              {activeLayer === 6 && (
                <Layer6Outcomes
                  activeCase={activeCase}
                  specs={specs}
                  onLogFollowup={handleLogFollowup}
                  onApplySuggestedDeltas={handleApplySuggestedDeltas}
                  onPromoteToTraining={handlePromoteToTraining}
                  busy={busy}
                />
              )}
            </>
          )}
        </aside>
      </main>

      {showDataLab && (
        <Suspense fallback={null}>
          <DataAiLabModal
            open={showDataLab}
            onClose={() => setShowDataLab(false)}
            summary={datasetsSummary}
            onGenerateSynthetic={handleGenerateSynthetic}
            onImportArchivePair={handleImportArchivePair}
            onTrainModel={handleTrainModel}
            busy={busy}
          />
        </Suspense>
      )}

      <footer className="border-t border-stone-200 bg-white/80 px-4 py-1.5 text-center text-[11px] text-stone-500">
        {t('copyrightNotice')}
      </footer>

      {toast && (
        <div
          className={`fixed top-16 right-4 z-50 px-4 py-2.5 rounded-xl shadow-lg text-xs font-semibold flex items-center gap-2 border pointer-events-none ${
            toast.isError
              ? 'bg-red-900 text-white border-red-700'
              : 'bg-stone-900 text-white border-stone-700'
          }`}
        >
          {toast.isError && <ShieldAlert className="w-4 h-4 text-amber-300" />}
          <span>{toast.text}</span>
        </div>
      )}
    </div>
  );
}
