import { createRoot } from "react-dom/client";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, errorText } from "./api";
import type { User } from "./api";
import { Auth } from "./Auth";
import { Analysis } from "./Analysis";
import { Catalog } from "./Catalog";
import { Results, Wizard } from "./Selection";
import Workspace from "./Workspace";
import "./base.css";

const workspacePages = new Set(["gardens", "preferences", "history", "expert", "admin"]);
function readLocation() {
  const [page, id] = window.location.hash.slice(1).split("/");
  return { page: page || "catalog", id };
}

function homeFor(user: User) {
  if (user.roles.includes("BUYER")) return "gardens";
  if (user.roles.includes("EXPERT")) return "expert";
  return user.roles.includes("ADMIN") ? "admin" : "catalog";
}

function canOpen(user: User, page: string) {
  if (page === "expert") return user.roles.includes("EXPERT");
  if (page === "admin") return user.roles.includes("ADMIN");
  return user.roles.includes("BUYER");
}

function App() {
  const [route, setRoute] = useState(readLocation);
  const [user, setUser] = useState<User | null>(null);
  const [loadingSession, setLoadingSession] = useState(true);
  const [training, setTraining] = useState(false);
  const [sessionError, setSessionError] = useState("");
  const [pending, setPending] = useState(false);
  const [registeredEmail, setRegisteredEmail] = useState("");
  const afterLogin = useRef<string | null>(null);
  const main = useRef<HTMLElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    const updateRoute = () => {
      if (location.hash === "#content") return;
      setRoute(readLocation());
      window.scrollTo(0, 0);
      main.current?.focus({ preventScroll: true });
    };
    window.addEventListener("hashchange", updateRoute);
    api<User>("/users/me", { signal: controller.signal }).then(setUser).catch((error: unknown) => {
      if (!controller.signal.aborted && !(error instanceof ApiError && error.status === 401)) {
        setSessionError(errorText(error));
      }
    }).finally(() => {
      if (!controller.signal.aborted) setLoadingSession(false);
    });
    api<{ items: unknown[] }>("/criteria/sets?provenance=DEMO&limit=1", { signal: controller.signal })
      .then(({ items }) => setTraining(items.length > 0)).catch(() => undefined);
    return () => {
      controller.abort();
      window.removeEventListener("hashchange", updateRoute);
    };
  }, []);

  const onLogin = (newUser: User) => {
    setUser(newUser);
    setSessionError("");
    const desired = afterLogin.current;
    afterLogin.current = null;
    location.hash = desired && canOpen(newUser, desired) ? desired : homeFor(newUser);
  };

  async function logout() {
    setPending(true);
    setSessionError("");
    try {
      await api<void>("/auth/logout", { method: "POST" });
      setUser(null);
      location.hash = "catalog";
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        setUser(null);
        location.hash = "login";
      } else setSessionError(errorText(error));
    } finally {
      setPending(false);
    }
  }

  const section = route.page;
  const buyer = Boolean(user?.roles.includes("BUYER"));
  const catalogActive = section === "catalog" || section === "plant";
  const wizardActive = ["wizard", "result", "compare", "analysis"].includes(section);
  const workspaceActive = workspacePages.has(section);

  function content() {
    if (section === "catalog" || section === "plant") return <Catalog plantId={route.id} />;
    if (section === "wizard") {
      return loadingSession ? <p className="notice" role="status">Проверяем сессию…</p> : <Wizard buyer={buyer} />;
    }
    if ((section === "result" || section === "compare") && route.id) {
      return <Results key={route.id} resultId={route.id} compare={section === "compare"} buyer={buyer} />;
    }
    if (section === "analysis" && route.id) return <Analysis key={route.id} resultId={route.id} />;
    if (section === "login" || section === "register") {
      return <Auth key={section} page={section} initialEmail={registeredEmail} onLogin={onLogin}
        onRegistered={(email) => { setRegisteredEmail(email); location.hash = "login"; }} />;
    }
    if (workspaceActive) {
      if (loadingSession) return <p className="notice" role="status">Проверяем сессию…</p>;
      if (!user) return <section className="panel access-panel"><h1>Войдите в кабинет</h1>
        <a className="button button-forest" href="#login" onClick={() => { afterLogin.current = section; }}>Войти</a>
      </section>;
      if (!canOpen(user, section)) return <section className="panel access-panel"><h1>Раздел недоступен</h1>
        <a className="button button-outline" href={"#" + homeFor(user)}>Вернуться</a>
      </section>;
      return <Workspace user={user} section={section} />;
    }
    return <section className="panel access-panel"><h1>Страница недоступна</h1>
      <a className="button button-outline" href="#catalog">Открыть каталог</a></section>;
  }

  return (
    <>
      <a className="skip" href="#content" onClick={(event) => { event.preventDefault(); main.current?.focus(); }}>К содержанию</a>
      <header className="site-header">
        <div className="shell header-layout">
          <a className="brand" href="#catalog" aria-label="PlantSelect, каталог">
            <span className="brand-mark" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
                <path d="M12 20v-7m0 2C7 15 4 12 4 6c5 0 8 3 8 7m0 4c0-6 3-10 8-11 0 5-2 9-8 9" />
              </svg>
            </span>
          </a>
          <nav className="main-nav" aria-label="Основное меню">
            <a href="#catalog" aria-current={catalogActive ? "page" : undefined}>Каталог</a>
            <a href="#wizard" aria-current={wizardActive ? "page" : undefined}>Подбор</a>
            <a href={"#" + (user ? homeFor(user) : "gardens")} aria-current={workspaceActive ? "page" : undefined}>Кабинет</a>
          </nav>
          <div className="account">
            {user
              ? <button className="button button-outline" type="button" onClick={logout} disabled={pending}>Выйти</button>
              : <a className="button button-outline" href="#login">Войти</a>}
          </div>
        </div>
      </header>
      <main className="shell main-shell" id="content" ref={main} tabIndex={-1}>
        {training && <p className="training-note">Учебный набор · предложения и оценки вымышлены</p>}
        {sessionError && <p className="inline-error" role="alert">{sessionError}</p>}
        {content()}
      </main>
      <footer className="site-footer">
        <div className="shell footer-layout">
          <strong>PlantSelect</strong>
          <nav aria-label="Разделы сайта">
            {buyer && <a href="#history">История</a>}
            {user?.roles.includes("EXPERT") && <a href="#expert">Оценки</a>}
            {user?.roles.includes("ADMIN") && <a href="#admin">Управление</a>}
            <a href="#wizard">Перейти к подбору →</a>
          </nav>
        </div>
      </footer>
    </>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
