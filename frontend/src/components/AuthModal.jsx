import React, { useState } from 'react';
import { Lock, LogIn, ShieldCheck, UserPlus, X } from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';

export default function AuthModal({ open, onClose, allowDismiss, onLoginSuccess, onRegisterSuccess, onLogin, onRegister }) {
  const { t } = useI18n();
  const [mode, setMode] = useState('login'); // 'login' | 'register'
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [remember, setRemember] = useState(true);

  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [signingId, setSigningId] = useState('');
  const [role, setRole] = useState('physician');
  const [facilityName, setFacilityName] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');

  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  if (!open) return null;

  const handleLoginSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const res = await onLogin(identifier.trim(), password, remember);
      onLoginSuccess?.(res);
    } catch (err) {
      setError(err.message || t('authFailed'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegisterSubmit = async (e) => {
    e.preventDefault();
    setError('');
    if (!email.trim() && !signingId.trim()) {
      setError(t('authNeedEmailOrId'));
      return;
    }
    if (password.length < 8) {
      setError(t('authPassShort'));
      return;
    }
    if (password !== confirmPassword) {
      setError(t('authPassMismatch'));
      return;
    }
    setSubmitting(true);
    try {
      const res = await onRegister(
        {
          full_name: fullName.trim(),
          email: email.trim() || null,
          signing_id: signingId.trim() || null,
          role,
          facility_name: facilityName.trim(),
          password,
        },
        remember,
      );
      onRegisterSuccess?.(res);
    } catch (err) {
      setError(err.message || t('authFailed'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl border border-stone-200 shadow-2xl w-full max-w-md overflow-hidden">
        <div className="bg-teal-800 text-white px-5 py-4 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="w-5 h-5 text-emerald-300" />
            <div>
              <h2 className="text-sm font-bold leading-tight">{t('authModalTitle')}</h2>
              <p className="text-[11px] text-teal-100">{t('authModalSub')}</p>
            </div>
          </div>
          {allowDismiss && (
            <button
              type="button"
              onClick={onClose}
              className="p-1 rounded-lg text-teal-100 hover:bg-teal-700"
              aria-label="Close"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        <div className="p-5 space-y-4">
          <div className="grid grid-cols-2 rounded-xl bg-stone-100 p-1 text-xs font-semibold">
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setError('');
              }}
              className={`py-1.5 rounded-lg flex items-center justify-center gap-1.5 transition ${
                mode === 'login' ? 'bg-white text-teal-800 shadow-2xs' : 'text-stone-600 hover:text-stone-900'
              }`}
            >
              <LogIn className="w-3.5 h-3.5" />
              {t('authTabSignIn')}
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('register');
                setError('');
              }}
              className={`py-1.5 rounded-lg flex items-center justify-center gap-1.5 transition ${
                mode === 'register' ? 'bg-white text-teal-800 shadow-2xs' : 'text-stone-600 hover:text-stone-900'
              }`}
            >
              <UserPlus className="w-3.5 h-3.5" />
              {t('authTabCreate')}
            </button>
          </div>

          {error && (
            <div className="rounded-xl bg-red-50 border border-red-200 px-3 py-2 text-xs font-semibold text-red-800">
              {error}
            </div>
          )}

          {mode === 'login' ? (
            <form onSubmit={handleLoginSubmit} className="space-y-3 text-xs">
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('authIdentifierLabel')}</label>
                <input
                  type="text"
                  required
                  autoComplete="username"
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="doctor@clinic.it or MD-IT-4821"
                  className="w-full rounded-lg border border-stone-300 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('authPasswordLabel')}</label>
                <input
                  type="password"
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-lg border border-stone-300 px-3 py-2 text-xs"
                />
              </div>
              <label className="flex items-center gap-2 text-[11px] text-stone-600 cursor-pointer">
                <input
                  type="checkbox"
                  checked={remember}
                  onChange={(e) => setRemember(e.target.checked)}
                  className="accent-teal-700"
                />
                <span>{t('authRememberMe')}</span>
              </label>
              <button
                type="submit"
                disabled={submitting}
                className="w-full py-2.5 rounded-xl bg-teal-700 hover:bg-teal-800 disabled:opacity-50 text-white font-semibold flex items-center justify-center gap-1.5 transition"
              >
                <Lock className="w-3.5 h-3.5" />
                {submitting ? t('authSigningIn') : t('authSignInBtn')}
              </button>
            </form>
          ) : (
            <form onSubmit={handleRegisterSubmit} className="space-y-2.5 text-xs">
              <div>
                <label className="font-semibold text-stone-700 block mb-1">{t('authFullNameLabel')}</label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Dr. Elena Conti"
                  className="w-full rounded-lg border border-stone-300 px-3 py-1.5 text-xs"
                />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label className="font-semibold text-stone-700 block mb-1">{t('authEmailLabel')}</label>
                  <input
                    type="email"
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="doctor@clinic.it"
                    className="w-full rounded-lg border border-stone-300 px-3 py-1.5 text-xs"
                  />
                </div>
                <div>
                  <label className="font-semibold text-stone-700 block mb-1">{t('authSigningIdLabel')}</label>
                  <input
                    type="text"
                    value={signingId}
                    onChange={(e) => setSigningId(e.target.value)}
                    placeholder="MD-IT-4821"
                    className="w-full rounded-lg border border-stone-300 px-3 py-1.5 text-xs font-mono"
                  />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label className="font-semibold text-stone-700 block mb-1">{t('authRoleLabel')}</label>
                  <select
                    value={role}
                    onChange={(e) => setRole(e.target.value)}
                    className="w-full rounded-lg border border-stone-300 px-2.5 py-1.5 text-xs bg-white"
                  >
                    <option value="physician">{t('authRolePhysician')}</option>
                    <option value="tecnico_ortopedico">{t('authRoleTecnico')}</option>
                    <option value="clinician">{t('authRoleClinician')}</option>
                  </select>
                </div>
                <div>
                  <label className="font-semibold text-stone-700 block mb-1">{t('authFacilityLabel')}</label>
                  <input
                    type="text"
                    value={facilityName}
                    onChange={(e) => setFacilityName(e.target.value)}
                    placeholder="Ortho Clinic"
                    className="w-full rounded-lg border border-stone-300 px-3 py-1.5 text-xs"
                  />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label className="font-semibold text-stone-700 block mb-1">{t('authPasswordLabel')}</label>
                  <input
                    type="password"
                    required
                    minLength={8}
                    autoComplete="new-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="w-full rounded-lg border border-stone-300 px-3 py-1.5 text-xs"
                  />
                </div>
                <div>
                  <label className="font-semibold text-stone-700 block mb-1">{t('authConfirmPassLabel')}</label>
                  <input
                    type="password"
                    required
                    minLength={8}
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    className="w-full rounded-lg border border-stone-300 px-3 py-1.5 text-xs"
                  />
                </div>
              </div>
              <p className="text-[10px] text-stone-500">{t('authRegisterHint')}</p>
              <button
                type="submit"
                disabled={submitting}
                className="w-full py-2.5 rounded-xl bg-teal-700 hover:bg-teal-800 disabled:opacity-50 text-white font-semibold flex items-center justify-center gap-1.5 transition"
              >
                <UserPlus className="w-3.5 h-3.5" />
                {submitting ? t('authCreatingAccount') : t('authCreateBtn')}
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
