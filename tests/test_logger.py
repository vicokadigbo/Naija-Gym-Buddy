from src.core.logger import APP_LOGGER_NAME, configure_logging, get_logger, preview


def test_configure_logging_is_idempotent() -> None:
    configure_logging()
    logger = get_logger("tests")
    root_logger = get_logger()

    handler_count = len(root_logger.handlers)
    configure_logging()

    assert logger.name == f"{APP_LOGGER_NAME}.tests"
    assert len(root_logger.handlers) == handler_count


def test_preview_compacts_and_truncates_text() -> None:
    text = "hello\n\n   this is a long message"

    assert preview(text, limit=14) == "hello this ..."
