import { useState } from "react";
import type { FormEvent } from "react";
import { api, ApiError, errorText } from "./api";
import type { User } from "./api";

type Props = {
  page: "login" | "register";
  initialEmail: string;
  onLogin: (user: User) => void;
  onRegistered: (email: string) => void;
};

export function Auth({ page, initialEmail, onLogin, onRegistered }: Props) {
  const [email, setEmail] = useState(initialEmail);
  const [password, setPassword] = useState("");
  const [revealed, setRevealed] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const registering = page === "register";
  const action = registering ? "Создать аккаунт" : "Войти";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError("");
    try {
      const user = await api<User>("/auth/" + page, {
        method: "POST", body: { email: email.trim(), password },
      });
      if (registering) onRegistered(user.email);
      else onLogin(user);
    } catch (failure) {
      if (registering && failure instanceof ApiError && failure.status === 409) {
        setError("Аккаунт с таким адресом уже существует.");
      } else {
        setError(errorText(failure));
      }
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="auth-page">
      <a className="back-link" href="#catalog">← Каталог</a>
      <h1>{action}</h1>
      <div className="panel auth-panel">
        <p>{registering ? "Сохраняйте участки, пресеты и результаты подбора." : "Откройте сохранённые участки и историю подбора."}</p>
        <form onSubmit={submit} className="stack">
          <label>
            Электронная почта
            <input name="email" type="email" autoComplete="email" required maxLength={254}
              value={email} onChange={(event) => setEmail(event.target.value)} />
          </label>
          <div className="password-control">
            <label htmlFor="account-password">Пароль</label>
            <span className="password-field">
              <input id="account-password" name="password" type={revealed ? "text" : "password"} required
                minLength={registering ? 12 : 1} maxLength={128}
                autoComplete={registering ? "new-password" : "current-password"}
                value={password} onChange={(event) => setPassword(event.target.value)} />
              <button type="button" className="button button-outline" aria-pressed={revealed}
                onClick={() => setRevealed((value) => !value)}>
                {revealed ? "Скрыть" : "Показать"}
              </button>
            </span>
          </div>
          {registering && <p className="field-help">Не менее 12 символов.</p>}
          {error && <p className="inline-error" role="alert">{error}</p>}
          <button className="button button-forest" type="submit" disabled={pending}>
            {pending ? "Подождите…" : action}
          </button>
        </form>
        <p>{registering ? "Уже есть аккаунт? " : "Ещё нет аккаунта? "}
          <a href={registering ? "#login" : "#register"}>{registering ? "Войти" : "Создать аккаунт"}</a>
        </p>
      </div>
    </section>
  );
}
