import React, { useState } from 'react';
import { BrainCircuit, Lightbulb, Sparkles } from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';

export default function Layer3AiCopilot({
  activeCase,
  datasetsSummary,
  aiRationale,
  aiUncertainty,
  onRunAiPropose,
  onOpenDataLab,
  busy,
}) {
  const { t } = useI18n();
  const [tierChoice, setTierChoice] = useState('auto');
  const level = activeCase?.amputation_level || 'tt';
  const pairCount = datasetsSummary?.counts?.[level]?.total || 0;
  const activeModels = (datasetsSummary?.models || []).filter(
    (m) => m.amputation_level === level && m.is_active
  );
  const latestRev = [...(activeCase?.revisions || [])].reverse()[0];

  return (
    <div className="space-y-4">
      <div>
        <span className="text-[10px] font-bold uppercase tracking-wider text-teal-700">{t('l3Eyebrow')}</span>
        <h3 className="text-sm font-bold text-stone-900 mt-0.5">{t('l3Title')}</h3>
        <p className="text-xs text-stone-500 mt-0.5">{t('l3Desc')}</p>
      </div>

      {/* Data Budget Status */}
      <div className="p-3 rounded-xl bg-[#faf8f5] border border-stone-200 space-y-2 text-xs">
        <div className="flex items-center justify-between">
          <span className="text-stone-600 font-medium">{t('availablePairs', { level: level.toUpperCase() })}</span>
          <span className="font-bold text-teal-800">{pairCount} {t('pairsUnit')}</span>
        </div>
        <div className="flex items-center justify-between text-[11px] text-stone-500">
          <span>{t('activeTrainedModels')}</span>
          <span className="font-mono text-stone-700">
            {activeModels.length > 0 ? activeModels.map((m) => m.tier).join(', ') : t('rulesOnlyTier0')}
          </span>
        </div>
        <button
          onClick={onOpenDataLab}
          className="text-[11px] font-semibold text-amber-700 hover:text-amber-800 underline"
        >
          {t('openDataLabLink')}
        </button>
      </div>

      {/* Tier Selector */}
      <div className="space-y-1.5">
        <label className="text-xs font-bold text-stone-800 block">{t('inferenceStrategy')}</label>
        <select
          value={tierChoice}
          onChange={(e) => setTierChoice(e.target.value)}
          className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-xs font-medium text-stone-800"
        >
          <option value="auto">{t('tierAuto')}</option>
          <option value="tier0_rules">{t('tier0Opt')}</option>
          <option value="tier1_pca_adm">{t('tier1Opt')}</option>
          <option value="tier2_bayesian_ssm">{t('tier2Opt')}</option>
        </select>
      </div>

      <button
        disabled={busy}
        onClick={() => onRunAiPropose(tierChoice)}
        className="w-full py-2.5 rounded-xl bg-teal-700 hover:bg-teal-800 disabled:opacity-50 text-white text-xs font-semibold flex items-center justify-center gap-1.5 shadow-xs transition"
      >
        <BrainCircuit className="w-4 h-4" /> {t('generateAiBtn')}
      </button>

      {/* Active Proposal Telemetry */}
      {latestRev && (
        <div className="p-3.5 rounded-xl bg-white border border-stone-200 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="px-2 py-0.5 rounded bg-teal-50 text-teal-800 text-[10px] font-bold uppercase">
              {latestRev.ai_tier_used.replaceAll('_', ' ')}
            </span>
            <span className="text-[10px] font-mono text-stone-400">{latestRev.model_version}</span>
          </div>

          {aiUncertainty !== null && aiUncertainty !== undefined && (
            <div className="text-[11px] bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1.5 text-amber-900">
              {t('bayesianUnc')} <strong>&plusmn;{aiUncertainty} mm</strong> RMSE
            </div>
          )}

          {aiRationale && aiRationale.length > 0 && (
            <div className="space-y-1.5 pt-1">
              <div className="text-[11px] font-bold text-stone-700 flex items-center gap-1">
                <Lightbulb className="w-3.5 h-3.5 text-amber-600" /> {t('clinicalRationale')}
              </div>
              <ul className="space-y-1 text-[11px] text-stone-600">
                {aiRationale.map((r, idx) => (
                  <li key={idx} className="flex items-start gap-1.5">
                    <Sparkles className="w-3 h-3 text-teal-600 shrink-0 mt-0.5" />
                    <span>{r}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
