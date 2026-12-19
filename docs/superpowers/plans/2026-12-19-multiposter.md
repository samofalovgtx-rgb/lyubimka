# МультиПостер Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Windows-программа, которая публикует видео в 5 TikTok и 5 YouTube аккаунтов через официальные API и показывает аналитику.

**Architecture:** Python-пакет `mposter` поднимает локальный HTTP-сервер на 127.0.0.1:47321, отдаёт веб-интерфейс и JSON API; фоновые потоки выполняют загрузки; SQLite в `data\`. Клиенты TikTok/YouTube — тонкие обёртки над `requests.Session`, внедряемые в сервисы (для тестов).

**Tech Stack:** Python 3.12, `requests`, stdlib (`http.server`, `sqlite3`, `ctypes` для DPAPI), ванильный HTML/CSS/JS с SVG-графиками; тесты `pytest` + `responses`; сборка PyInstaller в GitHub Actions (windows-latest).

**Spec:** `docs/superpowers/specs/2026-12-19-multiposter-design.md`

## Global Constraints
- Порт `47321`, redirect `http://127.0.0.1:47321/callback/` для обоих провайдеров.
- 5 слотов TikTok + 5 слотов YouTube (константа `SLOTS_PER_PLATFORM = 5`).
- Одна runtime-зависимость: `requests`. Без CDN: все файлы интерфейса локальные.
- Токены на диске только через `crypto.protect` (DPAPI на Windows).
- TikTok PKCE: `code_challenge = sha256(verifier).hexdigest()`; Google PKCE: base64url без `=`.
- TikTok scopes: `user.info.basic,user.info.profile,user.info.stats,video.list,video.publish,video.upload`.
- Google scopes: `youtube.upload youtube.readonly yt-analytics.readonly` (полные URL `https://www.googleapis.com/auth/...`).
- Тексты интерфейса и ошибок — по-русски.

## Review Focus
1. Видео на несколько ГБ — файл никогда не читается целиком; части читаются по одной (тест на план частей для 3 ГБ и на потоковую загрузку).
2. Протухший токен TikTok (24 ч) / Google (1 ч) — автообновление перед вызовом; если обновить нельзя, аккаунт помечается `needs_reconnect`, задача падает с понятным текстом.
3. Программу закрыли посреди загрузки — при старте задачи `uploading/processing` становятся `failed` с текстом «Прервано: программа была закрыта» и доступны для «Повторить».
4. Обрыв сети на части YouTube — повтор с запросом смещения (`Content-Range: bytes */N`), до 5 попыток.
5. Кириллица/эмодзи в подписи: TikTok ≤ 2200 UTF-16 единиц, YouTube-название ≤ 100 символов и без `<`/`>`; один и тот же аккаунт нельзя подключить в два слота.

---

### Task 1: Каркас, пути, хранилище, шифрование

**Files:**
- Create: `multiposter/mposter/__init__.py`, `paths.py`, `crypto.py`, `db.py`
- Create: `multiposter/requirements.txt` (`requests`), `multiposter/requirements-dev.txt` (`pytest`, `responses`), `multiposter/pytest.ini`
- Test: `multiposter/tests/test_db.py`, `multiposter/tests/test_crypto.py`

**Interfaces:**
- Produces: `paths.data_dir() -> Path` (рядом с exe при `sys.frozen`, иначе `multiposter/data`; переопределяется env `MPOSTER_DATA`), `paths.web_dir() -> Path`.
- `crypto.protect(text: str) -> str`, `crypto.unprotect(blob: str) -> str` (префикс `dpapi:` или `plain:`).
- `db.Store(path: Path)`; методы: `get_setting(key, default=None)`, `set_setting(key, value)`, `list_accounts() -> list[dict]`, `get_account(id) -> dict|None`, `upsert_account(platform, slot, **fields) -> int`, `find_account_by_external(platform, external_id) -> dict|None`, `update_account(id, **fields)`, `delete_account(id)`, `create_post(**fields) -> int`, `update_post(id, **fields)`, `get_post(id)`, `list_posts(limit=200)`, `next_queued_post(platform) -> dict|None`, `mark_interrupted() -> int`, `save_snapshot(account_id, day: str, **metrics)`, `snapshots(account_id, since_day: str) -> list[dict]`, `replace_videos(account_id, videos: list[dict])`, `top_videos(account_id, n=10)`. Токены в аккаунте хранятся зашифрованными: `upsert_account`/`update_account` принимают `access_token`/`refresh_token` открытым текстом и шифруют; `get_account` расшифровывает.
- Статусы поста: `queued, uploading, processing, published, inbox, failed`.

