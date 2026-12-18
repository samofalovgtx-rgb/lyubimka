"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, useSyncExternalStore } from "react";
import { AnimatePresence, motion } from "motion/react";
import { createOrder, completeMockPayment, retryPayment } from "@/app/actions/checkout";
import { cartTotal, useCart } from "@/lib/cart-store";
import { deliveryCost } from "@/lib/config";
import { formatPrice } from "@/lib/format";
import { imageSrc } from "@/lib/images-shared";
import { EASE } from "@/lib/motion";
import { checkoutSchema, fieldErrors } from "@/lib/validation";
import { cardBrand, digits, expiryValid, formatCardNumber, formatExpiry, luhn, mockAuthorize } from "@/lib/payments/test-cards";
import { lp } from "@/i18n/config";
import { useDict, useLocale } from "./LocaleProvider";
import { toneColor } from "./Placeholder";

type Phase = "form" | "processing" | "failed";
type Contact = {
  firstName: string;
  lastName: string;
  phone: string;
  email: string;
  deliveryMethod: "np_branch" | "np_courier";
  city: string;
  branch: string;
  address: string;
  comment: string;
  paymentMethod: "card" | "cod";
};

const noop = () => () => {};

function Field({
  id,
  label,
  error,
  children,
  className = "",
}: {
  id: string;
  label: string;
  error?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={className}>
      <label htmlFor={id} className="caps block text-mute">
        {label}
      </label>
      {children}
      {error && (
        <p id={`${id}-error`} className="mt-2 text-small text-clay">
          {error}
        </p>
      )}
    </div>
  );
}

const inputCls =
  "mt-2 h-11 w-full border-b border-line bg-transparent outline-none transition-colors duration-300 focus-visible:border-ink aria-[invalid=true]:border-clay";

