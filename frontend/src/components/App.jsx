import { useState, useEffect } from "react";
import {
  register,
  login,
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
    await request();
    setToken(getToken());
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
      onDemo={() => signIn(startDemo)}
      onLogin={(email, password) => signIn(() => login(email, password))}
      onRegister={(email, password) => signIn(() => register(email, password))}
    />
  );
}

export default App;