- [ ] Тесты: `test_account_tokens_encrypted_at_rest` (сырое значение в sqlite начинается с `plain:`/`dpapi:`, `get_account` отдаёт исходное), `test_mark_interrupted_fails_active_posts` (uploading→failed с текстом «Прервано: программа была закрыта»), `test_snapshot_upsert_same_day`, `test_crypto_roundtrip_unicode`.
- [ ] Запустить — FAIL; реализовать; запустить — PASS; коммит.

### Task 2: OAuth (PKCE, ожидающие входы) и клиенты входа

**Files:**
- Create: `multiposter/mposter/oauth.py`, `errors.py`, `tiktok.py` (часть: auth), `youtube.py` (часть: auth)
- Test: `multiposter/tests/test_oauth.py`

**Interfaces:**
- `oauth.make_pkce(kind: str) -> tuple[str, str]` (`kind` = `"hex"` | `"b64"`; verifier 64 символа из `A-Za-z0-9-._~`).
- `oauth.Pending` — потокобезопасный реестр: `start(provider: str, slot: int) -> tuple[str, str]` (state, verifier), `pop(state) -> dict|None` (TTL 15 мин).
- `errors.ApiError(Exception)`: поля `code: str`, `message: str`, `friendly: str`, `reconnect: bool`.
- `TokenSet` = dict `{access_token, refresh_token, expires_at: float, refresh_expires_at: float|None, scope, open_id?}`.
- `tiktok.TikTokClient(client_key, client_secret, session=None)`: `auth_url(redirect_uri, state, challenge) -> str` (`https://www.tiktok.com/v2/auth/authorize/`), `exchange_code(code, redirect_uri, verifier) -> TokenSet`, `refresh(refresh_token) -> TokenSet` (POST form `https://open.tiktokapis.com/v2/oauth/token/`).
- `youtube.YouTubeClient(client_id, client_secret, session=None)`: `auth_url(...)` (`https://accounts.google.com/o/oauth2/v2/auth`, `access_type=offline`, `prompt=consent select_account`), `exchange_code(...)`, `refresh(...)` (`https://oauth2.googleapis.com/token`).

- [ ] Тесты: `test_tiktok_challenge_is_hex_sha256`, `test_google_challenge_is_b64url_nopad`, `test_pending_state_single_use`, `test_tiktok_exchange_parses_tokens` (responses-мок), `test_tiktok_error_body_raises_apierror`, `test_google_refresh_invalid_grant_sets_reconnect`.
- [ ] FAIL → реализация → PASS → коммит.

### Task 3: TikTok: публикация и статистика

**Files:**
- Modify: `multiposter/mposter/tiktok.py`
- Test: `multiposter/tests/test_tiktok.py`

**Interfaces:**
- `tiktok.chunk_plan(size: int) -> tuple[int, int]`: `size < 5 MiB` → `(size, 1)`; иначе `chunk = 10 MiB`, `count = size // chunk`, последняя часть забирает остаток; `count ≤ 1000`.
- `TikTokClient.creator_info(token) -> dict`, `user_info(token) -> dict` (поля `open_id,union_id,avatar_url,display_name,username,follower_count,following_count,likes_count,video_count,profile_deep_link`), `list_videos(token, max_pages=50) -> list[dict]` (POST `/v2/video/list/`, `max_count=20`, по `cursor/has_more`), `init_upload(token, mode: "direct"|"inbox", post_info: dict|None, video_size: int) -> tuple[str, str]`, `upload_file(upload_url, path, size, progress_cb) -> None` (PUT с `Content-Range: bytes a-b/total`, `Content-Type: video/mp4`; ожидать 206/201), `fetch_status(token, publish_id) -> dict` (принимать и `publicly_`, и `publicaly_available_post_id`).
- `tiktok.friendly_error(code: str) -> str`: `unaudited_client_can_only_post_to_private_accounts`, `spam_risk_too_many_posts`, `spam_risk_user_banned_from_posting`, `reached_active_user_cap`, `privacy_level_option_mismatch`, `access_token_invalid`/`scope_not_authorized` (reconnect), `rate_limit_exceeded`, иначе общий текст с кодом.
- `tiktok.caption_length(text) -> int` — длина в UTF-16 единицах.

- [ ] Тесты: `test_chunk_plan_small/exact/large_3gb`, `test_upload_sends_ranges_in_order` (читает файл по частям, проверка заголовков), `test_init_direct_body`, `test_init_inbox_uses_inbox_endpoint`, `test_status_accepts_both_spellings`, `test_list_videos_paginates`, `test_unaudited_error_friendly_text`.
- [ ] FAIL → реализация → PASS → коммит.

### Task 4: YouTube: загрузка и статистика

