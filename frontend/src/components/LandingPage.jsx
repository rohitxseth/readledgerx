import { useState } from "react";
import { REPO_URL } from "../config/constants";
import LoginForm from "./LoginForm";

const reducedMotion = () =>
  window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

function LandingPage({ onDemo, onSendCode, onVerify }) {
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);

  async function startDemo() {
    setError("");
    setStarting(true);
    try {
      await onDemo();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
      setStarting(false);
    }
  }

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
            onClick={startDemo}
            disabled={starting}
          >
            {starting ? "Starting demo…" : "Try the demo"}
          </button>
          <a className="landing-secondary" href={REPO_URL}>
            View the code
          </a>
        </div>
        <p className="landing-hint">No sign-up. It opens with sample books.</p>
        {error && (
          <div className="error landing-error" role="alert">
            {error}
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

      <LoginForm onSendCode={onSendCode} onVerify={onVerify} />
    </main>
  );
}

export default LandingPage;
