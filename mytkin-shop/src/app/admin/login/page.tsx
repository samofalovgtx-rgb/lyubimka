import { redirect } from "next/navigation";
import { getAdmin } from "@/lib/auth";
import { LoginForm } from "./LoginForm";

export const metadata = { title: "Вхід" };

export default async function LoginPage() {
  if (await getAdmin()) redirect("/admin/products");
  return (
    <main className="flex min-h-dvh items-center justify-center px-5">
      <div className="w-full max-w-sm">
        <p className="caps tracking-[0.32em]">MYTKIN SHOP</p>
        <h1 className="mt-2 text-body text-mute">Панель адміністратора</h1>
        <LoginForm />
      </div>
    </main>
  );
}