**Files:**
- Modify: `multiposter/mposter/youtube.py`
- Test: `multiposter/tests/test_youtube.py`

**Interfaces:**
- `YouTubeClient.channel(token) -> dict` (`channels?part=snippet,statistics,contentDetails&mine=true`; ошибка «нет канала» если `items` пусто).
- `upload(token, path, size, metadata: dict, progress_cb, chunk=8 MiB) -> str` (resumable: POST `upload/youtube/v3/videos?uploadType=resumable&part=snippet,status` → `Location`; PUT частями; 308 + `Range` → следующее смещение; сбой сети/5xx → запрос `bytes */size`, до 5 попыток с паузой 2,4,8… с; возвращает id).
- `daily_report(token, start: str, end: str) -> list[dict]` (`youtubeanalytics.googleapis.com/v2/reports`, metrics `views,estimatedMinutesWatched,subscribersGained,subscribersLost,likes`, dimensions `day`).
- `recent_videos(token, uploads_playlist: str, limit=50) -> list[dict]` (playlistItems → videos.list statistics).
- `youtube.validate_title(title) -> str|None` (текст ошибки или None).
- `youtube.friendly_error(reason: str) -> str`: `quotaExceeded`, `uploadLimitExceeded`, `youtubeSignupRequired`, `invalid_grant`/`authError` (reconnect), `forbidden`.

- [ ] Тесты: `test_upload_resumes_after_308`, `test_upload_retries_after_connection_error`, `test_upload_metadata_body`, `test_quota_exceeded_friendly`, `test_validate_title_limits`, `test_channel_without_items_errors`.
- [ ] FAIL → реализация → PASS → коммит.

### Task 5: Сервис аккаунтов, очередь публикаций, аналитика

**Files:**
- Create: `multiposter/mposter/accounts.py`, `publisher.py`, `analytics.py`
- Test: `multiposter/tests/test_accounts.py`, `test_publisher.py`, `test_analytics.py`

**Interfaces:**
- `accounts.Clients` — объект с `.tiktok() -> TikTokClient`, `.youtube() -> YouTubeClient` (из настроек store; `ApiError("no_keys")` если ключей нет).
- `accounts.AccountService(store, clients)`: `valid_token(account_id) -> str` (обновить, если до истечения < 5 мин; при `reconnect` → `status='needs_reconnect'`), `complete_connect(provider, slot, tokens) -> int` (тянет профиль/канал; если этот аккаунт уже в другом слоте → `ApiError("duplicate")` с текстом), `disconnect(account_id)`.
- `publisher.validate(form: dict, accounts: list[dict]) -> list[str]` — ошибки формы (нет файла, нет аккаунтов, TikTok без приватности, YouTube без названия/«для детей», длины).
- `publisher.Publisher(store, accounts, clients, media_dir)`: `enqueue(form) -> list[int]` (один пост на аккаунт), `retry(post_id)`, `start()`, `stop()`; два потока (`tiktok`, `youtube`). TikTok: `creator_info` → проверка длительности и приватности → `init_upload` → `upload_file` → опрос `fetch_status` каждые 5 с до 10 мин (`PUBLISH_COMPLETE`→published + ссылка `https://www.tiktok.com/@{username}/video/{id}`; `SEND_TO_USER_INBOX`→inbox; `FAILED`→failed). YouTube: `upload` → published + `https://youtu.be/{id}`. `progress` 0–100 пишется в пост.
- `analytics.Analytics(store, accounts, clients)`: `refresh_all() -> dict` (по аккаунтам, ошибки собираются, не прерывают остальных), `refresh_if_stale(hours=3)`, `overview() -> dict` (`totals{followers,views,likes,videos,followers_delta7}`, `accounts[...]`, `updated_at`), `detail(account_id) -> dict` (`series` подписчиков по снимкам, `daily` для YouTube, `top` видео).

- [ ] Тесты: `test_valid_token_refreshes_when_expiring`, `test_refresh_failure_marks_needs_reconnect`, `test_duplicate_account_rejected`, `test_validate_tiktok_requires_privacy_choice`, `test_validate_caption_utf16_limit`, `test_publisher_tiktok_happy_path` (фейковый клиент → published, ссылка), `test_publisher_failure_sets_friendly_error`, `test_retry_requeues`, `test_refresh_all_continues_after_one_error`, `test_overview_delta7`.
- [ ] FAIL → реализация → PASS → коммит.

### Task 6: HTTP-сервер, API, запуск окна

**Files:**
- Create: `multiposter/mposter/server.py`, `launcher.py`, `app.py`
- Test: `multiposter/tests/test_server.py`

