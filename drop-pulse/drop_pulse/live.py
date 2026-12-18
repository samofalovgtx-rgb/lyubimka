"""Общее для просмотра ленты (CLI live и окно приложения): панель шансов, окно сайта, сводка."""
from __future__ import annotations

from .config import site_from_dict


def overlay_fn(cfg: dict, db_path: str, license_label: str = ""):
    """Данные для панели шансов в окне сайта: считаются по базе в отдельном потоке."""
    def fn() -> dict:
        from .odds import site_odds, to_payload
        stats, drops = site_odds(cfg, db_path)
        return to_payload(cfg, stats, drops, license_label=license_label)
    return fn


def viewer_cfg(cfg: dict) -> dict:
    """Окно сайта только для панели шансов (лента идёт из WS/HTTP)."""
    w = cfg.get("browser_window")
    opts = dict(w) if isinstance(w, dict) else {}
    opts.pop("enabled", None)
    return site_from_dict({"name": cfg["name"], "url": cfg.get("url"), "currency": cfg.get("currency", ""),
                           "cases": cfg.get("cases") or {}, "case_prices": cfg.get("case_prices"),
                           "source": {"type": "dom", "url": opts.pop("url", None) or cfg.get("url"),
                                      "watch_feed": False, **opts}})


def wants_window(cfg: dict) -> bool:
    w = cfg.get("browser_window")
    return bool(w.get("enabled", True)) if isinstance(w, dict) else bool(w)


async def drain(src) -> None:
    async for _ in src.messages():
        pass


def summary_text(cfg: dict, db_path: str) -> str | None:
    from .odds import overall_filter, site_odds, site_overall
    stats, drops = site_odds(cfg, db_path)
    if not drops:
        return None
    bad, checked = overall_filter(stats)
    enough = sum(1 for s in stats if s.enough)
    text = f"шансы: открытий кейсов {len(drops)}, кейсов с данными (≥30 открытий) {enough}"
    if checked:
        text += f", похожи на витрину {bad} из {checked} проверенных"
    ov = site_overall(stats)
    if ov["profit"] is not None:
        text += (f"; шанс окупить открытие на этом сайте {ov['profit']:.0%} "
                 f"(по {ov['cases_used']} из {ov['cases_total']} кейсов, витрина не считается)")
    return text + ". Подробно — панель в окне сайта или раздел «Шансы»."
