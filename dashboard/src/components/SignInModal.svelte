<script lang="ts">
  /**
   * SignInModal — Operator API key + conditional 6-digit TOTP sign-in dialog.
   *
   * Stores the API key in sessionStorage (via api.ts) and keeps any TOTP code
   * in memory only. Validates credentials against GET /api/events?page=1&page_size=1
   * so admin, analyst, and viewer roles all succeed.
   */
  import { untrack } from 'svelte'
  import {
    getApiToken,
    probeAuth,
    setApiToken,
    setTotpCode,
  } from '../lib/api.ts'

  interface Props {
    open: boolean
    totpRequired?: boolean
    initialMessage?: string
    onSuccess: () => void
    onClose: () => void
  }

  let {
    open,
    totpRequired = false,
    initialMessage = '',
    onSuccess,
    onClose,
  }: Props = $props()

  let apiKey = $state('')
  let showKey = $state(false)
  let totpCode = $state('')
  let showTotp = $state(false)
  let submitting = $state(false)
  let errorMessage = $state('')

  let keyInputEl = $state<HTMLInputElement | null>(null)
  let totpInputEl = $state<HTMLInputElement | null>(null)
  let wasOpen = false

  // Sync modal visibility transitions without wiping apiKey when TOTP is requested
  $effect(() => {
    const isOpen = open
    untrack(() => {
      if (isOpen && !wasOpen) {
        wasOpen = true
        const existing = getApiToken()
        if (!apiKey && existing) {
          apiKey = existing
        }
        if (totpRequired) {
          showTotp = true
        }
        errorMessage = initialMessage ?? ''
        requestAnimationFrame(() => {
          if (showTotp && apiKey) {
            totpInputEl?.focus()
          } else {
            keyInputEl?.focus()
          }
        })
      } else if (!isOpen && wasOpen) {
        wasOpen = false
        apiKey = ''
        showKey = false
        totpCode = ''
        showTotp = false
        submitting = false
        errorMessage = ''
      }
    })
  })

  // If a 401 TOTP prompt arrives while the modal is already open, reveal the TOTP input
  // while preserving whatever API key the operator already entered.
  $effect(() => {
    if (open && totpRequired) {
      showTotp = true
      if (initialMessage) {
        errorMessage = initialMessage
      }
      requestAnimationFrame(() => totpInputEl?.focus())
    }
  })

  // Escape key closes modal when focus is outside the dialog
  $effect(() => {
    if (!open) return
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape' && !submitting) {
        e.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  })

  function handleDialogKeyDown(e: KeyboardEvent) {
    e.stopPropagation()
    if (e.key === 'Escape' && !submitting) {
      e.preventDefault()
      onClose()
    }
  }

  function handleTotpInput(e: Event) {
    const target = e.currentTarget as HTMLInputElement
    const digitsOnly = target.value.replace(/\D/g, '').slice(0, 6)
    totpCode = digitsOnly
    target.value = digitsOnly
  }

  async function handleSubmit(e: SubmitEvent) {
    e.preventDefault()
    if (submitting) return

    const trimmedKey = apiKey.trim()
    if (!trimmedKey) {
      errorMessage = 'Please enter your operator API key.'
      keyInputEl?.focus()
      return
    }

    const cleanedTotp = totpCode.replace(/\D/g, '').trim()
    if (showTotp && cleanedTotp.length > 0 && cleanedTotp.length !== 6) {
      errorMessage = 'TOTP code must be exactly 6 digits.'
      totpInputEl?.focus()
      return
    }

    const candidateTotp = showTotp && cleanedTotp.length === 6 ? cleanedTotp : null

    submitting = true
    errorMessage = ''

    try {
      const result = await probeAuth(trimmedKey, candidateTotp)
      if (result.ok) {
        setApiToken(trimmedKey)
        // TOTP codes are single-use; clear after probeAuth consumes it so it is never replayed
        setTotpCode(null)
        onSuccess()
        return
      }

      if (result.status === 401 && result.totpRequired) {
        // Preserve entered API key in $state, reveal 6-digit X-TOTP-Code input, and keep modal open
        showTotp = true
        totpCode = ''
        errorMessage = result.message || 'TOTP code required (X-TOTP-Code header)'
        requestAnimationFrame(() => totpInputEl?.focus())
        return
      }

      if (result.status === 401) {
        // Generic invalid-key 401: sessionStorage was never mutated; preserve any existing session
        errorMessage =
          result.message && result.message !== 'Unauthorized'
            ? result.message
            : 'Invalid API key. Check your key and try again.'
        requestAnimationFrame(() => keyInputEl?.focus())
        return
      }

      errorMessage = result.message || `Sign-in verification failed (HTTP ${result.status})`
    } finally {
      submitting = false
    }
  }
