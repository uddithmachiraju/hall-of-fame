import logging
import logging.handlers
import os
import sys

import structlog
from opentelemetry import trace

from src.config.settings import settings


def _add_trace_context(logger, method, event_dict):
    """Add OpenTelemetry trace context and request ID."""

    span = trace.get_current_span()
    span_context = span.get_span_context()

    if span_context.is_valid:
        event_dict["trace_id"] = format(
            span_context.trace_id,
            "032x",
        )
        event_dict["span_id"] = format(
            span_context.span_id,
            "016x",
        )
    else:
        event_dict["trace_id"] = None
        event_dict["span_id"] = None

    return event_dict


def setup_logging():
    """Configure structured logging for the application."""

    log_level = getattr(
        logging,
        settings.LOG_LEVEL.upper(),
        logging.INFO,
    )

    os.makedirs("logs", exist_ok=True)

    json_renderer = structlog.processors.JSONRenderer()
    console_renderer = structlog.dev.ConsoleRenderer()

    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.CallsiteParameterAdder(
            parameters=[
                structlog.processors.CallsiteParameter.FILENAME,
                structlog.processors.CallsiteParameter.LINENO,
                structlog.processors.CallsiteParameter.FUNC_NAME,
                structlog.processors.CallsiteParameter.MODULE,
            ]
        ),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        # OpenTelemetry trace context
        _add_trace_context,
    ]

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(log_level)

    # Application log file
    file_handler = logging.handlers.TimedRotatingFileHandler(
        filename=os.path.join(
            "logs",
            f"{settings.APP_NAME}.log",
        ),
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8",
    )

    file_handler.setLevel(log_level)
    file_handler.suffix = "%Y-%m-%d"

    # Error log file
    error_file_handler = logging.handlers.TimedRotatingFileHandler(
        filename=os.path.join("logs", "errors.log"),
        when="midnight",
        interval=1,
        backupCount=30,
        encoding="utf-8",
    )

    error_file_handler.setLevel(logging.ERROR)
    error_file_handler.suffix = "%Y-%m-%d"

    # Root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    root_logger.handlers = [
        console_handler,
        file_handler,
        error_file_handler,
    ]

    # Structlog configuration
    structlog.configure(
        processors=shared_processors
        + [
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    # Console formatter
    console_formatter = structlog.stdlib.ProcessorFormatter(
        processor=(console_renderer if settings.ENV == "local" else json_renderer),
        foreign_pre_chain=shared_processors,
    )

    console_handler.setFormatter(console_formatter)

    # Application file formatter
    file_handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            processor=json_renderer,
            foreign_pre_chain=shared_processors,
        )
    )

    # Error file formatter
    error_file_handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            processor=json_renderer,
            foreign_pre_chain=shared_processors,
        )
    )


def get_logger(name: str = __name__):
    """Return a structured logger."""

    return structlog.get_logger(name)
