import { useState } from "react";

const TITLES = {
  email: "Log in or register",
  code: "Enter your code",
  name: "What's your name?",
};
const ACTIONS = { email: "Email me a code", code: "Log in", name: "Continue" };

function LoginForm({ onSendCode, onVerify }) {
  const [step, setStep] = useState("email");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [touched, setTouched] = useState(false);

  function goTo(nextStep) {
    setNotice("");
    setError("");
    setStep(nextStep);
  }

  async function run(action) {
    setNotice("");
    setError("");
    setBusy(true);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
      setCode("");
      if (step === "name") setStep("code");
    }
    setBusy(false);
  }

  function requestCode() {
    run(async () => {
      await onSendCode(email);
      goTo("code");
      setCode("");
      if (step === "code") setNotice("Your code is on its way.");
    });
  }

  function verify(digits) {
    run(async () => {
      const { name_needed } = await onVerify(email, digits, name);
      if (name_needed) goTo("name");
    });
  }

  function handleCodeChange(e) {
    const digits = e.target.value.replace(/\D/g, "").slice(0, 6);
    setCode(digits);
    if (digits.length === 6) verify(digits);
  }

  function handleSubmit(e) {
    e.preventDefault();
    if (step === "email") requestCode();
    else verify(code);
  }

  return (
    <section id="account" className="auth-box" aria-label={TITLES.email}>
      <h2>{TITLES[step]}</h2>
      <form
        onSubmit={handleSubmit}
        onPointerDown={() => setTouched(true)}
        onFocus={() => setTouched(true)}
      >
        {step === "email" && (
          <input
            type="email"
            placeholder="Email"
            aria-label="Email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            readOnly={!touched}
            required
          />
        )}
        {step === "code" && (
          <input
            className="auth-code"
            inputMode="numeric"
            placeholder="6-digit code"
            aria-label="6-digit code"
            autoComplete="one-time-code"
            pattern="[0-9]{6}"
            value={code}
            onChange={handleCodeChange}
            readOnly={busy}
            autoFocus
            required
          />
        )}
        {step === "name" && (
          <input
            placeholder="Name"
            aria-label="Name"
            autoComplete="name"
            maxLength={80}
            pattern=".*\S.*"
            value={name}
            onChange={(e) => setName(e.target.value)}
            autoFocus
            required
          />
        )}
        <button type="submit" disabled={busy}>
          {ACTIONS[step]}
        </button>
      </form>
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
      {step === "email" && (
        <p className="auth-note">
          No password needed. If you're new, this creates your account.
        </p>
      )}
      {notice && (
        <p className="auth-note" role="status">
          {notice}
        </p>
      )}
      {step === "code" && (
        <>
          <p className="auth-note">
            We sent it to <strong>{email}</strong>. If it isn't there in a
            minute, look in your spam folder.
          </p>
          <div className="auth-links">
            <button type="button" onClick={requestCode} disabled={busy}>
              Send a new code
            </button>
            <button type="button" onClick={() => goTo("email")} disabled={busy}>
              Use another email
            </button>
          </div>
        </>
      )}
    </section>
  );
}

export default LoginForm;
