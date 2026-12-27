"""Build the API. Run it with: uvicorn twiggy.main:create_app --factory"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import timedelta
from typing import Protocol

from fastapi import APIRouter, Depends, FastAPI
from opentelemetry import trace

from twiggy.config import Settings
from twiggy.db.redis import create_redis
from twiggy.db.session import create_engine, create_session_factory
from twiggy.repositories.cart_repo import CartRepo
from twiggy.repositories.checkout_repo import CheckoutRepo
from twiggy.repositories.confirmation_ticket_repo import ConfirmationTicketRepo
from twiggy.repositories.dish_repo import DishRepo
from twiggy.repositories.group_channel_repo import GroupChannelRepo
from twiggy.repositories.group_repo import GroupRepo
from twiggy.repositories.guardrail_log_repo import GuardrailLogRepo
from twiggy.repositories.health_repo import HealthRepo
from twiggy.repositories.idempotency_repo import IdempotencyRepo
from twiggy.repositories.llm_usage_repo import LlmUsageRepo
from twiggy.repositories.memory_repo import MemoryRepo
from twiggy.repositories.menu_cache_repo import MenuCacheRepo
from twiggy.repositories.order_channel_repo import OrderChannelRepo
from twiggy.repositories.order_repo import OrderRepo
from twiggy.repositories.order_schedule_repo import OrderScheduleRepo
from twiggy.repositories.profile_repo import ProfileRepo
from twiggy.repositories.rate_limit_repo import RateLimitRepo
from twiggy.repositories.restaurant_repo import RestaurantRepo
from twiggy.repositories.session_repo import SessionRepo
from twiggy.repositories.token_repo import TokenRepo
from twiggy.repositories.user_repo import UserRepo
from twiggy.repositories.voice_repo import VoiceRepo
from twiggy.services.auth_service import AuthService
from twiggy.services.cart_service import CartService
from twiggy.services.catalog_service import CatalogService
from twiggy.services.confirmation_service import ConfirmationService
from twiggy.services.critic_service import CriticService
from twiggy.services.eval_service import EvalService
from twiggy.services.group_service import GroupService
from twiggy.services.guardrail_service import GuardrailService
from twiggy.services.health_service import HealthService
from twiggy.services.llm.embeddings import GeminiEmbedder
from twiggy.services.llm.gemini import Gemini
from twiggy.services.llm.groq import Groq, GroqWhisper
from twiggy.services.llm.provider import create_http
from twiggy.services.llm_service import Line, LlmService, Models
from twiggy.services.memory_service import MemoryService
from twiggy.services.order_service import OrderService
from twiggy.services.profile_service import ProfileService
from twiggy.services.rate_limit_service import AUTH_PER_IP, RateLimitService
from twiggy.services.token_service import TokenService
from twiggy.services.voice_service import VoiceService
from twiggy.telemetry.logging import configure_logging
from twiggy.telemetry.metrics import flush_metrics, install_metrics, start_from_zero
from twiggy.telemetry.tracing import build_tracer_provider
from twiggy.transport.body_limit import BodyLimitMiddleware
from twiggy.transport.cookies import CookieMiddleware
from twiggy.transport.csrf import CsrfGuard
from twiggy.transport.errors import add_error_handlers
from twiggy.transport.guest import GuestCookies
from twiggy.transport.mcp.router import McpEndpoint, build_server
from twiggy.transport.mcp.tools import Shop
from twiggy.transport.rate_limit import LimitByAddress, RateLimitHeadersMiddleware
from twiggy.transport.request_id import RequestIdMiddleware
from twiggy.transport.rest import (
    agent,
    auth,
    cart,
    dishes,
    groups,
    me,
    orders,
    restaurants,
    system,
    tokens,
    voice,
)
from twiggy.transport.rest import eval as eval_tokens
from twiggy.transport.rest.agent import WebAppOnly
from twiggy.transport.rest.eval import EvalGuard
from twiggy.transport.sse import groups as group_stream
from twiggy.transport.sse import orders as order_stream
from twiggy.transport.sse.open_streams import OpenStreams
from twiggy.workers.group_sweeper import GroupSweeper
from twiggy.workers.memory_writer import MemoryWriter
from twiggy.workers.order_simulator import OrderSimulator

# How long stopping may wait for the collector, for traces and metrics.
FLUSH_MS = 5_000


class Worker(Protocol):
    """Something that runs beside the requests until the server stops."""

    async def run(self) -> None: ...


def create_app() -> RequestIdMiddleware:
    settings = Settings()
    configure_logging(settings.log_level)
    tracing = build_tracer_provider(
        settings.twiggy_env, settings.otel_exporter_otlp_endpoint, settings.otlp_headers()
    )
    trace.set_tracer_provider(tracing)
    metrics = install_metrics(
        settings.twiggy_env, settings.otel_exporter_otlp_endpoint, settings.otlp_headers()
    )
    start_from_zero(settings.llm_primary, settings.llm_fallback)
    # None of them connects until it is first used.
    engine = create_engine()
    redis = create_redis(settings.redis_url.get_secret_value())
    http = create_http()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        workers = [asyncio.create_task(one.run()) for one in background]
        # Nobody waits for it. The zeros have to arrive before the first real numbers.
        zeros = asyncio.create_task(asyncio.to_thread(flush_metrics, FLUSH_MS))
        async with mcp.sessions.run():
            yield
        for worker in workers:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
        await zeros
        await http.aclose()
        await redis.aclose()
        await engine.dispose()
        # The last spans still wait to be sent, and a host that sleeps when idle stops this often.
        await asyncio.gather(
            asyncio.to_thread(tracing.force_flush, FLUSH_MS),
            asyncio.to_thread(flush_metrics, FLUSH_MS),
        )

    app = FastAPI(
        title="Twiggy",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        # A redirect would name this server's own address, which the browser must not see.
        redirect_slashes=False,
        # The built-in tracing records full URLs, and a group invite URL contains the share token.
        telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
    )
    factory = create_session_factory(engine)
    users = UserRepo(factory)
    limits = RateLimitService(RateLimitRepo(redis))
    app.state.rate_limits = limits
    app.state.auth_service = AuthService(users, SessionRepo(redis))
    profiles = ProfileRepo(factory, settings.twiggy_field_key)
    app.state.profile_service = ProfileService(users, profiles)
    catalog = CatalogService(
        RestaurantRepo(factory), DishRepo(factory), MenuCacheRepo(redis), profiles
    )
    app.state.catalog_service = catalog
    guardrail = GuardrailService(GuardrailLogRepo(factory))
    carts = CartService(CartRepo(factory), guardrail)
    app.state.cart_service = carts
    checkouts = CheckoutRepo(factory, settings.twiggy_field_key)
    confirmations = ConfirmationService(checkouts, ConfirmationTicketRepo(redis), guardrail)
    app.state.confirmation_service = confirmations
    llm = LlmService(
        Line.of(
            Gemini(http, settings.gemini_api_key),
            settings.llm_rate_limit_gemini_rpm,
            settings.llm_daily_cap_gemini,
            settings.llm_daily_warn_ratio,
        ),
        Line.of(
            Groq(http, settings.groq_api_key),
            settings.llm_rate_limit_groq_rpm,
            settings.llm_daily_cap_groq,
            settings.llm_daily_warn_ratio,
        ),
        Models(settings.llm_primary, settings.llm_fallback, settings.llm_eval_pinned),
        LlmUsageRepo(redis),
    )
    app.state.llm_service = llm
    app.state.health_service = HealthService(HealthRepo(factory, redis), llm)
    app.state.metrics = metrics
    memory = MemoryService(
        MemoryRepo(factory),
        GeminiEmbedder(http, settings.gemini_api_key, settings.llm_embedding),
        LlmUsageRepo(redis),
        settings.llm_daily_cap_embedding,
    )
    app.state.memory_service = memory
    writer = MemoryWriter(memory)
    schedule = OrderScheduleRepo(redis)
    step = timedelta(seconds=settings.order_step_seconds)
    orders_service = OrderService(
        checkouts,
        confirmations,
        IdempotencyRepo(redis),
        OrderRepo(factory, settings.twiggy_field_key),
        schedule,
        OrderChannelRepo(redis),
        guardrail,
        CriticService(llm, settings.llm_critic),
        step,
        memory.delivered,
    )
    app.state.order_service = orders_service
    simulator = OrderSimulator(orders_service, schedule, step)
    token_service = TokenService(TokenRepo(factory))
    app.state.token_service = token_service
    app.state.eval_service = EvalService(users, profiles, token_service)
    guard = CsrfGuard(
        settings.session_secret, settings.allowed_origins, settings.preview_origin_suffix
    )
    auth_limit = LimitByAddress(limits, AUTH_PER_IP, settings.proxy_secret)
    api = APIRouter(prefix="/api/v1", dependencies=[Depends(guard)])
    api.include_router(auth.router, dependencies=[Depends(auth_limit)])
    api.include_router(me.router)
    api.include_router(tokens.router)
    api.include_router(restaurants.router)
    api.include_router(dishes.router)
    api.include_router(cart.router)
    api.include_router(orders.router)
    eval_guard = EvalGuard(settings.eval_service_secret)
    api.include_router(eval_tokens.router, dependencies=[Depends(eval_guard)])
    api.include_router(system.status_router)
    app.include_router(api)
    app.include_router(system.router)
    # No visitor's business, and the web app does not forward this address.
    app.include_router(
        system.metrics_router, dependencies=[Depends(WebAppOnly(settings.proxy_secret))]
    )
    app.include_router(order_stream.router)
    app.include_router(agent.router, dependencies=[Depends(WebAppOnly(settings.proxy_secret))])
    # Several origins may be allowed. The first is where the web app lives.
    web_origin = settings.allowed_origins[0]
    background: list[Worker] = [simulator, writer]
    groups_service = None
    if settings.groups_enabled:
        groups_service = GroupService(
            GroupRepo(factory),
            GroupChannelRepo(redis),
            profiles,
            catalog,
            guardrail,
            confirmations,
            orders_service,
            settings.group_max_participants,
            timedelta(minutes=settings.group_share_ttl_minutes),
        )
        app.state.group_service = groups_service
        background.append(GroupSweeper(groups_service))
        app.include_router(groups.router, prefix="/api/v1", dependencies=[Depends(guard)])
        app.include_router(group_stream.router)
    if settings.voice_enabled:
        app.state.voice_service = VoiceService(
            VoiceRepo(factory),
            confirmations,
            GuardrailLogRepo(factory),
            settings.voice_confirm_phrases,
            GroqWhisper(http, settings.groq_api_key, settings.voice_stt_model)
            if settings.voice_stt_fallback
            else None,
            LlmUsageRepo(redis),
            settings.voice_daily_cap_stt,
        )
        app.include_router(voice.router, prefix="/api/v1", dependencies=[Depends(guard)])
        web_app_only = Depends(WebAppOnly(settings.proxy_secret))
        app.include_router(agent.voice_router, dependencies=[web_app_only])
    app.state.web_origin = web_origin
    app.state.open_streams = OpenStreams()
    app.state.proxy_secret = settings.proxy_secret
    secure = settings.twiggy_env != "local"
    app.state.guest_cookies = GuestCookies(settings.session_secret, secure)
    shop = Shop(catalog, carts, confirmations, orders_service, limits, groups_service, web_origin)
    mcp = McpEndpoint(build_server(shop), settings.allowed_origins)
    app.router.routes.append(mcp.route)
    add_error_handlers(app)
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(RateLimitHeadersMiddleware)
    app.add_middleware(
        CookieMiddleware,
        secret=settings.session_secret,
        secure=secure,
    )
    # Wrapped from outside: middleware added to the app does not see its 500 responses.
    return RequestIdMiddleware(app)
