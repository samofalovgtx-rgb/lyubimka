"use client";

import { useActionState, useState } from "react";
import { subscribe } from "@/app/actions/subscribe";
import { subscribeSchema } from "@/lib/validation";
import { useDict, useLocale } from "./LocaleProvider";

export function Newsletter() {
  const t = useDict();
  const locale = useLocale();
  const [state, action, pending] = useActionState(subscribe, { ok: false });
  const [clientError, setClientError] = useState<string | null>(null);
  const error = clientError ?? (state.error ? t.errors.email : null);

  return (
    <section className="px-page" aria-labelledby="newsletter-label">
      <form
        action={action}
        noValidate
        onSubmit={(e) => {
          const email = new FormData(e.currentTarget).get("email");
          const ok = subscribeSchema.safeParse({ email }).success;
          setClientError(ok ? null : t.errors.email);
          if (!ok) e.preventDefault();
        }}
        className="grid-12 items-center gap-y-4 border-y border-line py-6"
      >
        <input type="hidden" name="locale" value={locale} />
        <p id="newsletter-label" className="caps col-span-12 lg:col-span-2">
          {t.home.newsletterLabel}
        </p>
        <p className="col-span-12 text-small text-mute lg:col-span-4">{t.home.newsletterText}</p>
        {state.ok ? (
          <p className="col-span-12 text-small lg:col-span-6" role="status">
            {t.home.subscribed}
          </p>
        ) : (
          <>
            <label className="col-span-12 sm:col-span-8 lg:col-span-4">
              <span className="sr-only">{t.home.emailPlaceholder}</span>
              <input
                name="email"
                type="email"
                inputMode="email"
                autoComplete="email"
                placeholder={t.home.emailPlaceholder}
                aria-invalid={Boolean(error)}
                aria-describedby={error ? "newsletter-error" : undefined}
                className="w-full border-b border-ink bg-transparent py-2 outline-none focus-visible:border-clay"
              />
              {error && (
                <span id="newsletter-error" className="mt-2 block text-small text-clay">
                  {error}
                </span>
              )}
            </label>
            <button type="submit" disabled={pending} className="caps link-line col-span-12 justify-self-start sm:col-span-4 sm:justify-self-end lg:col-span-2">
              {t.home.subscribe}
            </button>
          </>
        )}
      </form>
    </section>
  );
}
