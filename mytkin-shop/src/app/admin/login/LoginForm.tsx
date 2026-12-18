"use client";

import { useActionState, useState } from "react";
import { login } from "../actions";
import { Field, inputCls, Button } from "@/components/admin/ui";

export function LoginForm() {
  const [state, action, pending] = useActionState(login, {});
  // контролируемые поля: React 19 сбрасывает неконтролируемую форму после action
  const [loginValue, setLogin] = useState("");
  const [password, setPassword] = useState("");
  return (
    <form action={action} className="mt-8 flex flex-col gap-5" noValidate>
      <Field label="Логін" htmlFor="login" error={state.fields?.login}>
        <input id="login" name="login" value={loginValue} onChange={(e) => setLogin(e.target.value)} autoComplete="username" className={inputCls} aria-invalid={Boolean(state.fields?.login)} required />
      </Field>
      <Field label="Пароль" htmlFor="password" error={state.fields?.password}>
        <input id="password" name="password" value={password} onChange={(e) => setPassword(e.target.value)} type="password" autoComplete="current-password" className={inputCls} aria-invalid={Boolean(state.fields?.password)} required />
      </Field>
      {state.error && (
        <p className="border border-clay px-3 py-2 text-clay" role="alert">
          {state.error}
        </p>
      )}
      <Button type="submit" disabled={pending} variant="primary">
        {pending ? "Перевіряємо…" : "Увійти"}
      </Button>
    </form>
  );
}
