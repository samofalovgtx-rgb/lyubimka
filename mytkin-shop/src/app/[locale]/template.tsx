// Короткий fade при переходе между страницами. На CSS: шаблон монтируется заново при каждой навигации,
// а контент не ждёт загрузки JS (не ухудшает LCP).
export default function Template({ children }: { children: React.ReactNode }) {
  return <div className="page-fade">{children}</div>;
}
