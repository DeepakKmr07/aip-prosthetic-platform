import React, { useState } from 'react';
import { CheckCircle2, Paintbrush, RotateCcw, Scissors, Sliders } from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';

export default function Layer4CadStudio({
  activeCase,
  specs,
  zoneParams,
  setZoneParams,
  alignmentParams,
  setAlignmentParams,
  trimlineParams,
  setTrimlineParams,
  brushStrokes,
  onClearBrushStrokes,
  brushMode,
  setBrushMode,
  brushRadius,
  setBrushRadius,
  brushDisplacement,
  setBrushDisplacement,
  setToolMode,
  sliceProfile,
  onSaveCad,
  busy,
}) {
  const { t } = useI18n();
  const [subTab, setSubTab] = useState('zones'); // 'zones' | 'trimline' | 'brush'
  const level = activeCase?.amputation_level || 'tt';
  const zoneSpecs = specs?.zones?.[level] || {};
  const latestRev = [...(activeCase?.revisions || [])].reverse()[0];
  const delta = latestRev?.delta_metrics_json || {};

  const updateZone = (key, val) => {
    const next = { ...zoneParams, [key]: Number(val) };
    setZoneParams(next);
  };

  const commitSlider = (nextZones = zoneParams, nextAlign = alignmentParams, nextTrim = trimlineParams) => {
    onSaveCad({
      zone_params: nextZones,
      alignment_params: nextAlign,
      trimline_params: nextTrim,
      brush_strokes: brushStrokes,
      approve: false,
    });
  };

  return (
    <div className="space-y-3.5 select-none">
      <div>
        <span className="text-[10px] font-bold uppercase tracking-wider text-teal-700">{t('l4Eyebrow')}</span>
        <h3 className="text-sm font-bold text-stone-900 mt-0.5">{t('l4Title')}</h3>
      </div>

      {/* Sub-navigation */}
      <div className="grid grid-cols-3 gap-1 bg-stone-100 p-1 rounded-xl text-[11px] font-semibold">
        <button
          onClick={() => setSubTab('zones')}
          className={`py-1.5 rounded-lg flex items-center justify-center gap-1 transition ${
            subTab === 'zones' ? 'bg-white text-teal-800 shadow-xs' : 'text-stone-600'
          }`}
        >
          <Sliders className="w-3 h-3" /> {t('subZones')}
        </button>
        <button
          onClick={() => setSubTab('trimline')}
          className={`py-1.5 rounded-lg flex items-center justify-center gap-1 transition ${
            subTab === 'trimline' ? 'bg-white text-teal-800 shadow-xs' : 'text-stone-600'
          }`}
        >
          <Scissors className="w-3 h-3" /> {t('subBrim')}
        </button>
        <button
          onClick={() => {
            setSubTab('brush');
            setToolMode('brush');
          }}
          className={`py-1.5 rounded-lg flex items-center justify-center gap-1 transition ${
            subTab === 'brush' ? 'bg-white text-teal-800 shadow-xs' : 'text-stone-600'
          }`}
        >
          <Paintbrush className="w-3 h-3" /> {t('subBrush')}
        </button>
      </div>

      {subTab === 'zones' && (
        <div className="space-y-2.5 max-h-[270px] overflow-y-auto pr-1">
          {Object.entries(zoneSpecs).map(([key, spec]) => {
            const val = zoneParams?.[key] ?? spec.default;
            const aiVal = latestRev?.ai_zone_params_json?.[key];
            return (
              <div key={key} className="p-2.5 rounded-xl bg-white border border-stone-200">
                <div className="flex justify-between items-center text-[11px] mb-1">
                  <span className="font-semibold text-stone-800">{spec.label}</span>
                  <span className="font-mono font-bold text-teal-800">
                    {val > 0 && spec.unit === 'mm' ? '+' : ''}
                    {Number(val).toFixed(1)} {spec.unit}
                  </span>
                </div>
                <input
                  type="range"
                  min={spec.min}
                  max={spec.max}
                  step={0.5}
                  value={val}
                  onChange={(e) => updateZone(key, e.target.value)}
                  onMouseUp={(e) => commitSlider({ ...zoneParams, [key]: Number(e.target.value) })}
                  onTouchEnd={(e) => commitSlider({ ...zoneParams, [key]: Number(e.target.value) })}
                  className="w-full accent-teal-700 cursor-pointer"
                />
                <div className="flex justify-between text-[10px] text-stone-400">
                  <span>{spec.min}{spec.unit}</span>
                  {aiVal !== undefined && <span>{t('aiBaseline')} {aiVal}{spec.unit}</span>}
                  <span>{spec.max}{spec.unit}</span>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {subTab === 'trimline' && (
        <div className="space-y-3">
          <div className="p-3 rounded-xl bg-white border border-stone-200 space-y-2.5">
            <div className="text-xs font-bold text-stone-800">{t('brimTitle')}</div>
            {[
              ['anterior_height_pct', t('antHeight')],
              ['lateral_height_pct', t('latHeight')],
              ['posterior_height_pct', t('postHeight')],
              ['medial_height_pct', t('medHeight')],
            ].map(([k, lbl]) => {
              const v = trimlineParams?.[k] ?? 88;
              return (
                <div key={k}>
                  <div className="flex justify-between text-[11px]">
                    <span className="text-stone-700">{lbl}</span>
                    <span className="font-mono font-bold text-amber-700">{v}%</span>
                  </div>
                  <input
                    type="range"
                    min="55"
                    max="100"
                    step="1"
                    value={v}
                    onChange={(e) => setTrimlineParams({ ...trimlineParams, [k]: Number(e.target.value) })}
                    onMouseUp={(e) => commitSlider(zoneParams, alignmentParams, { ...trimlineParams, [k]: Number(e.target.value) })}
                    className="w-full accent-amber-600"
                  />
                </div>
              );
            })}
          </div>

          <div className="p-3 rounded-xl bg-white border border-stone-200 space-y-2.5">
            <div className="text-xs font-bold text-stone-800">{t('alignTitle')}</div>
            <div>
              <div className="flex justify-between text-[11px]">
                <span>{t('initialFlexion')}</span>
                <span className="font-mono font-bold text-teal-800">{alignmentParams?.flexion_deg ?? 0}&deg;</span>
              </div>
              <input
                type="range"
                min="0"
                max="18"
                step="1"
                value={alignmentParams?.flexion_deg ?? 0}
                onChange={(e) => setAlignmentParams({ ...alignmentParams, flexion_deg: Number(e.target.value) })}
                onMouseUp={(e) => commitSlider(zoneParams, { ...alignmentParams, flexion_deg: Number(e.target.value) })}
                className="w-full accent-teal-700"
              />
            </div>
            <div>
              <div className="flex justify-between text-[11px]">
                <span>{t('adductionAngle')} {level === 'tf' ? t('icTarget') : ''}</span>
                <span className="font-mono font-bold text-teal-800">{alignmentParams?.adduction_deg ?? 0}&deg;</span>
              </div>
              <input
                type="range"
                min="-5"
                max="15"
                step="1"
                value={alignmentParams?.adduction_deg ?? 0}
                onChange={(e) => setAlignmentParams({ ...alignmentParams, adduction_deg: Number(e.target.value) })}
                onMouseUp={(e) => commitSlider(zoneParams, { ...alignmentParams, adduction_deg: Number(e.target.value) })}
                className="w-full accent-teal-700"
              />
            </div>
          </div>
        </div>
      )}

      {subTab === 'brush' && (
        <div className="p-3 rounded-xl bg-white border border-stone-200 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-bold text-stone-800">{t('brushTitle')}</span>
            <span className="text-[10px] px-2 py-0.5 rounded bg-teal-50 text-teal-800 font-semibold">
              {brushStrokes.length} {t('strokesUnit')}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-1.5">
            <button
              onClick={() => { setBrushMode('sculpt'); setToolMode('brush'); }}
              className={`py-1.5 rounded-lg border text-xs font-semibold ${brushMode === 'sculpt' ? 'bg-teal-700 text-white border-teal-700' : 'bg-stone-50 text-stone-700'}`}
            >
              {t('pushRelief')}
            </button>
            <button
              onClick={() => { setBrushMode('smooth'); setToolMode('brush'); }}
              className={`py-1.5 rounded-lg border text-xs font-semibold ${brushMode === 'smooth' ? 'bg-teal-700 text-white border-teal-700' : 'bg-stone-50 text-stone-700'}`}
            >
              {t('localSmooth')}
            </button>
          </div>
          <div>
            <div className="flex justify-between text-[11px]">
              <span>{t('brushRadius')}</span>
              <span className="font-mono font-bold">{brushRadius} mm</span>
            </div>
            <input type="range" min="10" max="55" step="2" value={brushRadius} onChange={(e) => setBrushRadius(Number(e.target.value))} className="w-full accent-teal-700" />
          </div>
          {brushMode === 'sculpt' && (
            <div>
              <div className="flex justify-between text-[11px]">
                <span>{t('brushDisp')}</span>
                <span className="font-mono font-bold">{brushDisplacement >= 0 ? '+' : ''}{brushDisplacement.toFixed(1)} mm</span>
              </div>
              <input type="range" min="-5" max="5" step="0.5" value={brushDisplacement} onChange={(e) => setBrushDisplacement(Number(e.target.value))} className="w-full accent-amber-600" />
            </div>
          )}
          <div className="flex gap-2">
            <button
              onClick={onClearBrushStrokes}
              className="flex-1 py-1.5 rounded-lg border border-stone-300 text-stone-700 hover:bg-stone-50 text-[11px] font-semibold flex items-center justify-center gap-1"
            >
              <RotateCcw className="w-3 h-3" /> {t('clearStrokes')}
            </button>
          </div>
        </div>
      )}

      {/* Clinician Edit Delta & Repeatability Metrics */}
      {latestRev && (
        <div className="p-3 rounded-xl bg-[#faf8f5] border border-stone-200 space-y-2 text-[11px]">
          <div className="font-bold text-stone-800 flex items-center justify-between">
            <span>{t('deltaTitle')}</span>
            <span className={delta.within_manual_repeatability ? 'text-teal-700' : 'text-amber-700'}>
              {delta.within_manual_repeatability ? t('withinRepeat') : t('majorOverride')}
            </span>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <div className="bg-white rounded p-1.5 border border-stone-200">
              <div className="text-[10px] text-stone-400">{t('p95Delta')}</div>
              <div className="font-bold text-stone-900">{delta.p95_edit_delta_mm ?? 0} mm</div>
            </div>
            <div className="bg-white rounded p-1.5 border border-stone-200">
              <div className="text-[10px] text-stone-400">{t('keyZone95')}</div>
              <div className="font-bold text-stone-900">{delta.key_zone_p95_mm ?? 0} mm</div>
            </div>
            <div className="bg-white rounded p-1.5 border border-stone-200">
              <div className="text-[10px] text-stone-400">{t('perimShift')}</div>
              <div className="font-bold text-stone-900">{delta.mean_perimeter_change_pct ?? 0}%</div>
            </div>
          </div>
          {sliceProfile?.length > 0 && (
            <div className="text-[10px] text-stone-500">
              {t('midShaftPerim')} <strong>{sliceProfile[Math.floor(sliceProfile.length / 2)]?.change_pct}%</strong> {t('mdcThreshold')}
            </div>
          )}
        </div>
      )}

      <button
        disabled={busy || !latestRev}
        onClick={() =>
          onSaveCad({
            zone_params: zoneParams,
            alignment_params: alignmentParams,
            trimline_params: trimlineParams,
            brush_strokes: brushStrokes,
            approve: true,
          })
        }
        className={`w-full py-2.5 rounded-xl text-xs font-semibold flex items-center justify-center gap-1.5 transition ${
          latestRev?.is_approved
            ? 'bg-emerald-700 hover:bg-emerald-800 text-white'
            : 'bg-teal-700 hover:bg-teal-800 text-white'
        }`}
      >
        <CheckCircle2 className="w-4 h-4" />
        {latestRev?.is_approved ? t('revApprovedBtn') : t('approveFinalBtn')}
      </button>
    </div>
  );
}
