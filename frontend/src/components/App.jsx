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

  useEffect(() => {
    const savedToken = getToken();
    if (savedToken && !demoHasEnded()) {
      setToken(savedToken);
    }
  }, []);

  async function signIn(request) {
    const data = await request;
    if (data.token) setToken(data.token);
    return data;
  }

  function handleLogout() {
    logout();
    setToken(null);
  }

  if (token) {
    return <ChatPage onLogout={handleLogout} />;
  }

  return (
    <LandingPage
      onDemo={() => signIn(startDemo())}
      onSendCode={sendCode}
      onVerify={(...details) => signIn(verifyCode(...details))}
    />
  );
}

export default App;
