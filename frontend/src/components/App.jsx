import { useState, useEffect } from "react";
import {
  sendCode,
  verifyCode,
  logout,
  getToken,
  startDemo,
  demoHasEnded,
} from "../services/auth";
import ChatPage from "./ChatPage";
import LandingPage from "./LandingPage";

function App() {
  const [token, setToken] = useState(null);
  const [demoEnded, setDemoEnded] = useState(false);
  const [signingUp, setSigningUp] = useState(false);

  useEffect(() => {
    if (demoHasEnded()) leave();
    else setToken(getToken());
  }, []);

  async function signIn(request) {
    const data = await request;
    if (data.token) setToken(data.token);
    return data;
  }

  function leave(toSignUp = false) {
    setDemoEnded(demoHasEnded());
    setSigningUp(toSignUp);
    logout();
    setToken(null);
  }

  if (token) {
    return <ChatPage onLogout={() => leave()} onSignUp={() => leave(true)} />;
  }

  return (
    <LandingPage
      demoEnded={demoEnded}
      signingUp={signingUp}
      onDemo={() => signIn(startDemo())}
      onSendCode={sendCode}
      onVerify={(...details) => signIn(verifyCode(...details))}
    />
  );
}

export default App;
