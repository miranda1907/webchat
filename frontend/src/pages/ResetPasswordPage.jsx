import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import api from '../api'

export default function ResetPasswordPage() {
  const navigate = useNavigate()
  const [form, setForm]       = useState({ username: '', email: '', new_password: '', confirm: '' })
  const [error, setError]     = useState('')
  const [success, setSuccess] = useState(false)
  const [loading, setLoading] = useState(false)

  const set = (k) => (e) => setForm(f => ({ ...f, [k]: e.target.value }))

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    if (form.new_password.length < 6) { setError('Password must be at least 6 characters'); return }
    if (form.new_password !== form.confirm) { setError('Passwords do not match'); return }
    setLoading(true)
    try {
      await api.post('/auth/reset-password', {
        username: form.username.trim(),
        email: form.email.trim().toLowerCase(),
        new_password: form.new_password,
      })
      setSuccess(true)
      setTimeout(() => navigate('/login'), 2500)
    } catch (err) {
      setError(err.response?.data?.detail || 'Reset failed — check your username and email')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <h1>💬 Reset Password</h1>
        {success ? (
          <div style={{ textAlign:'center' }}>
            <p style={{ color:'var(--success)', marginBottom:'1rem' }}>✅ Password reset! Redirecting to login…</p>
            <Link to="/login" className="btn btn-primary">Go to Login</Link>
          </div>
        ) : (
          <>
            <p style={{ fontSize:'.85rem', color:'var(--text2)', marginBottom:'1rem' }}>
              Enter your username and the email address on your account to reset your password.
            </p>
            <form onSubmit={submit}>
              <div className="field">
                <label>Username</label>
                <input value={form.username} onChange={set('username')} required placeholder="Your username" autoComplete="username" />
              </div>
              <div className="field">
                <label>Email Address</label>
                <input type="email" value={form.email} onChange={set('email')} required placeholder="Email used when registering" autoComplete="email" />
              </div>
              <div className="field">
                <label>New Password</label>
                <input type="password" value={form.new_password} onChange={set('new_password')} required minLength={6} placeholder="At least 6 characters" autoComplete="new-password" />
              </div>
              <div className="field">
                <label>Confirm New Password</label>
                <input type="password" value={form.confirm} onChange={set('confirm')} required minLength={6} placeholder="Repeat your new password" autoComplete="new-password" />
              </div>
              {error && <p className="error-msg">{error}</p>}
              <button className="btn btn-primary w-full" disabled={loading}>
                {loading ? 'Resetting…' : 'Reset Password'}
              </button>
            </form>
          </>
        )}
        <p className="auth-link"><Link to="/login">← Back to Sign In</Link></p>
      </div>
    </div>
  )
}
