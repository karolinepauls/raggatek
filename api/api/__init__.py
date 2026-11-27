from __future__ import annotations

import logging
from logging.config import dictConfig

from logstruct import StructuredFormatter, StructuredFormatterConfig, make_friendly_dump_fn

from api import config

LOGGING_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "stream": {
            "class": "logging.StreamHandler",
            "formatter": "structured",
            "level": "INFO",
            "stream": "ext://sys.stderr",
        },
    },
    "formatters": {
        "structured": {
            "class": "logstruct.StructuredFormatter",
        },
    },
    "root": {
        "level": "INFO",
        "handlers": ["stream"],
    },
}

dictConfig(LOGGING_CONFIG)

# The need to reconfigure handlers for dev mode will disappear in logstruct v1.0.
root_logger = logging.getLogger()
for handler in root_logger.handlers:
    if config.ENVIRONMENT in (config.Environment.dev, config.Environment.test):
        if isinstance(handler, logging.StreamHandler):
            stream_isatty = getattr(handler.stream, "isatty", lambda: False)()
            handler.formatter = StructuredFormatter(
                structured_formatter_config=StructuredFormatterConfig(
                    dumps_fn=make_friendly_dump_fn(colours=bool(stream_isatty)),
                ),
            )
        else:
            handler.formatter = StructuredFormatter()
    else:
        handler.formatter = StructuredFormatter()
