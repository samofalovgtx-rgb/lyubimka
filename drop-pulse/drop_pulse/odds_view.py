"""Вывод шансов по кейсам в консоль (rich)."""
from __future__ import annotations

from rich.panel import Panel
from rich.table import Table

from .feed import fmt_price
from .odds import CaseStat, overall_filter, site_overall

FOOTER = ("Каждое открытие независимо: шанс не растёт оттого, что предмет давно не выпадал, "
          "и не зависит от времени суток или «активности» ленты.")


def _pct(x: float | None, digits: int = 1) -> str:
    if x is None:
        return "—"
    v = x * 100
    if 0 < v < 0.1:
        return "<0.1%"
    return f"{v:.{digits}f}%"


def feed_label(s: CaseStat) -> str:
    if not s.enough:
        return "[dim]мало данных[/]"
    if s.filtered is None:
        return "[yellow]нет цены кейса[/]"
    return "[bold red]витрина ⚠[/]" if s.filtered else "[green]похожа на полную[/]"


def render_summary(console, site: str, stats: list[CaseStat], currency: str, top: int = 25) -> None:
    t = Table(title=f"Кейсы {site} по ленте", show_lines=False)
    for col, j in (("№", "right"), ("кейс", "left"), ("цена", "right"), ("открытий", "right"),
                   ("дешевле цены", "right"), ("ср. дроп / цена", "right"), ("лента", "left")):
        t.add_column(col, justify=j)
    for i, s in enumerate(stats[:top], 1):
        t.add_row(str(i), s.case[:28], f"{fmt_price(s.price)} {currency}" if s.price else "—", str(s.n),
                  _pct(s.cheap_share, 0), _pct(s.rtp_feed, 0), feed_label(s))
    console.print(t)
    bad, checked = overall_filter(stats)
    if checked:
        if bad:
            console.print(f"[bold red]⚠ {bad} из {checked} проверенных кейсов похожи на витрину:[/] лента показывает "
                          "в основном дорогие дропы. Для них показывается доля в ленте, а не шанс открытия.")
        else:
            console.print(f"[green]{checked} проверенных кейсов похожи на полную ленту.[/]")
    ov = site_overall(stats)
    if ov["profit"] is not None:
        console.print(f"[bold]Шанс окупить открытие на {site}: {_pct(ov['profit'], 0)}[/] "
                      f"(95%: {_pct(ov['profit_lo'], 0)}–{_pct(ov['profit_hi'], 0)}), кейс в среднем возвращает "
                      f"{_pct(ov['rtp'], 0)} цены. Посчитано по {ov['cases_used']} из {ov['cases_total']} кейсов этого "
                      "сайта: витрина и кейсы с малым числом открытий не считаются.", soft_wrap=True)


def render_case(console, s: CaseStat, currency: str, top: int = 25) -> None:
    head = f"[bold]{s.case}[/] — цена {fmt_price(s.price)} {currency} · открытий в ленте: {s.n}" if s.price else \
        f"[bold]{s.case}[/] — цена неизвестна · открытий в ленте: {s.n}"
    if s.avg_drop is not None:
        head += f"\nсредний дроп по ленте: {fmt_price(s.avg_drop)} {currency}"
        if s.rtp_feed is not None:
            head += f" ({_pct(s.rtp_feed, 0)} цены кейса)"
    if s.declared_rtp is not None:
        head += f"\nвозврат по заявленным шансам: {_pct(s.declared_rtp, 0)} цены кейса"
    console.print(Panel(head, expand=False))

    shares_are_odds = s.filtered is False
    if not s.enough:
        console.print(f"[yellow]Мало данных: нужно хотя бы 30 открытий этого кейса в ленте, пока {s.n}.[/]")
    if s.filtered:
        console.print(Panel(
            "[bold red]Это не шансы.[/] Лента похожа на витрину выигрышей:\n  • " + "\n  • ".join(s.reasons) +
            "\nПоэтому ниже — [bold]доля предмета в ленте[/]. Настоящий шанс получить дорогой предмет [bold]ниже[/], "
            "насколько — по ленте узнать нельзя.", border_style="red", expand=False))
    elif s.filtered is None and s.enough:
        console.print("[yellow]Цена кейса неизвестна, поэтому нельзя проверить, полная ли лента. "
                      "Ниже — доля в ленте; впишите цену в sites/<сайт>.yaml → cases, и появится проверка.[/]")

    has_decl = any(i.declared is not None for i in s.items)
    t = Table(show_lines=False)
    t.add_column("предмет", overflow="ellipsis", max_width=40)
    t.add_column("выпало" if shares_are_odds else "в ленте", justify="right")
    t.add_column("шанс (оценка)" if shares_are_odds else "доля в ленте", justify="right")
    t.add_column("95% интервал", justify="right")
    t.add_column("ср. цена", justify="right")
    if shares_are_odds:
        t.add_column("открытий для 50%", justify="right")
        t.add_column("для 90%", justify="right")
    if has_decl:
        t.add_column("заявлено", justify="right")
        t.add_column("сверка", justify="left")
    for it in s.items[:top]:
        row = [it.item, str(it.count), _pct(it.share, 2), f"{_pct(it.lo, 2)}–{_pct(it.hi, 2)}",
               f"{fmt_price(it.avg_price)} {currency}" if it.avg_price is not None else "—"]
        if shares_are_odds:
            row += [str(it.n50 or "—"), str(it.n90 or "—")]
        if has_decl:
            color = {"сходится": "green", "реже заявленного": "red", "чаще заявленного": "yellow"}.get(it.verdict or "", "dim")
            row += [_pct(it.declared, 2), f"[{color}]{it.verdict or '—'}[/]"]
        t.add_row(*row)
    console.print(t)
    if len(s.items) > top:
        console.print(f"[dim]… ещё предметов: {len(s.items) - top}[/]")
    console.print(f"[dim]{FOOTER}[/]")