**Interfaces:**
- `app.AppContext(data_dir: Path)` — собирает store, clients, accounts, publisher, analytics, pending; `heartbeat()`, `idle_seconds() -> float`.
- `server.make_server(ctx, host="127.0.0.1", port=47321) -> ThreadingHTTPServer`. Маршруты: `GET /` и статика из `web_dir()`; `GET /api/ping` (`{"app":"multiposter"}`); `POST /api/heartbeat`; `GET /api/state` (аккаунты по слотам без токенов, настройки без секретов — только флаги `has_*`); `POST /api/settings`; `POST /api/connect` (`{platform, slot}` → `{auth_url}` и открывает InPrivate); `GET /callback/` (state→provider; страница «Готово, окно можно закрыть» или ошибка); `POST /api/accounts/{id}/disconnect`; `PUT /api/media` (сырое тело, заголовок `X-Filename` urlencoded, пишет поток частями по 1 МБ в `data/media/<uuid>.<ext>`, ответ `{media_id, size}`); `GET /api/creator_info/{account_id}`; `POST /api/publish` (форма → `validate` → `enqueue`; 400 со списком ошибок); `GET /api/posts`; `POST /api/posts/{id}/retry`; `GET /api/analytics`; `POST /api/analytics/refresh`; `GET /api/analytics/{account_id}`.
- `launcher.find_edge() -> str|None`, `open_app_window(url)`, `open_private(url)` (Edge `--inprivate --new-window`, иначе `webbrowser.open`), `already_running(port) -> bool`.
- Автовыход: если `idle_seconds() > 60` и нет постов `uploading/processing/queued` → `server.shutdown()`.

- [ ] Тесты (сервер на случайном порту, фейковые клиенты): `test_ping`, `test_state_hides_tokens_and_secrets`, `test_media_upload_streams_to_file`, `test_publish_validation_400`, `test_callback_unknown_state_shows_error`, `test_callback_completes_connect`.
- [ ] FAIL → реализация → PASS → коммит.

### Task 7: Интерфейс

**Files:**
- Create: `multiposter/mposter/web/index.html`, `app.js`, `style.css`
- Create: `multiposter/tools/seed_demo.py` (заполняет data-папку тестовыми аккаунтами/снимками для скриншотов)

Вкладки «Публикация», «Аналитика», «История», «Настройки». Публикация: 10 слотов с галочками; зона видео (drag&drop + кнопка), предпросмотр `<video>`, длительность/размеры через `loadedmetadata`; подпись (счётчик UTF-16 для TikTok), название YouTube (счётчик 100), хэштеги; блок TikTok (ник(и) аккаунтов, приватность из `creator_info` без значения по умолчанию, галочки комментарии/дуэт/стежок выключены и блокируются по `*_disabled`, раскрытие коммерческого контента «Ваш бренд»/«Брендированный контент» c запретом SELF_ONLY для брендированного, режим «Опубликовать сразу»/«В черновики TikTok», текст согласия с Music Usage Confirmation и, при брендированном, Branded Content Policy); блок YouTube (доступ public/unlisted/private, «Для детей» да/нет без умолчания, категория). Загрузка файла с прогрессом, затем `/api/publish`. История: опрос `/api/posts` каждые 2 с, пока есть активные. Аналитика: карточки итогов, таблица, по клику — SVG-график и топ-10. Настройки: 4 поля ключей, redirect для копирования, пошаговая инструкция.

- [ ] Посеять демо-данные, открыть в Playwright (1366×860), снять скриншоты всех вкладок, проверить отсутствие ошибок в консоли; поправить вёрстку; коммит.

### Task 8: Сборка exe и инструкция

**Files:**
- Create: `multiposter/run.py` (`main(argv)`: `selftest` → проверки импорта, web-файлов, БД во временной папке, crypto; пишет `selftest.txt`, код возврата 0/1; иначе — если уже запущено, открыть окно и выйти; запустить сервер, publisher, окно)
- Create: `multiposter/MultiPoster.spec` или команды PyInstaller в workflow (`--onefile --noconsole --name MultiPoster --add-data mposter/web;mposter/web`)
- Create: `.github/workflows/multiposter-exe.yml` (push в ветки `claude/**` по путям `multiposter/**`; windows-latest; Python 3.12; pytest; PyInstaller; `MultiPoster.exe selftest`; артефакт; черновой релиз `multiposter-build-${{ github.run_number }}`, удаляет только старые черновики с префиксом `multiposter-build-`)
- Create: `multiposter/README.md` (по-русски: запуск, регистрация приложений TikTok и Google, подача на аудит, ограничения)

- [ ] `python run.py selftest` локально → `selftest.txt` с OK; push; дождаться зелёного запуска workflow; коммит.
