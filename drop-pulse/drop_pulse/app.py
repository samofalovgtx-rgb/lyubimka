"""Меню в консоли (HeadLessDROP.exe menu): прежний вид программы без окна приложения."""
from __future__ import annotations

from rich.panel import Panel
from rich.prompt import Prompt

from .resources import site_files, work_dir

TITLE = ("[bold]HeadLessDROP[/] — монитор live-ленты дропов CS2-кейс сайтов\n"
         "[dim]Только читает ленту: ничего не открывает, не ставит и не входит в аккаунт.[/]")


def menu(console, run) -> int:
    while True:
        sites = site_files()
        names = [p.stem for p in sites]
        console.print(Panel(TITLE, expand=False))
        console.print(f"Папка программы: [cyan]{work_dir()}[/]   Сайты: {', '.join(names) or 'нет файлов в sites/'}\n")
        console.print("  [bold]1[/]  Смотреть ленту — все сайты сразу (в окнах сайтов — панель шансов)")
        console.print("  [bold]2[/]  Смотреть ленту — один сайт")
        console.print("  [bold]3[/]  Шансы по кейсам (по накопленной ленте)")
        console.print("  [bold]4[/]  Записать ленту в файлы для разработчика (папка fixtures)")
        console.print("  [bold]5[/]  Отчёт по накопленным данным")
        console.print("  [bold]6[/]  Проверка работы (самотест)")
        console.print("  [bold]0[/]  Выход\n")
        choice = Prompt.ask("Выберите", choices=["1", "2", "3", "4", "5", "6", "0"], default="1")
        if choice == "0":
            return 0
        argv: list[str] | None = None
        site_args = [a for p in sites for a in ("--site", str(p))]
        if choice == "1":
            argv = ["live", *site_args]
        elif choice in ("2", "3", "5"):
            for i, n in enumerate(names, 1):
                console.print(f"  [bold]{i}[/]  {n}")
            k = Prompt.ask("Номер сайта", choices=[str(i) for i in range(1, len(names) + 1)], default="1")
            site = str(sites[int(k) - 1])
            argv = {"2": ["live", "--site", site], "3": ["odds", "--site", site, "--pick"],
                    "5": ["report", "--site", site]}[choice]
        elif choice == "4":
            minutes = Prompt.ask("Сколько минут писать", default="25")
            argv = ["record", "--minutes", minutes, *site_args]
        elif choice == "6":
            argv = ["selftest"]
        if choice in ("1", "2", "4"):
            console.print("[dim]Остановить — Ctrl+C. Окна браузера можно не закрывать: программа закроет их сама. "
                          "Закроете окно — остановится только этот сайт.[/]")
        try:
            run(argv)
        except KeyboardInterrupt:
            pass
        except SystemExit:
            pass
        Prompt.ask("\n[dim]Нажмите Enter, чтобы вернуться в меню[/]", default="", show_default=False)
