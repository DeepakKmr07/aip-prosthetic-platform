import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Download,
  FileText,
  Printer,
  ShieldCheck,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import { useI18n } from '../i18n/I18nContext';

export default function Layer5CamCompiler({
  activeCase,
  specs,
  localSlicers,
  onEvaluateCam,
  onCompileCam,
  onSliceBuild,
  onDispatchBuild,
  busy,
}) {
  const { lang, t } = useI18n();
  const materials = specs?.materials || {};
  const [materialId, setMaterialId] = useState('mjf_pa12');
  const [wallMm, setWallMm] = useState(6.5);
  const [distalBoss, setDistalBoss] = useState(true);
  const [adjustablePanel, setAdjustablePanel] = useState(false);
  const [minStop, setMinStop] = useState(1.0);
  const [maxStop, setMaxStop] = useState(7.0);
  const [signoff, setSignoff] = useState(false);
  const [preflight, setPreflight] = useState(null);

  // Stage B/C Slicer & Printer Bridge state
  const [protocol, setProtocol] = useState('central_fab');
  const [printerUrl, setPrinterUrl] = useState('http://192.168.1.50');
  const [apiKey, setApiKey] = useState('');
  const [startImmediately, setStartImmediately] = useState(false);
  const [showSafetyModal, setShowSafetyModal] = useState(false);
  const [safetyChecks, setSafetyChecks] = useState({ plate: false, material: false, post: false });
  const [sliceStatus, setSliceStatus] = useState(null);

  const latestBuild = [...(activeCase?.cam_builds || [])].reverse()[0];
  const latestCompiledAsset = [...(activeCase?.meshes || [])].reverse().find((m) => m.role === 'compiled_shell');
  const hwInterface = latestCompiledAsset?.qa_report_json?.hardware_interface;
  const activeMat = materials[materialId];

  useEffect(() => {
    if (!activeCase?.id) return;
    const timer = setTimeout(() => {
      onEvaluateCam({
        material_id: materialId,
        wall_thickness_mm: Number(wallMm),
        distal_boss_enabled: distalBoss,
        adjustable_panel_enabled: adjustablePanel,
        panel_min_stop_mm: Number(minStop),
        panel_max_stop_mm: Number(maxStop),
        clinician_signoff: signoff,
        compile_geometry: false,
      })
        .then(setPreflight)
        .catch(() => {});
    }, 100);
    return () => clearTimeout(timer);
  }, [activeCase?.id, activeCase?.landmarks, lang, materialId, wallMm, distalBoss, adjustablePanel, minStop, maxStop, signoff]);

  const handleMaterialChange = (id) => {
    setMaterialId(id);
    const prof = materials[id];
    if (prof) setWallMm(prof.default_wall_mm);
  };

  const handleTriggerSlice = async () => {
    if (!latestBuild) return;
    const res = await onSliceBuild(latestBuild.id, {
      preferred_engine: localSlicers?.recommended_engine === 'curaengine' ? 'curaengine' : 'prusaslicer',
    });
    if (res) setSliceStatus(res);
  };

  const handleOpenSafetyModal = () => {
    setSafetyChecks({ plate: false, material: false, post: false });
    setShowSafetyModal(true);
  };

  const handleConfirmDispatch = async () => {
    if (!latestBuild) return;
    await onDispatchBuild(latestBuild.id, {
      protocol,
      printer_url: protocol === 'central_fab' ? '' : printerUrl,
      api_key: apiKey,
      start_immediately: protocol === 'central_fab' || protocol === 'bambu_lan' ? false : startImmediately,
      confirmed_build_plate_clear: safetyChecks.plate,
      confirmed_material_verified: safetyChecks.material,
      confirmed_post_processing: safetyChecks.post,
    });
    setShowSafetyModal(false);
  };

  const allChecked = safetyChecks.plate && safetyChecks.material && safetyChecks.post;
  const triggerDownload = async (artifactType, defaultFilename, openInNewTab = false) => {
    if (!activeCase || !latestBuild) return;
    try {
      await api.downloadFile(
        `/api/cases/${activeCase.id}/cam/builds/${latestBuild.id}/download/${artifactType}`,
        { defaultFilename, openInNewTab },
      );
    } catch {
      // Errors surface via server status / browser download feedback
    }
  };

  return (
    <div className="space-y-3.5 select-none">
      <div>
        <span className="text-[10px] font-bold uppercase tracking-wider text-teal-700">{t('l5Eyebrow')}</span>
        <h3 className="text-sm font-bold text-stone-900 mt-0.5">{t('l5Title')}</h3>
      </div>

      <div className="space-y-2.5 text-xs">
        <div>
          <label className="font-semibold text-stone-700 block mb-1">{t('matProcessLabel')}</label>
          <select
            value={materialId}
            onChange={(e) => handleMaterialChange(e.target.value)}
            className="w-full rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs"
          >
            {Object.values(materials).map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
          {activeMat && (
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                  activeMat.clinical_scope === 'definitive'
                    ? 'bg-teal-100 text-teal-900'
                    : activeMat.clinical_scope === 'check_trial'
                    ? 'bg-amber-100 text-amber-900'
                    : 'bg-stone-100 text-stone-800'
                }`}
              >
                {activeMat.clinical_scope === 'definitive'
                  ? t('bioBadgeSafe')
                  : activeMat.clinical_scope === 'check_trial'
                  ? t('bioBadgeCheck')
                  : t('bioBadgeMold')}
              </span>
              {activeMat.infill_pct > 0 && (
                <span className="px-1.5 py-0.5 rounded bg-stone-100 text-stone-600 font-mono text-[10px]">
                  {activeMat.infill_pct}% / {activeMat.layer_height_mm} mm
                </span>
              )}
            </div>
          )}
        </div>

        <div>
          <div className="flex justify-between text-[11px] font-semibold">
            <span>{t('wallThicknessLabel')}</span>
            <span className="font-mono text-teal-800">{Number(wallMm).toFixed(1)} mm</span>
          </div>
          <input
            type="range"
            min="3.0"
            max="10.0"
            step="0.5"
            value={wallMm}
            onChange={(e) => setWallMm(Number(e.target.value))}
            className="w-full accent-teal-700"
          />
          <div className="flex justify-between text-[10px] text-stone-400">
            <span>3.0 mm</span>
            <span>PA12 &ge; 6.0</span>
            <span>PLA &ge; 7.0</span>
            <span>10.0 mm</span>
          </div>
        </div>

        <div className="space-y-1.5 bg-white p-3 rounded-xl border border-stone-200">
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={distalBoss} onChange={(e) => setDistalBoss(e.target.checked)} className="accent-teal-700" />
            <span>{t('distalBossLabel')}</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={adjustablePanel} onChange={(e) => setAdjustablePanel(e.target.checked)} className="accent-teal-700" />
            <span>{t('adjPanelLabel')}</span>
          </label>
          {adjustablePanel && (
            <div className="grid grid-cols-2 gap-2 pt-1 pl-5">
              <div>
                <label className="text-[10px] text-stone-500">{t('minStop')}</label>
                <input type="number" step="0.5" value={minStop} onChange={(e) => setMinStop(Number(e.target.value))} className="w-full border border-stone-300 rounded px-2 py-1 text-xs" />
              </div>
              <div>
                <label className="text-[10px] text-stone-500">{t('maxStop')}</label>
                <input type="number" step="0.5" value={maxStop} onChange={(e) => setMaxStop(Number(e.target.value))} className="w-full border border-stone-300 rounded px-2 py-1 text-xs" />
              </div>
            </div>
          )}
          <label className="flex items-center gap-2 cursor-pointer pt-1 font-semibold text-teal-900">
            <input type="checkbox" checked={signoff} onChange={(e) => setSignoff(e.target.checked)} className="accent-teal-700" />
            <span>{t('clinicianSignoffLabel', { pclass: activeCase?.iso_p_class })}</span>
          </label>
        </div>
      </div>

      {/* Live Guardrail Evaluation Banner */}
      {preflight && (
        <div
          className={`p-3 rounded-xl border text-xs space-y-1.5 ${
            preflight.passed
              ? 'bg-teal-50/80 border-teal-200 text-teal-950'
              : 'bg-amber-50/90 border-amber-200 text-amber-950'
          }`}
        >
          <div className="flex items-center gap-2 font-bold">
            {preflight.passed ? (
              <>
                <CheckCircle2 className="w-4 h-4 text-teal-700 shrink-0" />
                <span>{t('camUnlocked')}</span>
              </>
            ) : (
              <>
                <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0" />
                <span>
                  {preflight.issues.length > 1
                    ? t('camBlockedPlural', { n: preflight.issues.length })
                    : t('camBlocked', { n: preflight.issues.length })}
                </span>
              </>
            )}
          </div>
          {preflight.issues?.length > 0 ? (
            <ul className="space-y-1 text-[11px] pl-1">
              {preflight.issues.map((iss, idx) => (
                <li key={idx}>&times; {iss}</li>
              ))}
            </ul>
          ) : (
            <p className="text-[11px] text-teal-800">{preflight.iso_note}</p>
          )}
        </div>
      )}

      {/* ISO 10993 Biocompatibility & Post-Processing */}
      {activeMat?.post_processing_steps?.length > 0 && (
        <div className="p-2.5 rounded-xl bg-stone-50 border border-stone-200 text-[10px] text-stone-700 space-y-1">
          <div className="font-bold text-stone-800">{t('postProcessTitle')}</div>
          <p className="text-stone-500">{activeMat.biocompatibility_note}</p>
          <ul className="list-disc pl-4 space-y-0.5 text-stone-600">
            {activeMat.post_processing_steps.map((step, i) => (
              <li key={i}>{step}</li>
            ))}
          </ul>
        </div>
      )}

      <button
        disabled={busy || !preflight?.passed}
        onClick={() =>
          onCompileCam({
            material_id: materialId,
            wall_thickness_mm: Number(wallMm),
            distal_boss_enabled: distalBoss,
            adjustable_panel_enabled: adjustablePanel,
            panel_min_stop_mm: Number(minStop),
            panel_max_stop_mm: Number(maxStop),
            clinician_signoff: signoff,
            compile_geometry: true,
          })
        }
        className="w-full py-2.5 rounded-xl bg-teal-700 hover:bg-teal-800 disabled:bg-stone-300 disabled:text-stone-500 text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition"
      >
        <ShieldCheck className="w-4 h-4" />
        {busy ? t('compilingShell') : t('compileBtn')}
      </button>

      {/* Downloads + Offline Slicer + Printer Bridge for Latest Build */}
      {latestBuild && (
        <div className="p-3 rounded-xl bg-white border border-stone-200 space-y-3">
          <div className="flex items-center justify-between text-xs">
            <span className="font-bold text-stone-900">{t('readyPkg')}</span>
            <span className="text-[10px] font-mono text-teal-700">{t('buildLabel')} #{latestBuild.id}</span>
          </div>

          {hwInterface?.bolt_pattern && (
            <div className="text-[10px] bg-stone-50 border border-stone-200 rounded-lg px-2 py-1 text-stone-700">
              <span className="font-semibold">{t('distalHardwareLabel')}</span> {hwInterface.bolt_pattern}
            </div>
          )}

          <div className="grid grid-cols-2 gap-1.5 text-[11px]">
            <button
              type="button"
              onClick={() => triggerDownload('stl', `${activeCase.case_code}_build_${latestBuild.id}.stl`)}
              className="flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg bg-teal-700 hover:bg-teal-800 text-white font-semibold"
            >
              <Download className="w-3.5 h-3.5" /> {t('dlStl')}
            </button>
            <button
              type="button"
              onClick={() => triggerDownload('threemf', `${activeCase.case_code}_build_${latestBuild.id}.3mf`)}
              className="flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg bg-stone-800 hover:bg-stone-900 text-white font-semibold"
            >
              <Download className="w-3.5 h-3.5" /> {t('dl3mf')}
            </button>
            <button
              type="button"
              onClick={() => triggerDownload('annex_xiii', `annex_xiii_${activeCase.case_code}.html`, true)}
              className="flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg bg-amber-50 border border-amber-200 hover:bg-amber-100 text-amber-900 font-semibold"
            >
              <FileText className="w-3.5 h-3.5" /> {t('dlAnnex')}
            </button>
            <button
              type="button"
              onClick={() => triggerDownload('dossier_json', `dossier_${activeCase.case_code}.json`, true)}
              className="flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg bg-stone-100 hover:bg-stone-200 text-stone-800 font-semibold"
            >
              <FileText className="w-3.5 h-3.5" /> {t('dlJson')}
            </button>
          </div>

          {/* Stage B & C: Offline Slicer & Local Printer Bridge */}
          <div className="pt-2 border-t border-stone-200 space-y-2 text-[11px]">
            <div className="font-bold text-stone-800 flex items-center gap-1.5">
              <Cpu className="w-3.5 h-3.5 text-teal-700" /> {t('slicerTitle')}
            </div>
            <div className="text-[10px] text-stone-500">
              {t('slicerDetected')}{' '}
              <span className="font-mono text-stone-700">
                {localSlicers?.recommended_engine && localSlicers.recommended_engine !== 'none'
                  ? localSlicers.recommended_engine
                  : t('slicerNone')}
              </span>
            </div>

            <button
              type="button"
              disabled={busy}
              onClick={handleTriggerSlice}
              className="w-full py-1.5 px-2.5 rounded-lg bg-stone-100 hover:bg-stone-200 text-stone-900 font-semibold border border-stone-300 transition"
            >
              {t('sliceBtn')}
            </button>

            {sliceStatus && (
              <div className="text-[10px] bg-stone-50 border border-stone-200 rounded p-2 text-stone-700">
                {sliceStatus.message}
              </div>
            )}

            <div className="flex flex-wrap gap-1.5">
              {latestBuild.slicer_profile_path && (
                <button
                  type="button"
                  onClick={() => triggerDownload('slicer_ini', `slicer_${activeCase.case_code}.ini`)}
                  className="px-2 py-1 rounded bg-stone-100 hover:bg-stone-200 text-stone-800 font-semibold text-[10px]"
                >
                  {t('dlIni')}
                </button>
              )}
              {latestBuild.gcode_path && (
                <button
                  type="button"
                  onClick={() => triggerDownload('gcode', `${activeCase.case_code}_build_${latestBuild.id}.gcode`)}
                  className="px-2 py-1 rounded bg-teal-100 hover:bg-teal-200 text-teal-900 font-semibold text-[10px]"
                >
                  {t('dlGcode')}
                </button>
              )}
              {latestBuild.fab_bundle_path && (
                <button
                  type="button"
                  onClick={() =>
                    triggerDownload(
                      latestBuild.fab_bundle_path.endsWith('.zip') ? 'central_fab_zip' : 'bambu_3mf',
                      latestBuild.fab_bundle_path.endsWith('.zip')
                        ? `${activeCase.case_code}_central_fab.zip`
                        : `${activeCase.case_code}.gcode.3mf`,
                    )
                  }
                  className="px-2 py-1 rounded bg-amber-100 hover:bg-amber-200 text-amber-950 font-semibold text-[10px]"
                >
                  {latestBuild.fab_bundle_path.endsWith('.zip') ? t('dlFabZip') : t('dlBambu3mf')}
                </button>
              )}
            </div>

            <div>
              <label className="text-[10px] font-semibold text-stone-600 block mb-1">{t('dispatchTargetLabel')}</label>
              <select
                value={protocol}
                onChange={(e) => setProtocol(e.target.value)}
                className="w-full rounded-lg border border-stone-300 bg-white px-2 py-1 text-[11px]"
              >
                {Object.entries(t('printerProtocols') || {}).map(([k, lbl]) => (
                  <option key={k} value={k}>
                    {lbl}
                  </option>
                ))}
              </select>
            </div>

            {protocol !== 'central_fab' && (
              <div className="space-y-1.5">
                <input
                  value={printerUrl}
                  onChange={(e) => setPrinterUrl(e.target.value)}
                  placeholder={t('printerUrlLabel')}
                  className="w-full rounded border border-stone-300 px-2 py-1 text-[11px] font-mono"
                />
                <input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder={t('printerKeyLabel')}
                  className="w-full rounded border border-stone-300 px-2 py-1 text-[11px]"
                />
                {protocol !== 'bambu_lan' && (
                  <label className="flex items-center gap-1.5 text-[10px] text-stone-600 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={startImmediately}
                      onChange={(e) => setStartImmediately(e.target.checked)}
                      className="accent-teal-700"
                    />
                    <span>{t('startPrintToggle')}</span>
                  </label>
                )}
              </div>
            )}

            <button
              type="button"
              disabled={busy}
              onClick={handleOpenSafetyModal}
              className="w-full py-2 px-3 rounded-lg bg-stone-900 hover:bg-stone-800 text-white font-semibold flex items-center justify-center gap-1.5 transition"
            >
              <Printer className="w-3.5 h-3.5" /> {t('dispatchBtn')}
            </button>
          </div>
        </div>
      )}

      {/* Mandatory Safety Interlock Modal */}
      {showSafetyModal && (
        <div className="fixed inset-0 z-50 bg-stone-900/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-stone-200 max-w-md w-full p-5 shadow-xl space-y-4">
            <div className="flex items-center justify-between border-b border-stone-200 pb-2.5">
              <div className="flex items-center gap-2 text-sm font-bold text-stone-900">
                <ShieldCheck className="w-4 h-4 text-teal-700" />
                <span>{t('safetyModalTitle')}</span>
              </div>
              <button type="button" onClick={() => setShowSafetyModal(false)} className="text-stone-400 hover:text-stone-700">
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-2.5 text-xs text-stone-700">
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={safetyChecks.plate}
                  onChange={(e) => setSafetyChecks({ ...safetyChecks, plate: e.target.checked })}
                  className="accent-teal-700 mt-0.5"
                />
                <span>{t('safetyCheck1')}</span>
              </label>
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={safetyChecks.material}
                  onChange={(e) => setSafetyChecks({ ...safetyChecks, material: e.target.checked })}
                  className="accent-teal-700 mt-0.5"
                />
                <span>{t('safetyCheck2')}</span>
              </label>
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={safetyChecks.post}
                  onChange={(e) => setSafetyChecks({ ...safetyChecks, post: e.target.checked })}
                  className="accent-teal-700 mt-0.5"
                />
                <span>{t('safetyCheck3')}</span>
              </label>
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-stone-200">
              <button type="button" onClick={() => setShowSafetyModal(false)} className="px-3 py-1.5 rounded-lg text-xs text-stone-600 hover:bg-stone-100">
                {t('cancel')}
              </button>
              <button
                type="button"
                disabled={!allChecked || busy}
                onClick={handleConfirmDispatch}
                className="px-4 py-1.5 rounded-lg text-xs font-semibold bg-teal-700 hover:bg-teal-800 disabled:bg-stone-300 text-white"
              >
                {t('confirmDispatchBtn')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
