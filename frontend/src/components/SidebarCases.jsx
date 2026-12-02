import React, { useState } from 'react';
import { Plus, Trash2, UserCheck, X } from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';

const STATUS_BADGE = {
  intake: 'bg-stone-100 text-stone-700',
  scan_ingested: 'bg-sky-50 text-sky-800',
  registered: 'bg-indigo-50 text-indigo-800',
  cad_ready: 'bg-amber-50 text-amber-800',
  cad_approved: 'bg-teal-50 text-teal-800',
  cam_ready: 'bg-emerald-100 text-emerald-900',
};

export default function SidebarCases({ cases, activeCaseId, onSelectCase, onCreateCase, onDeleteCase, currentUser, authRequired, onRequireAuth }) {
  const { t } = useI18n();
  const [showModal, setShowModal] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const [form, setForm] = useState({
    patient_ref: 'VEN-PT-301',
    amputation_level: 'tt',
    side: 'L',
    age: 46,
    sex: 'M',
    etiology: 'trauma',
    time_since_amputation_months: 18,
    weight_kg: 76,
    activity_k_level: 'K3',
    liner_type: 'Silicone Cushion',
    liner_thickness_mm: 3.0,
    suspension_type: 'suction',
    soft_tissue_profile: 'moderate',
    scanner_profile: 'Shining 3D EinScan',
    prescribing_clinician: currentUser?.full_name || 'Dr. M. Rossi',
    tecnico_ortopedico_id: currentUser?.signing_id || 'TO-IT-04819',
    notes: '',
  });
  const [submitting, setSubmitting] = useState(false);

  const openNewCaseModal = () => {
    if (authRequired && !currentUser && onRequireAuth) {
      onRequireAuth();
      return;
    }
    setForm((prev) => ({
      ...prev,
      prescribing_clinician: currentUser?.full_name || prev.prescribing_clinician,
      tecnico_ortopedico_id: currentUser?.signing_id || prev.tecnico_ortopedico_id,
    }));
    setShowModal(true);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      await onCreateCase({
        ...form,
        age: Number(form.age),
        time_since_amputation_months: Number(form.time_since_amputation_months),
        weight_kg: Number(form.weight_kg),
        liner_thickness_mm: Number(form.liner_thickness_mm),
      });
      setShowModal(false);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <aside className="w-full lg:w-64 shrink-0 bg-white rounded-2xl border border-stone-200 shadow-sm flex flex-col overflow-hidden">
      <div className="p-3.5 border-b border-stone-200 flex items-center justify-between">
        <div>
          <h2 className="text-xs font-bold uppercase tracking-wider text-stone-700">{t('clinicalCases')}</h2>
          <p className="text-[11px] text-stone-400">{t('gdprRegistry')}</p>
        </div>
        <button
          onClick={openNewCaseModal}
          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 text-white text-xs font-semibold transition"
        >
          <Plus className="w-3.5 h-3.5" /> {t('newBtn')}
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1.5 max-h-[300px] lg:max-h-none">
        {cases.map((c) => {
          const active = c.id === activeCaseId;
          const isConfirming = confirmDeleteId === c.id;
          return (
            <div
              key={c.id}
              onClick={() => {
                setConfirmDeleteId(null);
                onSelectCase(c.id);
              }}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onSelectCase(c.id);
                }
              }}
              className={`w-full text-left p-3 rounded-xl border transition cursor-pointer ${
                active
                  ? 'border-teal-600 bg-teal-50/70 shadow-xs'
                  : 'border-stone-200/80 bg-[#faf8f5]/60 hover:bg-stone-100/70'
              }`}
            >
              <div className="flex items-center justify-between gap-1">
                <span className="font-bold text-xs text-stone-900">{c.case_code}</span>
                <div className="flex items-center gap-1">
                  <span className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${STATUS_BADGE[c.status] || 'bg-stone-100 text-stone-700'}`}>
                    {t(`statuses.${c.status}`) || c.status.replace('_', ' ')}
                  </span>
                  {onDeleteCase && (
                    isConfirming ? (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setConfirmDeleteId(null);
                          onDeleteCase(c.id);
                        }}
                        className="px-1.5 py-0.5 rounded bg-red-600 hover:bg-red-700 text-white text-[10px] font-bold"
                      >
                        {t('deleteConfirmBtn')}
                      </button>
                    ) : (
                      <button
                        type="button"
                        title={t('deleteCaseTip')}
                        onClick={(e) => {
                          e.stopPropagation();
                          setConfirmDeleteId(c.id);
                        }}
                        className="p-0.5 rounded text-stone-400 hover:text-red-600 hover:bg-red-50 transition"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    )
                  )}
                </div>
              </div>
              <div className="text-[11px] text-stone-600 mt-1 flex items-center justify-between">
                <span className="font-medium">{c.patient_ref}</span>
                <span className="font-mono text-[10px] px-1.5 py-0.2 bg-white border border-stone-200 rounded">
                  {c.amputation_level.toUpperCase()} &bull; {c.side} &bull; {c.iso_p_class}
                </span>
              </div>
              <div className="text-[10px] text-stone-400 mt-1 truncate">
                {c.prescribing_clinician} &bull; {t(c.suspension_type) || c.suspension_type}
              </div>
            </div>
          );
        })}
      </div>

      {showModal && (
        <div className="fixed inset-0 z-50 bg-stone-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <form onSubmit={handleSubmit} className="bg-white rounded-2xl border border-stone-200 max-w-lg w-full p-6 shadow-xl space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between border-b border-stone-200 pb-3">
              <div className="flex items-center gap-2">
                <UserCheck className="w-4 h-4 text-teal-700" />
                <h3 className="font-bold text-stone-900 text-base">{t('newCaseTitle')}</h3>
              </div>
              <button type="button" onClick={() => setShowModal(false)} className="text-stone-400 hover:text-stone-700">
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3 text-xs">
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('pseudonymId')}</label>
                <input required value={form.patient_ref} onChange={(e) => setForm({ ...form, patient_ref: e.target.value })} className="w-full border border-stone-300 rounded-lg px-2.5 py-1.5" />
              </div>
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('amputationLevel')}</label>
                <select value={form.amputation_level} onChange={(e) => setForm({ ...form, amputation_level: e.target.value })} className="w-full border border-stone-300 rounded-lg px-2.5 py-1.5">
                  <option value="tt">{t('ttOption')}</option>
                  <option value="tf">{t('tfOption')}</option>
                </select>
              </div>
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('sideLabel')}</label>
                <select value={form.side} onChange={(e) => setForm({ ...form, side: e.target.value })} className="w-full border border-stone-300 rounded-lg px-2.5 py-1.5">
                  <option value="L">{t('leftSide')}</option>
                  <option value="R">{t('rightSide')}</option>
                </select>
              </div>
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('weightIsoLabel')}</label>
                <input type="number" step="0.5" value={form.weight_kg} onChange={(e) => setForm({ ...form, weight_kg: e.target.value })} className="w-full border border-stone-300 rounded-lg px-2.5 py-1.5" />
              </div>
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('etiology')}</label>
                <select value={form.etiology} onChange={(e) => setForm({ ...form, etiology: e.target.value })} className="w-full border border-stone-300 rounded-lg px-2.5 py-1.5">
                  <option value="trauma">{t('trauma')}</option>
                  <option value="vascular">{t('vascular')}</option>
                  <option value="oncology">{t('oncology')}</option>
                  <option value="congenital">{t('congenital')}</option>
                </select>
              </div>
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('softTissue')}</label>
                <select value={form.soft_tissue_profile} onChange={(e) => setForm({ ...form, soft_tissue_profile: e.target.value })} className="w-full border border-stone-300 rounded-lg px-2.5 py-1.5">
                  <option value="firm">{t('firmTissue')}</option>
                  <option value="moderate">{t('moderateTissue')}</option>
                  <option value="compliant">{t('compliantTissue')}</option>
                </select>
              </div>
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('suspension')}</label>
                <select value={form.suspension_type} onChange={(e) => setForm({ ...form, suspension_type: e.target.value })} className="w-full border border-stone-300 rounded-lg px-2.5 py-1.5">
                  <option value="suction">{t('suction')}</option>
                  <option value="vacuum">{t('vacuum')}</option>
                  <option value="pin">{t('pin')}</option>
                  <option value="supracondylar">{t('supracondylar')}</option>
                  <option value="lanyard">{t('lanyard')}</option>
                </select>
              </div>
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('linerThickness')}</label>
                <input type="number" step="0.5" value={form.liner_thickness_mm} onChange={(e) => setForm({ ...form, liner_thickness_mm: e.target.value })} className="w-full border border-stone-300 rounded-lg px-2.5 py-1.5" />
              </div>
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('prescribingClinician')}</label>
                <input value={form.prescribing_clinician} onChange={(e) => setForm({ ...form, prescribing_clinician: e.target.value })} className="w-full border border-stone-300 rounded-lg px-2.5 py-1.5" />
              </div>
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('tecnicoId')}</label>
                <input value={form.tecnico_ortopedico_id} onChange={(e) => setForm({ ...form, tecnico_ortopedico_id: e.target.value })} className="w-full border border-stone-300 rounded-lg px-2.5 py-1.5" />
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-stone-200">
              <button type="button" onClick={() => setShowModal(false)} className="px-4 py-2 rounded-lg text-xs font-semibold text-stone-600 hover:bg-stone-100">{t('cancel')}</button>
              <button disabled={submitting} type="submit" className="px-4 py-2 rounded-lg text-xs font-semibold bg-teal-700 hover:bg-teal-800 text-white">
                {submitting ? t('creating') : t('createCaseBtn')}
              </button>
            </div>
          </form>
        </div>
      )}
    </aside>
  );
}
