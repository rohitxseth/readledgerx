import logging
import colorlog


class MultiColorFormatter(colorlog.ColoredFormatter):
    def format(self, record):
        timestamp_color = "\033[36m"
        module_color = "\033[35m"
        message_color = "\033[97m"
        reset = "\033[0m"

        level_colors = {
            "DEBUG": "\033[36m",
            "INFO": "\033[32m",
            "WARNING": "\033[33m",
            "ERROR": "\033[31m",
            "CRITICAL": "\033[91m",
        }
        level_color = level_colors.get(record.levelname, "\033[37m")

        timestamp = f"{timestamp_color}{self.formatTime(record, self.datefmt)}{reset}"
        module = f"{module_color}{record.name}{reset}"
        level = f"{level_color}{record.levelname}{reset}"
        message = f"{message_color}{record.getMessage()}{reset}"

        return f"{timestamp} - {module} - {level} - {message}"


def setup_logging(level: int = logging.INFO):
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    handler = colorlog.StreamHandler()
    handler.setFormatter(
        MultiColorFormatter(
            datefmt="%Y-%m-%d %H:%M:%S",
            log_colors={
                "DEBUG": "cyan",
                "INFO": "green",
                "WARNING": "yellow",
                "ERROR": "red",
                "CRITICAL": "red,bg_white",
            },
        )
    )
    handler.setLevel(level)
    root_logger.addHandler(handler)
