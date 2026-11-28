"""Same-origin browser and versioned CSV API."""

import asyncio
import time
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from importlib.resources import files
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .agent import analyze
from .errors import AppError
from .exports import MEDIA_TYPES, SPREADSHEET_NOTE, export
from .ingestion import MAX_BYTES, Dataset, import_dataset
from .planner import SAMPLE_QUESTIONS
from .provider import Provider, Settings
from .schemas import Analysis, AnalysisRequest, DatasetConfiguration
from .storage import COOKIE, IDLE_SECONDS, Storage
from .web import install_http_guards


def example_data() -> Dataset:
    resource = files("csv_analysis_agent") / "data"
    config = DatasetConfiguration.model_validate_json((resource / "sales.schema.json").read_bytes())
    return import_dataset((resource / "sales.csv").read_bytes(), "sales.csv", config)


def create_app(
    *, clock: Callable[[], float] = time.monotonic, ttl: float = IDLE_SECONDS
) -> FastAPI:
    store = Storage(clock, ttl)
    settings = Settings.from_env()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        async def reaper():
            while True:
                await asyncio.sleep(30)
                store.purge()

        task = asyncio.create_task(reaper())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            store.clear()

    app = FastAPI(
        title="CSV Analysis Agent",
        version="0.1.1",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    install_http_guards(app, max_body_bytes=MAX_BYTES + 65_536)
    static = files("csv_analysis_agent") / "static"
    app.mount("/static", StaticFiles(directory=str(static)), name="static")
    app.state.storage = store

    def session(request: Request, *, mutation: bool = False):
        return store.session(
            request.cookies.get(COOKIE),
            request.headers.get("X-CSRF-Token"),
            mutation=mutation,
        )

    def describe(dataset_id: str, dataset: Dataset) -> dict:
        return {
            "dataset_id": dataset_id,
            "fingerprint": dataset.fingerprint,
            "profile": dataset.profile(),
            "import_decisions": {
                "delimiter": dataset.delimiter,
                "encoding": dataset.encoding,
                "skipped_blank_records": dataset.skipped_blank_records,
            },
        }

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(str(static / "index.html"))

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.post("/api/v1/sessions")
    def new_session(request: Request, response: Response):
        item = store.create(request.cookies.get(COOKIE))
        response.set_cookie(COOKIE, item.id, httponly=True, samesite="strict", path="/")
        return {
            "csrf_token": item.csrf_token,
            "mode": settings.provider,
            "live_available": settings.live_available,
            "sample_questions": SAMPLE_QUESTIONS,
            "spreadsheet_note": SPREADSHEET_NOTE,
        }

    @app.post("/api/v1/datasets", status_code=201)
    def upload(
        request: Request,
        file: Annotated[UploadFile, File()],
        options_json: Annotated[str, Form(max_length=32_768)] = "{}",
    ):
        owner = session(request, mutation=True)
        try:
            configuration = DatasetConfiguration.model_validate_json(options_json)
        except ValidationError as exc:
            raise AppError(
                "invalid_options",
                "Supply valid delimiter, locale and schema import options.",
                status_code=422,
            ) from exc
        raw = file.file.read(MAX_BYTES + 1)
        dataset = import_dataset(raw, file.filename or "dataset.csv", configuration)
        return describe(store.add(owner, dataset), dataset)

    @app.post("/api/v1/examples/sales", status_code=201)
    def example(request: Request):
        owner = session(request, mutation=True)
        dataset = example_data()
        return describe(store.add(owner, dataset), dataset)

    @app.get("/api/v1/datasets/{dataset_id}")
    def get_dataset(dataset_id: str, request: Request):
        return describe(dataset_id, store.dataset(session(request), dataset_id))

    @app.put("/api/v1/datasets/{dataset_id}/schema")
    def revise(dataset_id: str, payload: DatasetConfiguration, request: Request):
        owner = session(request, mutation=True)
        previous = store.dataset(owner, dataset_id)
        revision = previous.reconfigure(payload)
        store.replace(owner, dataset_id, previous, revision)
        return describe(dataset_id, revision)

    @app.post("/api/v1/analyses", response_model=Analysis)
    def ask(payload: AnalysisRequest, request: Request):
        owner = session(request, mutation=True)
        mode = payload.mode or settings.provider
        provider = None
        if mode == "openai_compatible":
            if settings.provider != mode or not settings.live_available:
                raise AppError(
                    "provider_unavailable",
                    "Live AI is unavailable. Configure the server or select Offline rules.",
                    status_code=422,
                )
            provider = Provider(settings, max_calls=4, timeout_seconds=20, deadline_seconds=60)
        with store.analyze(owner, payload.dataset_id) as dataset:
            answer = analyze(dataset, payload.question, mode, provider)
            store.save_analysis(owner, payload.dataset_id, dataset, answer)
        return answer

    @app.get("/api/v1/analyses/{analysis_id}", response_model=Analysis)
    def get_answer(analysis_id: str, request: Request):
        return store.answer(session(request), analysis_id)

    @app.get("/api/v1/analyses/{analysis_id}/export")
    def download(
        analysis_id: str,
        request: Request,
        format: Literal["json", "csv", "md", "png"],
        item_id: str | None = None,
        inline: bool = False,
    ):
        answer = store.answer(session(request), analysis_id)
        data = export(answer, format, item_id)
        disposition = "inline" if inline and format == "png" else "attachment"
        return Response(
            content=data,
            media_type=MEDIA_TYPES[format],
            headers={
                "Content-Disposition": f'{disposition}; filename="csv-analysis-{analysis_id}.{format}"'
            },
        )

    @app.delete("/api/v1/datasets/{dataset_id}", status_code=204)
    def delete(dataset_id: str, request: Request):
        store.delete(session(request, mutation=True), dataset_id)
        return Response(status_code=204)

    return app