export function CheckoutForm() {
  const t = useDict();
  const locale = useLocale();
  const router = useRouter();
  const hydrated = useSyncExternalStore(noop, () => true, () => false);
  const items = useCart((s) => s.items);
  const list = hydrated ? items : [];

  const [c, setC] = useState<Contact>({
    firstName: "",
    lastName: "",
    phone: "+380",
    email: "",
    deliveryMethod: "np_branch",
    city: "",
    branch: "",
    address: "",
    comment: "",
    paymentMethod: "card",
  });
  // Данные карты живут только в состоянии компонента: у полей нет name, они не попадают ни в FormData, ни на сервер.
  const [card, setCard] = useState({ number: "", expiry: "", cvc: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [phase, setPhase] = useState<Phase>("form");
  const [failReason, setFailReason] = useState<"declined" | "unsupported">("declined");
  const [busy, setBusy] = useState(false);
  const orderRef = useRef<{ number: number; token: string } | null>(null);
  const formRef = useRef<HTMLFormElement>(null);

  const subtotal = cartTotal(list);
  const delivery = list.length ? deliveryCost(c.deliveryMethod, subtotal) : 0;
  const total = subtotal + delivery;
  const brand = cardBrand(card.number);
  const locked = orderRef.current !== null;

  const set = <K extends keyof Contact>(k: K, v: Contact[K]) => {
    setC((s) => ({ ...s, [k]: v }));
    if (errors[k]) setErrors((e) => ({ ...e, [k]: "" }));
  };

  const msg = (key?: string) => (key ? ((t.errors as Record<string, string>)[key] ?? t.errors.required) : undefined);

  const validateCard = () => {
    const e: Record<string, string> = {};
    if (!luhn(card.number)) e.cardNumber = t.errors.cardNumber;
    const exp = expiryValid(card.expiry);
    if (exp === "format") e.cardExpiry = t.errors.cardExpiry;
    if (exp === "past") e.cardExpiry = t.errors.cardExpired;
    if (!/^\d{3}$/.test(card.cvc)) e.cardCvc = t.errors.cardCvc;
    return e;
  };

  const payload = () => ({
    ...c,
    branch: c.branch || undefined,
    address: c.address || undefined,
    comment: c.comment || undefined,
    locale,
    items: list.map((i) => ({ productId: i.productId, colorId: i.colorId, size: i.size, quantity: i.quantity })),
  });

  const focusFirstError = () =>
    requestAnimationFrame(() => formRef.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus());

  const confirmUrl = (ref: { number: number; token: string }) => `${lp(locale, `/order/${ref.number}`)}?t=${ref.token}`;

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setFormError(null);

    const parsed = checkoutSchema.safeParse(payload());
    const fe = parsed.success ? {} : Object.fromEntries(Object.entries(fieldErrors(parsed.error)).map(([k, v]) => [k, msg(v)!]));
    const ce = c.paymentMethod === "card" ? validateCard() : {};
    const all = { ...fe, ...ce };
    if (Object.keys(all).length > 0 && !locked) {
      setErrors(all);
      focusFirstError();
      return;
    }
    if (locked && Object.keys(ce).length > 0) {
      setErrors(ce);
      focusFirstError();
      return;
    }
    setErrors({});
    setBusy(true);

    try {
      let payment;
      if (!orderRef.current) {
        const res = await createOrder(payload());
        if (!res.ok) {
          setFormError(res.error === "stock" ? t.checkout.stockError : t.checkout.genericError);
          if (res.fields) setErrors(Object.fromEntries(Object.entries(res.fields).map(([k, v]) => [k, msg(v)!])));
          setBusy(false);
          return;
        }
        orderRef.current = { number: res.number, token: res.token };
        payment = res.payment;
      } else {
        payment = await retryPayment(orderRef.current.number, orderRef.current.token);
        if (!payment) {
          router.push(confirmUrl(orderRef.current));
          return;
        }
      }

      if (!payment) {
        // оплата при получении
        router.push(confirmUrl(orderRef.current));
        return;
      }
      if (payment.flow === "redirect" && payment.redirectUrl) {
        window.location.href = payment.redirectUrl;
        return;
      }

      setPhase("processing");
      const outcome = await mockAuthorize(card.number);
      if (outcome === "success") {
        await completeMockPayment(payment.paymentId, payment.callbackToken!, "success");
        router.push(confirmUrl(orderRef.current));
        return;
      }
      if (outcome === "declined") await completeMockPayment(payment.paymentId, payment.callbackToken!, "declined");
      setFailReason(outcome);
      setCard((s) => ({ ...s, cvc: "" }));
      setPhase("failed");
      setBusy(false);
    } catch {
      setFormError(t.checkout.genericError);
      setPhase("form");
      setBusy(false);
    }
  }

  // до чтения корзины из localStorage держим место, чтобы подвал не прыгал
  if (!hydrated) return <div className="mt-12 min-h-[70svh] border-t border-line" aria-busy="true" />;

  if (list.length === 0 && !orderRef.current) {
    return (
      <div className="mt-12 flex min-h-[70svh] flex-col items-start gap-6 border-t border-line py-16">
        <p className="display text-h3">{t.checkout.emptyCart}</p>
        <Link href={lp(locale, "/catalog")} className="caps link-line">
          {t.cart.continue}
        </Link>
      </div>
    );
  }

  const err = (k: string) => errors[k] || undefined;
  const aria = (k: string) => ({ "aria-invalid": Boolean(errors[k]), "aria-describedby": errors[k] ? `${k}-error` : undefined });

  return (
    <form ref={formRef} onSubmit={onSubmit} noValidate className="grid-12 mt-12 gap-y-14 lg:mt-16">
      <div className="col-span-12 flex flex-col gap-14 lg:col-span-7">
        {/* 01 Контакты */}
        <fieldset disabled={locked} className="grid grid-cols-12 gap-x-gap gap-y-6 border-t border-ink pt-5">
          <legend className="caps col-span-12 mb-2 float-left w-full">
            <span className="text-mute">01</span>&nbsp;&nbsp;{t.checkout.steps.contacts}
          </legend>
          <Field id="firstName" label={t.checkout.firstName} error={err("firstName")} className="col-span-12 sm:col-span-6">
            <input id="firstName" autoComplete="given-name" className={inputCls} value={c.firstName} onChange={(e) => set("firstName", e.target.value)} {...aria("firstName")} />
          </Field>
          <Field id="lastName" label={t.checkout.lastName} error={err("lastName")} className="col-span-12 sm:col-span-6">
            <input id="lastName" autoComplete="family-name" className={inputCls} value={c.lastName} onChange={(e) => set("lastName", e.target.value)} {...aria("lastName")} />
          </Field>
          <Field id="phone" label={t.checkout.phone} error={err("phone")} className="col-span-12 sm:col-span-6">
            <input
              id="phone"
              type="tel"
              inputMode="tel"
              autoComplete="tel"
              className={`${inputCls} tabular-nums`}
              value={c.phone}
              onChange={(e) => set("phone", "+" + digits(e.target.value).slice(0, 12))}
              {...aria("phone")}
            />
          </Field>
          <Field id="email" label={t.checkout.email} error={err("email")} className="col-span-12 sm:col-span-6">
            <input id="email" type="email" inputMode="email" autoComplete="email" className={inputCls} value={c.email} onChange={(e) => set("email", e.target.value)} {...aria("email")} />
          </Field>
        </fieldset>

        {/* 02 Доставка */}
        <fieldset disabled={locked} className="grid grid-cols-12 gap-x-gap gap-y-6 border-t border-ink pt-5">
          <legend className="caps col-span-12 mb-2 float-left w-full">
            <span className="text-mute">02</span>&nbsp;&nbsp;{t.checkout.steps.delivery}
          </legend>
          <div className="col-span-12 grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label={t.checkout.deliveryMethod}>
            {(["np_branch", "np_courier"] as const).map((m) => (
              <label key={m} className="cursor-pointer">
                <input type="radio" name="delivery" className="peer sr-only" checked={c.deliveryMethod === m} onChange={() => set("deliveryMethod", m)} />
                <span className="flex h-full flex-col gap-1 border border-line p-4 transition-colors duration-300 peer-checked:border-ink peer-focus-visible:outline peer-focus-visible:outline-1 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-clay">
                  <span>{m === "np_branch" ? t.checkout.npBranch : t.checkout.npCourier}</span>
                  <span className="text-small tabular-nums text-mute">
                    {subtotal >= 5000 ? t.checkout.free : formatPrice(deliveryCost(m, 0), locale)}
                  </span>
                </span>
              </label>
            ))}
          </div>
          <Field id="city" label={t.checkout.city} error={err("city")} className="col-span-12 sm:col-span-5">
            <input id="city" autoComplete="address-level2" className={inputCls} value={c.city} onChange={(e) => set("city", e.target.value)} {...aria("city")} />
          </Field>
          {c.deliveryMethod === "np_branch" ? (
            <Field id="branch" label={t.checkout.branch} error={err("branch")} className="col-span-12 sm:col-span-7">
              <input id="branch" className={inputCls} placeholder={t.checkout.branchPlaceholder} value={c.branch} onChange={(e) => set("branch", e.target.value)} {...aria("branch")} />
            </Field>
          ) : (
            <Field id="address" label={t.checkout.address} error={err("address")} className="col-span-12 sm:col-span-7">
              <input id="address" autoComplete="street-address" className={inputCls} placeholder={t.checkout.addressPlaceholder} value={c.address} onChange={(e) => set("address", e.target.value)} {...aria("address")} />
            </Field>
          )}
          <Field id="comment" label={t.checkout.comment} className="col-span-12">
            <textarea id="comment" rows={2} className={`${inputCls} h-auto resize-none py-2`} value={c.comment} onChange={(e) => set("comment", e.target.value)} />
          </Field>
        </fieldset>

        {/* 03 Оплата */}
        <fieldset className="grid grid-cols-12 gap-x-gap gap-y-6 border-t border-ink pt-5">
          <legend className="caps col-span-12 mb-2 float-left w-full">
            <span className="text-mute">03</span>&nbsp;&nbsp;{t.checkout.steps.payment}
          </legend>
          <p className="caps col-span-12 border border-clay px-4 py-3 text-clay" role="note">
            {t.checkout.testMode}
          </p>
          <div className="col-span-12 grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label={t.checkout.paymentMethod}>
            {(["card", "cod"] as const).map((m) => (
              <label key={m} className="cursor-pointer">
                <input type="radio" name="payment" className="peer sr-only" disabled={locked} checked={c.paymentMethod === m} onChange={() => set("paymentMethod", m)} />
                <span className="flex h-full items-center border border-line p-4 transition-colors duration-300 peer-checked:border-ink peer-disabled:text-mute peer-focus-visible:outline peer-focus-visible:outline-1 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-clay">
                  {m === "card" ? t.checkout.payCard : t.checkout.payCod}
                </span>
              </label>
            ))}
          </div>

          {c.paymentMethod === "card" ? (
            <div className="col-span-12 grid grid-cols-12 gap-x-gap gap-y-6">
              <Field id="cardNumber" label={t.checkout.cardNumber} error={err("cardNumber")} className="col-span-12">
                <div className="relative">
                  <input
                    id="cardNumber"
                    inputMode="numeric"
                    autoComplete="cc-number"
                    placeholder="0000 0000 0000 0000"
                    className={`${inputCls} pr-28 tabular-nums tracking-wider`}
                    value={card.number}
                    onChange={(e) => {
                      setCard((s) => ({ ...s, number: formatCardNumber(e.target.value) }));
                      setErrors((x) => ({ ...x, cardNumber: "" }));
                    }}
                    {...aria("cardNumber")}
                  />
                  <span className="caps absolute bottom-3 right-0 text-mute" aria-live="polite">
                    {brand ? <span className="sr-only">{t.checkout.cardBrand}: </span> : null}
                    {brand ?? ""}
                  </span>
                </div>
              </Field>
              <Field id="cardExpiry" label={t.checkout.cardExpiry} error={err("cardExpiry")} className="col-span-6">
                <input
                  id="cardExpiry"
                  inputMode="numeric"
                  autoComplete="cc-exp"
                  placeholder="MM / YY"
                  className={`${inputCls} tabular-nums`}
                  value={card.expiry}
                  onChange={(e) => {
                    setCard((s) => ({ ...s, expiry: formatExpiry(e.target.value) }));
                    setErrors((x) => ({ ...x, cardExpiry: "" }));
                  }}
                  {...aria("cardExpiry")}
                />
              </Field>
              <Field id="cardCvc" label={t.checkout.cardCvc} error={err("cardCvc")} className="col-span-6">
                <input
                  id="cardCvc"
                  inputMode="numeric"
                  autoComplete="cc-csc"
                  placeholder="000"
                  type="password"
                  className={`${inputCls} tabular-nums`}
                  value={card.cvc}
                  onChange={(e) => {
                    setCard((s) => ({ ...s, cvc: digits(e.target.value).slice(0, 3) }));
                    setErrors((x) => ({ ...x, cardCvc: "" }));
                  }}
                  {...aria("cardCvc")}
                />
              </Field>
              <p className="col-span-12 text-small text-mute">{t.checkout.cardHolderNote}</p>
            </div>
          ) : (
            <p className="col-span-12 text-small text-mute">{t.checkout.codNote}</p>
          )}
        </fieldset>
      </div>

      {/* Сводка */}
      <aside className="col-span-12 lg:col-span-4 lg:col-start-9" aria-labelledby="summary-title">
        <div className="lg:sticky lg:top-[calc(var(--spacing-header)+2.5rem)]">
          <h2 id="summary-title" className="caps border-b border-ink pb-3">
            {t.checkout.summary}
          </h2>
          <ul className="divide-y divide-line">
            {list.map((i) => (
              <li key={i.id} className="flex gap-4 py-4">
                <div className="relative aspect-[3/4] w-14 shrink-0 overflow-hidden" style={{ backgroundColor: toneColor(i.tone) }}>
                  {i.image && <Image src={imageSrc(i.image.key)} alt="" fill sizes="56px" className="object-cover" />}
                </div>
                <div className="flex flex-1 justify-between gap-3 text-small">
                  <span>
                    {i.name[locale]}
                    <span className="block text-mute">
                      {i.color[locale]} · {i.size} · ×{i.quantity}
                    </span>
                  </span>
                  <span className="tabular-nums">{formatPrice(i.price * i.quantity, locale)}</span>
                </div>
              </li>
            ))}
          </ul>
          <dl className="border-t border-line py-4 text-small">
            <div className="flex justify-between py-1">
              <dt className="text-mute">{t.checkout.subtotal}</dt>
              <dd className="tabular-nums">{formatPrice(subtotal, locale)}</dd>
            </div>
            <div className="flex justify-between py-1">
              <dt className="text-mute">{t.checkout.delivery}</dt>
              <dd className="tabular-nums">{delivery === 0 ? t.checkout.free : formatPrice(delivery, locale)}</dd>
            </div>
            <div className="mt-2 flex justify-between border-t border-line pt-3 text-body">
              <dt>{t.checkout.total}</dt>
              <dd className="tabular-nums">{formatPrice(total, locale)}</dd>
            </div>
          </dl>

          {formError && (
            <p className="mb-4 border border-clay px-4 py-3 text-small text-clay" role="alert">
              {formError}
            </p>
          )}

          <button type="submit" disabled={busy} className="caps h-13 w-full bg-ink text-paper transition-opacity duration-300 hover:opacity-85 disabled:opacity-60">
            {c.paymentMethod === "card" ? t.checkout.pay(formatPrice(total, locale)) : t.checkout.placeOrder}
          </button>
          <p className="mt-4 text-small text-mute">{t.checkout.secureNote}</p>
        </div>
      </aside>

      {/* Обработка платежа и ошибка оплаты */}
      <AnimatePresence>
        {phase !== "form" && (
          <motion.div
            className="fixed inset-0 z-50 flex items-center justify-center bg-paper/95 px-page"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.4, ease: EASE }}
            role={phase === "failed" ? "alertdialog" : "status"}
            aria-live="assertive"
            aria-labelledby="pay-status"
          >
            <div className="w-full max-w-md">
              {phase === "processing" ? (
                <>
                  <div className="relative h-px w-full overflow-hidden bg-line" aria-hidden>
                    <motion.div
                      className="absolute inset-y-0 left-0 w-1/3 bg-ink"
                      initial={{ x: "-100%" }}
                      animate={{ x: "300%" }}
                      transition={{ duration: 1.1, ease: EASE, repeat: Infinity }}
                    />
                  </div>
                  <p id="pay-status" className="display mt-8 text-h3">
                    {t.checkout.processing}
                  </p>
                  <p className="mt-3 text-small text-mute">{t.checkout.processingNote}</p>
                </>
              ) : (
                <>
                  <p className="caps text-clay">{orderRef.current ? `№${orderRef.current.number}` : ""}</p>
                  <p id="pay-status" className="display mt-4 text-h3">
                    {t.checkout.paymentFailed}
                  </p>
                  <p className="mt-4 text-small text-mute">{failReason === "unsupported" ? t.checkout.paymentUnsupported : t.checkout.paymentFailedText}</p>
                  <div className="mt-8 flex flex-col gap-3 sm:flex-row">
                    <button
                      type="button"
                      autoFocus
                      className="caps h-12 flex-1 bg-ink px-6 text-paper"
                      onClick={() => {
                        setPhase("form");
                        requestAnimationFrame(() => document.getElementById("cardNumber")?.focus());
                      }}
                    >
                      {t.checkout.retry}
                    </button>
                    {orderRef.current && (
                      <Link href={confirmUrl(orderRef.current)} className="caps flex h-12 flex-1 items-center justify-center border border-ink px-6">
                        {t.checkout.orderDetails}
                      </Link>
                    )}
                  </div>
                </>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </form>
  );
}
