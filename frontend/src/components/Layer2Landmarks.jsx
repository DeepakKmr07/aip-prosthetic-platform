import React from 'react';
import { CheckCircle2, Crosshair, RotateCw } from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';

export default function Layer2Landmarks({
  activeCase,
  specs,
  landmarks,
  selectedLandmark,
  setSelectedLandmark,
  setToolMode,
  onAutoRegister,
  onVerifyLandmarks,
  busy,
}) {
  const { t } = useI18n();
  const level = activeCase?.amputation_level || 'tt';
  const lmSpecs = specs?.landmarks?.[level] || {};
  const latestLm = [...(activeCase?.landmarks || [])].reverse()[0];
  const regMetrics = latestLm?.registration_metrics_json;

  return (
    <div className="space-y-4">
      <div>
        <span className="text-[10px] font-bold uppercase tracking-wider text-teal-700">{t('l2Eyebrow')}</span>
        <h3 className="text-sm font-bold text-stone-900 mt-0.5">{t('l2Title')}</h3>
        <p className="text-xs text-stone-500 mt-0.5">{t('l2Desc')}</p>
      </div>

      <button
        disabled={busy}
        onClick={onAutoRegister}
        className="w-full py-2.5 rounded-xl bg-teal-700 hover:bg-teal-800 disabled:opacity-50 text-white text-xs font-semibold flex items-center justify-center gap-1.5 shadow-xs transition"
      >
        <RotateCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />
        {t('autoRegisterBtn')}
      </button>

      {regMetrics && (
        <div className="p-3 rounded-xl bg-[#faf8f5] border border-stone-200 grid grid-cols-2 gap-2 text-[11px]">
          <div>
            <span className="text-stone-400 block">{t('canonicalGrid')}</span>
            <strong className="text-stone-900">{regMetrics.canonical_vertex_count} {t('verticesDeg')}</strong>
          </div>
          <div>
            <span className="text-stone-400 block">{t('rlMirroring')}</span>
            <strong className="text-stone-900">{regMetrics.mirrored_from_right ? t('activeRightLimb') : t('nativeLeft')}</strong>
          </div>
          <div>
            <span className="text-stone-400 block">{t('meanResidual')}</span>
            <strong className="text-teal-800">{regMetrics.mean_surface_error_mm} mm</strong>
          </div>
          <div>
            <span className="text-stone-400 block">{t('p95Residual')}</span>
            <strong className="text-teal-800">{regMetrics.p95_surface_error_mm} mm</strong>
          </div>
          {regMetrics.orientation_confidence && (
            <div className="col-span-2 pt-1 border-t border-stone-200/80 flex items-center justify-between gap-2">
              <span className="text-stone-500">{t('orientLabel')}</span>
              <span
                className={`px-2 py-0.5 rounded font-semibold text-[10px] ${
                  regMetrics.requires_anterior_check
                    ? 'bg-amber-100 text-amber-900 border border-amber-300'
                    : 'bg-teal-100 text-teal-900'
                }`}
              >
                {t(`orientConfidence.${regMetrics.orientation_confidence}`) || regMetrics.orientation_confidence}
              </span>
            </div>
          )}
        </div>
      )}

      {/* Landmark List for Interactive 3D Placement */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between text-xs">
          <span className="font-bold text-stone-800">
            {level === 'tt' ? t('ttMarkersTitle') : t('tfMarkersTitle')}
          </span>
          <span className="text-[10px] text-amber-700 font-medium">{t('clickRowHint')}</span>
        </div>

        <div className="space-y-1 max-h-[260px] overflow-y-auto pr-1">
          {Object.entries(lmSpecs).map(([name, info]) => {
            const pt = landmarks?.[name];
            const isSel = selectedLandmark === name;
            return (
              <button
                key={name}
                onClick={() => {
                  setSelectedLandmark(name);
                  setToolMode('landmark');
                }}
                className={`w-full text-left p-2 rounded-lg border text-xs transition flex items-center justify-between gap-2 ${
                  isSel
                    ? 'border-amber-500 bg-amber-50/80'
                    : 'border-stone-200 bg-white hover:bg-stone-50'
                }`}
              >
                <div className="min-w-0">
                  <div className="font-semibold text-stone-900 flex items-center gap-1.5">
                    <Crosshair className={`w-3 h-3 ${isSel ? 'text-amber-600' : 'text-teal-700'}`} />
                    <span className="truncate">{info.label || name}</span>
                  </div>
                  <div className="text-[10px] text-stone-400 truncate">{info.description}</div>
                </div>
                <div className="text-[10px] font-mono text-stone-600 shrink-0">
                  {pt ? `${pt[0].toFixed(0)}, ${pt[1].toFixed(0)}, ${pt[2].toFixed(0)}` : '—'}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {landmarks && (
        <button
          disabled={busy}
          onClick={onVerifyLandmarks}
          className={`w-full py-2 rounded-xl text-xs font-semibold flex items-center justify-center gap-1.5 border transition ${
            latestLm?.verified_by_clinician
              ? 'bg-teal-50 border-teal-300 text-teal-800'
              : 'bg-amber-600 hover:bg-amber-700 border-amber-600 text-white'
          }`}
        >
          <CheckCircle2 className="w-3.5 h-3.5" />
          {latestLm?.verified_by_clinician ? t('landmarksVerifiedBtn') : t('verifySaveLandmarksBtn')}
        </button>
      )}
    </div>
  );
}
