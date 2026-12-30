"""FastAPI application for PDF translation."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import Settings, get_settings
from backend.db.models import Document, User
from backend.db.session import get_session, init_db
from backend.deps import current_user
from backend.schemas import (
    DocumentOut,
    EditorBlockIn,
    ErrorOut,
    PageMetricOut,
    PreviewOut,
    PaymentCreateIn,
    PaymentCreateOut,
    PaymentSyncOut,
    PublicConfigOut,
    RebuildIn,
    RebuildOut,
    UploadOut,
    UserMeOut,
)
from backend.services.documents import (
    DocumentError,
    ensure_layout_preview,
    ensure_original_preview,
    get_owned_document,
    load_blocks,
    page_metrics,
    preview_paths,
    continue_document,
    rebuild_document,
    resume_unfinished_translations,
    schedule_finish_translation,
    pages_due,
    translate_for_user,
)
from backend.services.telegram import bot_username
from backend.services.pdf_engine import PdfEngineError, looks_like_pdf
from backend.services.payments import PaymentError, create_checkout, handle_notification, sync_user_payments
from backend.services.users import BalanceError

@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    settings.resolved_data_dir.mkdir(parents=True, exist_ok=True)
    await init_db(settings)
    await resume_unfinished_translations(settings)
    yield


app = FastAPI(title="PDF Translator", version="0.2.0", lifespan=lifespan)
_startup_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_startup_settings.cors_origin_list or ["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _set_session_cookie(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 180,
    )


def _http_error(exc: Exception, status: int = 400) -> HTTPException:
    return HTTPException(status_code=status, detail=str(exc))


def _preview_items(
    document: Document,
    request: Request,
    token: str,
    *,
    paths: list[Path] | None = None,
    route_name: str = "document_preview",
) -> list[PreviewOut]:
    items: list[PreviewOut] = []
    for path in paths if paths is not None else preview_paths(document):
        stem = path.stem
        try:
            page = int(stem.rsplit("-", 1)[-1]) if "-" in stem else 0
        except ValueError:
            page = 0
        url = str(request.url_for(route_name, doc_id=document.id, page=page))
        if token:
            url = f"{url}?token={token}"
        items.append(PreviewOut(page=page, url=url))
    items.sort(key=lambda item: item.page)
    return items


def _block_models(document: Document) -> list[EditorBlockIn]:
    return [EditorBlockIn.model_validate(item) for item in load_blocks(document)]


def _layout_items(document: Document, request: Request, token: str) -> list[PreviewOut]:
    items: list[PreviewOut] = []
    for preview in _preview_items(document, request, ""):
        url = str(request.url_for("layout_preview", doc_id=document.id, page=preview.page))
        if token:
            url = f"{url}?token={token}"
        items.append(PreviewOut(page=preview.page, url=url))
    return items


def _original_items(document: Document, request: Request, token: str) -> list[PreviewOut]:
    items: list[PreviewOut] = []
    for preview in _preview_items(document, request, ""):
        url = str(request.url_for("original_preview", doc_id=document.id, page=preview.page))
        if token:
            url = f"{url}?token={token}"
        items.append(PreviewOut(page=preview.page, url=url))
    return items


def _pages_balance_for_client(user: User, settings: Settings) -> int:
    """Show a high balance while page limits are off, so the UI does not look empty."""

    if not settings.page_limits_enabled:
        return max(user.pages_balance, 9999)
    return user.pages_balance


async def _document_out(
    document: Document,
    request: Request,
    token: str,
    user: User,
) -> DocumentOut:
    settings = get_settings()
    metrics = await asyncio.to_thread(page_metrics, document)
    return DocumentOut(
        document_id=document.id,
        filename=document.filename,
        total_pages=document.total_pages,
        translated_pages=document.translated_pages,
        pages_balance=_pages_balance_for_client(user, settings),
        status=document.status or "ready",
        charged_pages=document.charged_pages or document.translated_pages,
        pages_due=await asyncio.to_thread(pages_due, document),
        error_message=document.error_message or "",
        blocks=_block_models(document),
        previews=_preview_items(document, request, token),
        original_previews=_original_items(document, request, token),
        layout_previews=_layout_items(document, request, token),
        pages=[PageMetricOut.model_validate(item) for item in metrics],
        download_url=str(request.url_for("download_pdf", doc_id=document.id)),
    )


@app.exception_handler(PdfEngineError)
async def pdf_engine_handler(_request: Request, exc: PdfEngineError) -> Response:
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=400, content=ErrorOut(detail=str(exc)).model_dump())


@app.exception_handler(DocumentError)
async def document_error_handler(_request: Request, exc: DocumentError) -> Response:
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=400, content=ErrorOut(detail=str(exc)).model_dump())


@app.exception_handler(BalanceError)
async def balance_error_handler(_request: Request, exc: BalanceError) -> Response:
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=402, content=ErrorOut(detail=str(exc)).model_dump())


@app.get("/api/public/config", response_model=PublicConfigOut)
async def public_config(settings: Settings = Depends(get_settings)) -> PublicConfigOut:
    username = await bot_username(settings.telegram_bot_token)
    return PublicConfigOut(
        telegram_bot_username=username,
        telegram_bonus_pages=settings.telegram_bonus_pages,
        guest_free_pages=settings.guest_free_pages,
        payments_enabled=settings.yookassa_enabled,
    )


@app.post("/api/payments/create", response_model=PaymentCreateOut)
async def payment_create(
    body: PaymentCreateIn,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> PaymentCreateOut:
    try:
        url = await create_checkout(
            session,
            settings,
            user,
            body.pack_id.strip(),
            body.pack_count,
            body.return_path,
        )
    except PaymentError as exc:
        raise _http_error(exc) from exc
    return PaymentCreateOut(confirmation_url=url)


@app.post("/api/payments/sync", response_model=PaymentSyncOut)
async def payment_sync(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> PaymentSyncOut:
    try:
        await sync_user_payments(session, settings, user)
    except PaymentError as exc:
        raise _http_error(exc) from exc
    return PaymentSyncOut(pages_balance=_pages_balance_for_client(user, settings))


@app.post("/api/payments/yookassa")
async def payment_webhook(
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    if not settings.yookassa_enabled:
        raise HTTPException(status_code=503, detail="Оплата не настроена.")
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Некорректное уведомление.") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Некорректное уведомление.")
    try:
        await handle_notification(session, settings, body)
    except PaymentError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"status": "ok"}


@app.get("/api/user/me", response_model=UserMeOut)
async def user_me(
    response: Response,
    user: User = Depends(current_user),
    settings: Settings = Depends(get_settings),
) -> UserMeOut:
    token = user.session_token or ""
    _set_session_cookie(response, settings, token)
    return UserMeOut(
        id=user.id,
        pages_balance=_pages_balance_for_client(user, settings),
        telegram_linked=user.telegram_id is not None,
        pro_editor_until=user.pro_editor_until,
        session_token=token,
    )


@app.post("/api/upload", response_model=UploadOut)
async def upload_pdf(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    profile: str = Form("general"),
    source_lang: str | None = Form(None),
    target_lang: str | None = Form(None),
    page_from: int | None = Form(None),
    page_to: int | None = Form(None),
    pages: str | None = Form(None),
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> UploadOut:
    filename = file.filename or "document.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Нужен файл PDF.")
    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=400, detail="Файл пустой.")
    if not looks_like_pdf(payload):
        raise HTTPException(status_code=400, detail="Нужен файл PDF.")
    if len(payload) > 100 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Файл больше 100 МБ. Загрузите PDF до 100 МБ.")
    try:
        document = await translate_for_user(
            session,
            settings,
            user,
            source_bytes=payload,
            filename=filename,
            profile=profile,
            page_from=page_from,
            page_to=page_to,
            pages=pages,
            source_lang=source_lang,
            target_lang=target_lang,
            progressive=True,
        )
    except (PdfEngineError, DocumentError) as exc:
        raise _http_error(exc) from exc
    except BalanceError as exc:
        raise _http_error(exc, status=402) from exc
    await session.refresh(user)
    token = user.session_token or ""
    _set_session_cookie(response, settings, token)
    if (document.status or "ready") == "translating":
        schedule_finish_translation(document.id, user.id, settings)
    charged = document.charged_pages or document.translated_pages
    due = await asyncio.to_thread(pages_due, document)
    return UploadOut(
        document_id=document.id,
        filename=document.filename,
        total_pages=document.total_pages,
        translated_pages=document.translated_pages,
        pages_charged=charged,
        pages_balance=_pages_balance_for_client(user, settings),
        truncated=due > 0,
        profile=profile,
        status=document.status or "ready",
        charged_pages=charged,
        pages_due=due,
        error_message=document.error_message or "",
        blocks=_block_models(document),
        previews=_preview_items(document, request, token),
        original_previews=_original_items(document, request, token),
        layout_previews=_layout_items(document, request, token),
        pages=[PageMetricOut.model_validate(item) for item in await asyncio.to_thread(page_metrics, document)],
    )


@app.post("/api/documents/{doc_id}/continue", response_model=DocumentOut)
async def continue_translation(
    doc_id: int,
    request: Request,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> DocumentOut:
    try:
        document = await continue_document(session, settings, user, doc_id)
    except (PdfEngineError, DocumentError) as exc:
        raise _http_error(exc) from exc
    except BalanceError as exc:
        raise _http_error(exc, status=402) from exc
    await session.refresh(user)
    return await _document_out(document, request, user.session_token or "", user)


@app.post("/api/rebuild/{doc_id}", response_model=RebuildOut)
async def rebuild(
    doc_id: int,
    body: RebuildIn,
    request: Request,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> RebuildOut:
    try:
        document = await rebuild_document(
            session,
            settings,
            user,
            doc_id,
            [item.model_dump() for item in body.blocks],
        )
    except (PdfEngineError, DocumentError) as exc:
        raise _http_error(exc) from exc
    return RebuildOut(
        document_id=document.id,
        translated_pages=document.translated_pages,
        blocks=_block_models(document),
        previews=_preview_items(document, request, user.session_token or ""),
        original_previews=_original_items(document, request, user.session_token or ""),
        layout_previews=_layout_items(document, request, user.session_token or ""),
        pages=[PageMetricOut.model_validate(item) for item in await asyncio.to_thread(page_metrics, document)],
        download_url=str(request.url_for("download_pdf", doc_id=document.id)),
    )


@app.get("/api/documents/{doc_id}", response_model=DocumentOut)
async def read_document(
    doc_id: int,
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> DocumentOut:
    try:
        document = await get_owned_document(session, user, doc_id)
    except DocumentError as exc:
        raise _http_error(exc, status=404) from exc
    token = user.session_token or ""
    _set_session_cookie(response, settings, token)
    if (document.status or "ready") == "translating":
        schedule_finish_translation(document.id, user.id, settings)
    return await _document_out(document, request, token, user)


@app.get("/api/download/{doc_id}", name="download_pdf")
async def download_pdf(
    doc_id: int,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> FileResponse:
    try:
        document = await get_owned_document(session, user, doc_id)
    except DocumentError as exc:
        raise _http_error(exc, status=404) from exc
    due = await asyncio.to_thread(pages_due, document)
    if due > 0 or (document.translated_pages or 0) < (document.total_pages or 0):
        detail = (
            "Файл переведён не полностью. Оплатите оставшиеся страницы, чтобы скачать PDF."
            if due > 0
            else "Файл переведён не полностью. Допереведите оставшиеся страницы, чтобы скачать PDF."
        )
        raise HTTPException(status_code=402, detail=detail)
    path = Path(document.result_pdf_path or "")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Переведённый PDF ещё не готов.")
    download_name = Path(document.filename).stem + ".ru.pdf"
    return FileResponse(path, media_type="application/pdf", filename=download_name)


@app.get("/api/documents/{doc_id}/original/{page}", name="original_preview")
async def original_preview(
    doc_id: int,
    page: int,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> FileResponse:
    try:
        document = await get_owned_document(session, user, doc_id)
        path = await asyncio.to_thread(ensure_original_preview, document, page)
    except DocumentError as exc:
        raise _http_error(exc, status=404) from exc
    except PdfEngineError as exc:
        raise _http_error(exc) from exc
    return FileResponse(path, media_type="image/png")


@app.get("/api/documents/{doc_id}/layout/{page}", name="layout_preview")
async def layout_preview(
    doc_id: int,
    page: int,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> FileResponse:
    try:
        document = await get_owned_document(session, user, doc_id)
        path = await asyncio.to_thread(ensure_layout_preview, document, page)
    except DocumentError as exc:
        raise _http_error(exc, status=404) from exc
    except PdfEngineError as exc:
        raise _http_error(exc) from exc
    return FileResponse(path, media_type="image/png")


@app.get("/api/documents/{doc_id}/preview/{page}", name="document_preview")
async def document_preview(
    doc_id: int,
    page: int,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> FileResponse:
    try:
        document = await get_owned_document(session, user, doc_id)
    except DocumentError as exc:
        raise _http_error(exc, status=404) from exc
    path = Path(document.original_pdf_path).parent / "previews" / f"page-{page}.png"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Превью страницы не найдено.")
    return FileResponse(path, media_type="image/png")


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
