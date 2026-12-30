import { useState } from "react";
import { REPO_URL } from "../config/constants";
import PasswordInput from "./PasswordInput";

const reducedMotion = () =>
  window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

function LandingPage({ onDemo, onLogin, onRegister }) {
  const [isLogin, setIsLogin] = useState(true);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState({ demo: "", form: "" });
  const [busy, setBusy] = useState(null);
  const [touched, setTouched] = useState(false);

  async function run(source, action) {
    setError({ demo: "", form: "" });
    setBusy(source);
    try {
      await action();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Something went wrong.";
      setError({ demo: "", form: "", [source]: message });
      setBusy(null);
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    run("form", () => (isLogin ? onLogin : onRegister)(email, password));
  }

  const action = isLogin ? "Log in" : "Register";
  const still = reducedMotion();

  return (
    <main className="landing">
      <section className="landing-intro">
        <p className="landing-brand">
          ReadLedger <a href="#account">Log in</a>
        </p>
        <h1>Track your reading by typing a sentence.</h1>
        <p className="landing-lead">
          Say "I read 40 pages of Dune" and it's logged. Ask how much you read
          this week, when you'll finish, or what to read next.
        </p>

        <div className="landing-actions">
          <button
            type="button"
            className="landing-primary"
            onClick={() => run("demo", onDemo)}
            disabled={busy !== null}
          >
            {busy === "demo" ? "Starting demo…" : "Try the demo"}
          </button>
          <a className="landing-secondary" href={REPO_URL}>
            View the code
          </a>
        </div>
        <p className="landing-hint">No sign-up. It opens with sample books.</p>
        {error.demo && (
          <div className="error landing-error" role="alert">
            {error.demo}
          </div>
        )}

        <div className="landing-build">
          <h2>How it's built</h2>
          <p>
            An LLM works out what you mean and writes the reply. Tested Python
            services do the saving and counting, and a reply about their results
            is checked against them before you see it.
          </p>
          <p>
            FastAPI, LangChain, PostgreSQL and React, by{" "}
            <a href="https://github.com/rohitxseth">Rohit Gupta</a>.{" "}
            <a href={`${REPO_URL}#architecture`}>Read the architecture</a>
          </p>
        </div>
      </section>

      <section className="landing-side">
        <video
          className="landing-video"
          src="/demo.mp4"
          poster="/demo-poster.jpg"
          width="620"
          height="848"
          aria-label="Recording of a ReadLedger chat: logging pages, correcting them, asking for weekly totals and getting a suggestion"
          autoPlay={!still}
          controls={still}
          loop
          muted
          playsInline
        />
      </section>

      <section id="account" className="auth-box" aria-label={action}>
        <h2>{isLogin ? "Log in to your account" : "Create an account"}</h2>
        <form
          onSubmit={handleSubmit}
          onPointerDown={() => setTouched(true)}
          onFocus={() => setTouched(true)}
        >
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
          <PasswordInput
            placeholder="Password"
            aria-label="Password"
            autoComplete={isLogin ? "current-password" : "new-password"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            readOnly={!touched}
            required
          />
          <button type="submit" disabled={busy !== null}>
            {action}
          </button>
        </form>
        {error.form && (
          <div className="error" role="alert">
            {error.form}
          </div>
        )}
        <div className="auth-toggle">
          {isLogin ? "Don't have an account?" : "Already have an account?"}
        </div>
        <div className="auth-toggle-btn">
          <button type="button" onClick={() => setIsLogin(!isLogin)}>
            {isLogin ? "Register" : "Log in"}
          </button>
        </div>
      </section>
    </main>
  );
}

export default LandingPage;
