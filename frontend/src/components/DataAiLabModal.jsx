import React, { useState } from 'react';
import { Brain, CheckCircle2, Database, FileUp, Sparkles, X } from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';

export default function DataAiLabModal({
  open,
  onClose,
  summary,
  onGenerateSynthetic,
  onImportArchivePair,
  onTrainModel,
  busy,
}) {
  const { t } = useI18n();
  const [synLevel, setSynLevel] = useState('tt');
  const [synCount, setSynCount] = useState(18);
  const [trainLevel, setTrainLevel] = useState('tt');
  const [trainTier, setTrainTier] = useState('tier1_pca_adm');

  // Archive upload state
  const [arcLevel, setArcLevel] = useState('tt');
  const [arcSide, setArcSide] = useState('L');
  const [arcCode, setArcCode] = useState('CLINIC-001');
  const [arcUpFile, setArcUpFile] = useState(null);
  const [arcRpFile, setArcRpFile] = useState(null);

  if (!open) return null;

  const counts = summary?.counts || { tt: {}, tf: {} };
  const models = summary?.models || [];

  const handleArchiveSubmit = async (e) => {
    e.preventDefault();
    if (!arcUpFile || !arcRpFile) return;
    const fd = new FormData();
    fd.append('amputation_level', arcLevel);
    fd.append('side', arcSide);
    fd.append('pair_code', arcCode);
    fd.append('up_file', arcUpFile);
    fd.append('rp_file', arcRpFile);
    await onImportArchivePair(fd);
    setArcUpFile(null);
    setArcRpFile(null);
  };

  return (
    <div className="fixed inset-0 z-50 bg-stone-900/50 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-[#faf8f5] rounded-2xl border border-stone-200 max-w-4xl w-full max-h-[90vh] overflow-y-auto shadow-2xl">
        <div className="sticky top-0 bg-white border-b border-stone-200 px-6 py-4 flex items-center justify-between">
          <div>
            <span className="text-[10px] font-bold uppercase tracking-wider text-amber-700">{t('labEyebrow')}</span>
            <h2 className="text-lg font-bold text-stone-900">{t('labTitle')}</h2>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-lg hover:bg-stone-100 text-stone-500">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-6 space-y-6">
          {/* Corpus Overview */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {['tt', 'tf'].map((lvl) => {
              const c = counts[lvl] || {};
              return (
                <div key={lvl} className="bg-white rounded-xl border border-stone-200 p-4 flex items-center justify-between">
                  <div>
                    <div className="text-xs font-bold text-stone-500 uppercase">
                      {lvl === 'tt' ? t('ttCorpus') : t('tfCorpus')}
                    </div>
                    <div className="text-2xl font-bold text-teal-800 mt-1">{c.total || 0} {t('pairedScans')}</div>
                    <div className="text-[11px] text-stone-500 mt-1">
                      {t('syntheticLbl')} <strong>{c.synthetic || 0}</strong> &bull; {t('archiveLbl')} <strong>{c.clinic_archive || 0}</strong> &bull; {t('liveDeltaLbl')} <strong>{c.live_delta || 0}</strong>
                    </div>
                  </div>
                  <Database className="w-8 h-8 text-teal-700/30" />
                </div>
              );
            })}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Step 1: Synthetic UP/RP Generator */}
            <div className="bg-white rounded-xl border border-stone-200 p-4 space-y-3 text-xs">
              <div className="font-bold text-stone-900 text-sm">{t('step1Title')}</div>
              <p className="text-stone-500 text-[11px]">{t('step1Desc')}</p>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="text-[11px] text-stone-600 block mb-1">{t('levelLbl')}</label>
                  <select value={synLevel} onChange={(e) => setSynLevel(e.target.value)} className="w-full border border-stone-300 rounded-lg px-2.5 py-1.5">
                    <option value="tt">{t('ttOption')}</option>
                    <option value="tf">{t('tfOption')}</option>
                  </select>
                </div>
                <div>
                  <label className="text-[11px] text-stone-600 block mb-1">{t('pairCountLbl')}</label>
                  <input type="number" min="5" max="150" value={synCount} onChange={(e) => setSynCount(Number(e.target.value))} className="w-full border border-stone-300 rounded-lg px-2.5 py-1.5" />
                </div>
              </div>
              <button
                disabled={busy}
                onClick={() => onGenerateSynthetic({ amputation_level: synLevel, count: synCount, seed: Date.now() % 10000 })}
                className="w-full py-2 rounded-lg bg-teal-700 hover:bg-teal-800 disabled:opacity-50 text-white font-semibold flex items-center justify-center gap-1.5"
              >
                <Sparkles className="w-3.5 h-3.5" /> {t('genPairsBtn', { n: synCount })}
              </button>
            </div>

            {/* Step 2: Import Real Clinic Archive UP/RP Pair */}
            <form onSubmit={handleArchiveSubmit} className="bg-white rounded-xl border border-stone-200 p-4 space-y-3 text-xs">
              <div className="font-bold text-stone-900 text-sm">{t('step2Title')}</div>
              <p className="text-stone-500 text-[11px]">{t('step2Desc')}</p>
              <div className="grid grid-cols-3 gap-2">
                <select value={arcLevel} onChange={(e) => setArcLevel(e.target.value)} className="border border-stone-300 rounded-lg px-2 py-1">
                  <option value="tt">TT</option>
                  <option value="tf">TF</option>
                </select>
                <select value={arcSide} onChange={(e) => setArcSide(e.target.value)} className="border border-stone-300 rounded-lg px-2 py-1">
                  <option value="L">{t('leftSide')}</option>
                  <option value="R">{t('rightSide')}</option>
                </select>
                <input value={arcCode} onChange={(e) => setArcCode(e.target.value)} placeholder={t('archiveIdPh')} className="border border-stone-300 rounded-lg px-2 py-1" />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <label className="border border-dashed border-stone-300 rounded-lg p-2 text-center cursor-pointer hover:bg-stone-50 truncate">
                  <FileUp className="w-3.5 h-3.5 inline mr-1 text-teal-700" />
                  {arcUpFile ? arcUpFile.name : t('selectUp')}
                  <input type="file" accept=".stl,.obj,.ply" onChange={(e) => setArcUpFile(e.target.files?.[0] || null)} className="hidden" />
                </label>
                <label className="border border-dashed border-stone-300 rounded-lg p-2 text-center cursor-pointer hover:bg-stone-50 truncate">
                  <FileUp className="w-3.5 h-3.5 inline mr-1 text-amber-700" />
                  {arcRpFile ? arcRpFile.name : t('selectRp')}
                  <input type="file" accept=".stl,.obj,.ply" onChange={(e) => setArcRpFile(e.target.files?.[0] || null)} className="hidden" />
                </label>
              </div>
              <button
                disabled={busy || !arcUpFile || !arcRpFile}
                type="submit"
                className="w-full py-2 rounded-lg bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white font-semibold"
              >
                {t('importPairBtn')}
              </button>
            </form>
          </div>

          {/* Train SSM Models */}
          <div className="bg-white rounded-xl border border-stone-200 p-4 space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="font-bold text-stone-900 text-sm">{t('trainTitle')}</div>
                <div className="text-[11px] text-stone-500">{t('trainSub')}</div>
              </div>
              <div className="flex items-center gap-2">
                <select value={trainLevel} onChange={(e) => setTrainLevel(e.target.value)} className="border border-stone-300 rounded-lg px-2.5 py-1.5">
                  <option value="tt">{t('ttOption')}</option>
                  <option value="tf">{t('tfOption')}</option>
                </select>
                <select value={trainTier} onChange={(e) => setTrainTier(e.target.value)} className="border border-stone-300 rounded-lg px-2.5 py-1.5">
                  <option value="tier1_pca_adm">{t('tier1TrainOpt')}</option>
                  <option value="tier2_bayesian_ssm">{t('tier2TrainOpt')}</option>
                </select>
                <button
                  disabled={busy}
                  onClick={() => onTrainModel({ amputation_level: trainLevel, tier: trainTier, n_components: 4 })}
                  className="px-4 py-1.5 rounded-lg bg-stone-900 hover:bg-stone-800 disabled:opacity-50 text-white font-semibold flex items-center gap-1.5"
                >
                  <Brain className="w-3.5 h-3.5" /> {t('trainBtn')}
                </button>
              </div>
            </div>

            {models.length > 0 && (
              <div className="overflow-x-auto pt-2">
                <table className="w-full text-left border-collapse text-[11px]">
                  <thead>
                    <tr className="border-b border-stone-200 text-stone-500">
                      <th className="py-1.5 pr-3">{t('thVersion')}</th>
                      <th className="py-1.5 pr-3">{t('thLevel')}</th>
                      <th className="py-1.5 pr-3">{t('thPairs')}</th>
                      <th className="py-1.5 pr-3">{t('thVar')}</th>
                      <th className="py-1.5 pr-3">{t('thRmse')}</th>
                      <th className="py-1.5 pr-3">{t('thP95')}</th>
                      <th className="py-1.5 pr-3">{t('thZone95')}</th>
                      <th className="py-1.5">{t('thStatus')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {models.map((m) => (
                      <tr key={m.id} className="border-b border-stone-100">
                        <td className="py-2 pr-3 font-mono text-stone-800">{m.version}</td>
                        <td className="py-2 pr-3 uppercase font-bold">{m.amputation_level}</td>
                        <td className="py-2 pr-3">{m.pair_count}</td>
                        <td className="py-2 pr-3">{(m.explained_variance_ratio * 100).toFixed(1)}%</td>
                        <td className="py-2 pr-3">{m.cv_rmse_mm} mm</td>
                        <td className={`py-2 pr-3 font-bold ${m.within_manual_repeatability ? 'text-teal-700' : 'text-amber-700'}`}>
                          {m.cv_p95_mm} mm
                        </td>
                        <td className={`py-2 pr-3 font-bold ${m.within_mpt_repeatability ? 'text-teal-700' : 'text-amber-700'}`}>
                          {m.mpt_p95_mm} mm
                        </td>
                        <td className="py-2">
                          {m.is_active ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-teal-50 text-teal-800 font-semibold">
                              <CheckCircle2 className="w-3 h-3" /> {t('activeBadge')}
                            </span>
                          ) : (
                            <span className="text-stone-400">{t('archivedBadge')}</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
