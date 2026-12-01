import React, { useEffect, useState } from 'react';
import { CheckCircle2, FileUp, Sparkles, Wrench } from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';

export default function Layer1Intake({
  activeCase,
  onUploadScan,
  onGenerateSample,
  onUpdateIntake,
  busy,
}) {
  const { t } = useI18n();
  const [seed, setSeed] = useState(42);
  const [scale, setScale] = useState(1.0);
  const [autoRepair, setAutoRepair] = useState(true);
  const [weightInput, setWeightInput] = useState(activeCase?.weight_kg ?? 78);
  const rawMesh = [...(activeCase?.meshes || [])].reverse().find((m) => m.role === 'raw_up');

  useEffect(() => {
    if (activeCase?.weight_kg !== undefined) {
      setWeightInput(activeCase.weight_kg);
    }
  }, [activeCase?.id, activeCase?.weight_kg]);

  const handleFileChange = (e) => {
    const file = e.target.files?.[0];
    if (file) {
      onUploadScan(file, autoRepair);
      e.target.value = '';
    }
  };

  return (
    <div className="space-y-4">
      <div>
        <span className="text-[10px] font-bold uppercase tracking-wider text-teal-700">{t('l1Eyebrow')}</span>
        <h3 className="text-sm font-bold text-stone-900 mt-0.5">{t('l1Title')}</h3>
        <p className="text-xs text-stone-500 mt-0.5">{t('l1Desc')}</p>
      </div>

      {/* Upload Dropzone */}
      <div className="p-3.5 rounded-xl bg-[#faf8f5] border border-dashed border-teal-600/50 space-y-2.5">
        <label className="flex flex-col items-center justify-center py-3 cursor-pointer text-center hover:bg-teal-50/50 rounded-lg transition">
          <FileUp className="w-5 h-5 text-teal-700 mb-1" />
          <span className="text-xs font-semibold text-stone-800">{t('uploadTitle')}</span>
          <span className="text-[11px] text-stone-400">{t('uploadSub')}</span>
          <input type="file" accept=".stl,.obj,.ply,.aop" onChange={handleFileChange} className="hidden" disabled={busy} />
        </label>
        <label className="flex items-center gap-2 text-[11px] text-stone-600">
          <input type="checkbox" checked={autoRepair} onChange={(e) => setAutoRepair(e.target.checked)} className="accent-teal-700" />
          <span>{t('autoRepairLabel')}</span>
        </label>
        {activeCase && (
          <div className="text-[10px] text-amber-900 bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1.5">
            {t('linerScanDiscipline', {
              mm: activeCase.liner_thickness_mm,
              liner: activeCase.liner_type,
            })}
          </div>
        )}
      </div>

      {/* Synthetic Calibrated Scan Generator */}
      <div className="p-3.5 rounded-xl bg-white border border-stone-200 space-y-3">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold text-stone-800">{t('sampleTitle')}</span>
          <span className="text-[10px] font-mono text-stone-500">
            {activeCase?.amputation_level?.toUpperCase()} / {activeCase?.side}
          </span>
        </div>
        <div className="grid grid-cols-2 gap-2 text-xs">
          <div>
            <label className="text-[11px] text-stone-500 block">{t('anatomySeed')}</label>
            <input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} className="w-full border border-stone-300 rounded-md px-2 py-1 text-xs" />
          </div>
          <div>
            <label className="text-[11px] text-stone-500 block">{t('girthScale')} ({scale.toFixed(2)}x)</label>
            <input type="range" min="0.80" max="1.25" step="0.05" value={scale} onChange={(e) => setScale(Number(e.target.value))} className="w-full accent-teal-700 mt-1" />
          </div>
        </div>
        <button
          disabled={busy}
          onClick={() => onGenerateSample({ seed, circumference_scale: scale })}
          className="w-full py-2 rounded-lg bg-teal-700 hover:bg-teal-800 disabled:opacity-50 text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition"
        >
          <Sparkles className="w-3.5 h-3.5" /> {t('generateSampleBtn')}
        </button>
      </div>

      {/* Mesh QA Inspection Report */}
      {rawMesh && (
        <div className="p-3.5 rounded-xl bg-teal-50/60 border border-teal-200 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-teal-900 flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5" /> {t('rawVerified')}
            </span>
            <span className="text-[10px] font-mono text-teal-800">
              {rawMesh.is_watertight ? t('watertight') : t('repairedLabel')}
            </span>
          </div>
          <div className="grid grid-cols-3 gap-2 text-[11px] text-stone-700">
            <div className="bg-white rounded p-2 border border-teal-100">
              <div className="text-[10px] text-stone-400">{t('footerVolume').replace(':', '')}</div>
              <div className="font-bold">{rawMesh.volume_ml} mL</div>
            </div>
            <div className="bg-white rounded p-2 border border-teal-100">
              <div className="text-[10px] text-stone-400">{t('footerVertices').replace(':', '')}</div>
              <div className="font-bold">{rawMesh.vertex_count}</div>
            </div>
            <div className="bg-white rounded p-2 border border-teal-100">
              <div className="text-[10px] text-stone-400">{t('heightLabel')}</div>
              <div className="font-bold">{rawMesh.bbox_json?.extents_mm?.[2] ?? '—'} mm</div>
            </div>
          </div>
          {rawMesh.qa_report_json?.repair_actions?.length > 0 && (
            <div className="text-[10px] text-teal-900 flex items-start gap-1 pt-1">
              <Wrench className="w-3 h-3 shrink-0 mt-0.5" />
              <span>{rawMesh.qa_report_json.repair_actions.join(' • ')}</span>
            </div>
          )}
        </div>
      )}

      {/* Clinical Metadata Quick Editor */}
      {activeCase && (
        <div className="p-3.5 rounded-xl bg-white border border-stone-200 space-y-2.5 text-xs">
          <div className="font-bold text-stone-800">{t('intakeMetaTitle')}</div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="text-[11px] text-stone-500">{t('etiology')}</label>
              <select
                value={activeCase.etiology}
                onChange={(e) => onUpdateIntake({ etiology: e.target.value })}
                className="w-full border border-stone-300 rounded-md px-2 py-1 mt-0.5"
              >
                <option value="trauma">{t('trauma')}</option>
                <option value="vascular">{t('vascular')}</option>
                <option value="oncology">{t('oncology')}</option>
                <option value="congenital">{t('congenital')}</option>
              </select>
            </div>
            <div>
              <label className="text-[11px] text-stone-500">{t('softTissue')}</label>
              <select
                value={activeCase.soft_tissue_profile}
                onChange={(e) => onUpdateIntake({ soft_tissue_profile: e.target.value })}
                className="w-full border border-stone-300 rounded-md px-2 py-1 mt-0.5"
              >
                <option value="firm">{t('firmTissue')}</option>
                <option value="moderate">{t('moderateTissue')}</option>
                <option value="compliant">{t('compliantTissue')}</option>
              </select>
            </div>
            <div>
              <label className="text-[11px] text-stone-500">{t('suspension')}</label>
              <select
                value={activeCase.suspension_type}
                onChange={(e) => onUpdateIntake({ suspension_type: e.target.value })}
                className="w-full border border-stone-300 rounded-md px-2 py-1 mt-0.5"
              >
                <option value="suction">{t('suction')}</option>
                <option value="vacuum">{t('vacuum')}</option>
                <option value="pin">{t('pin')}</option>
                <option value="supracondylar">{t('supracondylar')}</option>
                <option value="lanyard">{t('lanyard')}</option>
              </select>
            </div>
            <div>
              <label className="text-[11px] text-stone-500">{t('weightClassLabel')}</label>
              <div className="flex items-center gap-1 mt-0.5">
                <input
                  type="number"
                  step="0.5"
                  value={weightInput}
                  onChange={(e) => setWeightInput(e.target.value)}
                  onBlur={() => {
                    const num = Number(weightInput);
                    if (num >= 20 && num !== activeCase.weight_kg) {
                      onUpdateIntake({ weight_kg: num });
                    }
                  }}
                  className="w-full border border-stone-300 rounded-md px-2 py-1"
                />
                <span className="px-2 py-1 bg-stone-100 rounded text-[11px] font-bold">{activeCase.iso_p_class}</span>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