</script>

{#if open}
  <div
    class="signin-backdrop"
    role="presentation"
    onclick={() => { if (!submitting) onClose() }}
  >
    <div
      class="signin-dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="signin-modal-title"
      tabindex="-1"
      onclick={(e) => e.stopPropagation()}
      onkeydown={handleDialogKeyDown}
    >
      <div class="signin-header">
        <div class="signin-title-row">
          <svg width="18" height="18" viewBox="0 0 22 22" fill="none" aria-hidden="true">
            <path
              d="M11 2L3 5.5V11C3 15.4 6.6 19.4 11 20.5C15.4 19.4 19 15.4 19 11V5.5L11 2Z"
              fill="rgba(0,212,255,0.1)"
              stroke="var(--accent-cyan)"
              stroke-width="1.4"
            />
            <circle cx="11" cy="11" r="2.6" fill="none" stroke="var(--accent-cyan)" stroke-width="1.3"/>
          </svg>
          <div>
            <h2 id="signin-modal-title">Operator Sign In</h2>
            <p class="signin-subtitle">Authenticate with your AI-SOC-Brain API key</p>
          </div>
        </div>
        <button
          type="button"
          class="signin-close"
          aria-label="Close sign-in dialog"
          disabled={submitting}
          onclick={onClose}
        >
          ✕
        </button>
      </div>

      <form class="signin-form" novalidate onsubmit={handleSubmit}>
        <div class="field-group">
          <label class="field-label" for="signin-api-key">API Key</label>
          <div class="input-with-toggle">
            <input
              id="signin-api-key"
              bind:this={keyInputEl}
              bind:value={apiKey}
              type={showKey ? 'text' : 'password'}
              placeholder="Paste operator API key…"
              autocomplete="current-password"
              spellcheck="false"
              disabled={submitting}
              class="signin-input mono-input"
            />
            <button
              type="button"
              class="toggle-vis-btn"
              onclick={() => { showKey = !showKey }}
              disabled={submitting}
              aria-label={showKey ? 'Hide API key' : 'Show API key'}
            >
              {showKey ? 'Hide' : 'Show'}
            </button>
          </div>
          <span class="field-hint">Stored in this tab's sessionStorage only — cleared when the tab closes.</span>
        </div>

        {#if showTotp}
          <div class="field-group totp-group">
            <label class="field-label" for="signin-totp-code">
              6-Digit TOTP Code <span class="header-tag">X-TOTP-Code</span>
            </label>
            <input
              id="signin-totp-code"
              bind:this={totpInputEl}
              value={totpCode}
              oninput={handleTotpInput}
              type="text"
              inputmode="numeric"
              pattern="[0-9]{6}"
              maxlength="6"
              placeholder="000000"
              autocomplete="one-time-code"
              spellcheck="false"
              disabled={submitting}
              class="signin-input totp-input"
            />
            <span class="field-hint">Enter the 6-digit code from your authenticator app. Kept in memory only.</span>
          </div>
        {:else}
          <button
            type="button"
            class="totp-toggle-link"
            disabled={submitting}
            onclick={() => {
              showTotp = true
              requestAnimationFrame(() => totpInputEl?.focus())
            }}
          >
            + Account uses TOTP 2FA? Enter 6-digit code
          </button>
        {/if}

        {#if errorMessage}
          <div class="signin-error" role="alert">
            {errorMessage}
          </div>
        {/if}

        <div class="signin-actions">
          <button
            type="button"
            class="btn"
            disabled={submitting}
            onclick={onClose}
          >
            Cancel
          </button>
          <button
            type="submit"
            class="btn btn-primary"
            disabled={submitting}
          >
            {#if submitting}
              Verifying…
            {:else if showTotp}
              Verify &amp; Sign In
            {:else}
              Sign In
            {/if}
          </button>
        </div>
      </form>
    </div>
  </div>
{/if}

<style>
  .signin-backdrop {
    position: fixed;
    inset: 0;
    z-index: 1200;
    background: rgba(3, 7, 18, 0.78);
    backdrop-filter: blur(4px);
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 16px;
  }

  .signin-dialog {
    width: 100%;
    max-width: 440px;
    background: var(--bg-card);
    border: 1px solid var(--border-hover);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow-md), 0 0 32px rgba(0, 212, 255, 0.08);
    padding: 22px 24px;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }

  .signin-header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 12px;
  }

  .signin-title-row {
    display: flex;
    align-items: center;
    gap: 11px;
  }

  .signin-title-row h2 {
    font-size: 16px;
    font-weight: 600;
    color: var(--text-primary);
    line-height: 1.25;
  }

  .signin-subtitle {
    font-size: 12px;
    color: var(--text-secondary);
    margin-top: 2px;
  }

  .signin-close {
    background: none;
    border: 1px solid transparent;
    border-radius: var(--radius-sm);
    color: var(--text-muted);
    cursor: pointer;
    font-size: 13px;
    padding: 3px 6px;
    line-height: 1;
    transition: color 0.12s, background 0.12s;
  }

  .signin-close:hover:not(:disabled) {
    color: var(--text-primary);
    background: var(--bg-hover);
  }

  .signin-form {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  .field-group {
    display: flex;
    flex-direction: column;
    gap: 5px;
  }

  .field-label {
    font-size: 12px;
    font-weight: 500;
    color: var(--text-secondary);
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .header-tag {
    font-family: var(--font-mono);
    font-size: 10px;
    color: var(--accent-cyan);
    background: rgba(0, 212, 255, 0.1);
    border: 1px solid rgba(0, 212, 255, 0.25);
    border-radius: 4px;
    padding: 1px 5px;
  }

  .input-with-toggle {
    display: flex;
    gap: 6px;
  }

  .signin-input {
    flex: 1;
    width: 100%;
    padding: 8px 10px;
    font-size: 13px;
    background: var(--bg-secondary);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    color: var(--text-primary);
  }

  .mono-input {
    font-family: var(--font-mono);
    font-size: 12.5px;
  }

  .totp-input {
    font-family: var(--font-mono);
    font-size: 18px;
    letter-spacing: 0.35em;
    text-align: center;
    font-variant-numeric: tabular-nums;
  }

  .toggle-vis-btn {
    padding: 0 10px;
    font-size: 11.5px;
    font-family: var(--font-sans);
    background: var(--bg-tertiary);
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    color: var(--text-secondary);
    cursor: pointer;
    flex-shrink: 0;
  }

  .toggle-vis-btn:hover:not(:disabled) {
    color: var(--text-primary);
    border-color: var(--border-hover);
  }

  .field-hint {
    font-size: 11px;
    color: var(--text-muted);
  }

  .totp-toggle-link {
    align-self: flex-start;
    background: none;
    border: none;
    padding: 0;
    color: var(--accent-cyan);
    font-size: 12px;
    font-family: var(--font-sans);
    cursor: pointer;
    opacity: 0.85;
  }

  .totp-toggle-link:hover:not(:disabled) {
    opacity: 1;
    text-decoration: underline;
  }

  .signin-error {
    background: rgba(239, 68, 68, 0.12);
    border: 1px solid rgba(239, 68, 68, 0.35);
    border-radius: var(--radius-sm);
    color: #fca5a5;
    font-size: 12.5px;
    padding: 8px 11px;
    line-height: 1.4;
  }

  .signin-actions {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 4px;
  }
</style>
