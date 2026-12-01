import React, { useState } from 'react';
import { Activity, AlertCircle, ArrowUpRight, FileUp, Sparkles } from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';

export default function Layer6Outcomes({
  activeCase,
  specs,
  onLogFollowup,
  onApplySuggestedDeltas,
  onPromoteToTraining,
  busy,
}) {
  const { t } = useI18n();
  const level = activeCase?.amputation_level || 'tt';
  const allSymptoms = specs?.symptoms || {};
  const levelSymptoms = Object.entries(allSymptoms).filter(([, v]) => v.levels.includes(level));

  const [stage, setStage] = useState('check_socket');
  const [scs, setScs] = useState(8.5);
  const [peq, setPeq] = useState(78);
  const [wearHours, setWearHours] = useState(9.2);
  const [steps, setSteps] = useState(4000);
  const [selectedSymptoms, setSelectedSymptoms] = useState([]);
  const [notes, setNotes] = useState('');
  const [scanFile, setScanFile] = useState(null);

  const toggleSymptom = (id) => {
    setSelectedSymptoms((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData();
    fd.append('socket_stage', stage);
    fd.append('scs_score', String(scs));
    fd.append('peq_score', String(peq));
    fd.append('daily_wear_hours', String(wearHours));
    fd.append('steps_per_day', String(steps));
    fd.append('symptoms_json', JSON.stringify(selectedSymptoms));
    fd.append('notes', notes);
    if (scanFile) {
      fd.append('scan_file', scanFile);
    }
    await onLogFollowup(fd);
    setScanFile(null);
  };

  const followups = [...(activeCase?.followups || [])].reverse();

  return (
    <div className="space-y-4">
      <div>
        <span className="text-[10px] font-bold uppercase tracking-wider text-teal-700">{t('l6Eyebrow')}</span>
        <h3 className="text-sm font-bold text-stone-900 mt-0.5">{t('l6Title')}</h3>
      </div>

      <form onSubmit={handleSubmit} className="p-3 rounded-xl bg-white border border-stone-200 space-y-2.5 text-xs">
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="text-[11px] text-stone-500 block">{t('stageLabel')}</label>
            <select value={stage} onChange={(e) => setStage(e.target.value)} className="w-full border border-stone-300 rounded px-2 py-1">
              <option value="check_socket">{t('checkSocket')}</option>
              <option value="definitive_socket">{t('definitiveSocket')}</option>
            </select>
          </div>
          <div>
            <label className="text-[11px] text-stone-500 block">{t('scsLabel')}</label>
            <input type="number" step="0.5" min="0" max="10" value={scs} onChange={(e) => setScs(Number(e.target.value))} className="w-full border border-stone-300 rounded px-2 py-1" />
          </div>
          <div>
            <label className="text-[11px] text-stone-500 block">{t('wearTimeLabel')}</label>
            <input type="number" step="0.5" min="0" max="24" value={wearHours} onChange={(e) => setWearHours(Number(e.target.value))} className="w-full border border-stone-300 rounded px-2 py-1" />
          </div>
          <div>
            <label className="text-[11px] text-stone-500 block">{t('stepsLabel')}</label>
            <input type="number" step="100" min="0" value={steps} onChange={(e) => setSteps(Number(e.target.value))} className="w-full border border-stone-300 rounded px-2 py-1" />
          </div>
        </div>

        <div className="space-y-1 pt-1">
          <div className="text-[11px] font-semibold text-stone-700">{t('symptomsLabel')}</div>
          <div className="space-y-1 max-h-28 overflow-y-auto">
            {levelSymptoms.map(([id, info]) => (
              <label key={id} className="flex items-start gap-2 text-[11px] text-stone-600 cursor-pointer">
                <input
                  type="checkbox"
                  checked={selectedSymptoms.includes(id)}
                  onChange={() => toggleSymptom(id)}
                  className="accent-teal-700 mt-0.5"
                />
                <span>{info.label}</span>
              </label>
            ))}
          </div>
        </div>

        <div className="pt-1">
          <label className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-[#faf8f5] border border-dashed border-stone-300 cursor-pointer text-[11px] text-stone-600 hover:bg-stone-100">
            <FileUp className="w-3.5 h-3.5 text-teal-700" />
            <span className="truncate">{scanFile ? scanFile.name : t('attachFollowupScan')}</span>
            <input type="file" accept=".stl,.obj,.ply" onChange={(e) => setScanFile(e.target.files?.[0] || null)} className="hidden" />
          </label>
        </div>

        <button
          disabled={busy}
          type="submit"
          className="w-full py-2 rounded-lg bg-teal-700 hover:bg-teal-800 text-white font-semibold flex items-center justify-center gap-1.5"
        >
          <Activity className="w-3.5 h-3.5" /> {t('logPmcfBtn')}
        </button>
      </form>

      {/* Active Learning Flywheel Promotion */}
      <button
        disabled={busy}
        onClick={() => onPromoteToTraining(scs)}
        className="w-full py-2 rounded-xl bg-amber-50 hover:bg-amber-100 border border-amber-300 text-amber-900 text-xs font-semibold flex items-center justify-center gap-1.5 transition"
      >
        <Sparkles className="w-3.5 h-3.5" /> {t('promoteBtn')}
      </button>

      {/* Follow-up Visit Log & Propositional Troubleshooting Advice */}
      <div className="space-y-2 max-h-[240px] overflow-y-auto pr-1">
        {followups.map((v) => (
          <div key={v.id} className="p-3 rounded-xl bg-[#faf8f5] border border-stone-200 space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-bold text-stone-900">
                {t('visitLabel')} #{v.visit_number} &bull; {v.socket_stage === 'definitive_socket' ? t('definitiveSocket') : t('checkSocket')}
              </span>
              <span className="px-2 py-0.5 rounded bg-teal-100 text-teal-900 font-bold text-[10px]">
                SCS {v.scs_score}/10
              </span>
            </div>
            <div className="text-[11px] text-stone-600 flex flex-wrap gap-2">
              <span>{v.daily_wear_hours} {t('hrsDay')}</span>
              <span>&bull;</span>
              <span>{v.steps_per_day.toLocaleString()} {t('stepsDay')}</span>
              {v.volume_drift_pct !== null && (
                <>
                  <span>&bull;</span>
                  <span className={v.mdc_exceeded ? 'text-amber-800 font-bold' : 'text-teal-800 font-semibold'}>
                    {t('volDrift')} {v.volume_drift_pct > 0 ? '+' : ''}{v.volume_drift_pct}% ({v.mdc_exceeded ? t('exceedsMdc') : t('stable')})
                  </span>
                </>
              )}
            </div>

            {v.troubleshooting_advice_json?.map((adv, idx) => (
              <div key={idx} className="bg-white rounded-lg p-2.5 border border-stone-200 space-y-1.5">
                <div className="font-bold text-[11px] text-stone-900 flex items-center gap-1">
                  <AlertCircle className="w-3.5 h-3.5 text-amber-600 shrink-0" />
                  <span>{adv.title}</span>
                </div>
                <p className="text-[11px] text-stone-600 leading-snug">{adv.diagnosis}</p>
                {adv.suggested_deltas && Object.keys(adv.suggested_deltas).length > 0 && (
                  <button
                    onClick={() => onApplySuggestedDeltas(adv.suggested_deltas)}
                    className="inline-flex items-center gap-1 text-[10px] font-bold text-teal-700 hover:text-teal-900 bg-teal-50 px-2 py-1 rounded border border-teal-200"
                  >
                    {t('applyAdjustment')} <ArrowUpRight className="w-3 h-3" />
                  </button>
                )}
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
