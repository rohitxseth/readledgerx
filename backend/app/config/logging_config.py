"""Logging configuration module.

Provides colorful logging setup with distinct colors for timestamp, module, level, and message.
"""
import logging
import colorlog


class MultiColorFormatter(colorlog.ColoredFormatter):
    """Custom formatter with distinct colors for timestamp, module, level, and message."""
    
    def format(self, record):
        # Color codes for different components (using ANSI escape codes)
        timestamp_color = '\033[36m'  # Cyan for timestamp
        module_color = '\033[35m'     # Magenta for module name
        message_color = '\033[97m'     # Bright white for message
        reset = '\033[0m'
        
        # Get level color codes from colorlog
        level_colors = {
            'DEBUG': '\033[36m',      # Cyan
            'INFO': '\033[32m',        # Green
            'WARNING': '\033[33m',     # Yellow
            'ERROR': '\033[31m',       # Red
            'CRITICAL': '\033[91m',    # Bright red
        }
        level_color = level_colors.get(record.levelname, '\033[37m')
        
        # Format each component with its color
        timestamp = f"{timestamp_color}{self.formatTime(record, self.datefmt)}{reset}"
        module = f"{module_color}{record.name}{reset}"
        level = f"{level_color}{record.levelname}{reset}"
        message = f"{message_color}{record.getMessage()}{reset}"
        
        return f"{timestamp} - {module} - {level} - {message}"


def setup_logging(level: int = logging.INFO):
    """Configure colorful logging with distinct colors for each component.
    
    Args:
        level: Logging level (default: logging.INFO)
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Remove existing handlers to avoid duplicates
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    # Add colorful handler with custom formatter
    handler = colorlog.StreamHandler()
    handler.setFormatter(MultiColorFormatter(
        datefmt='%Y-%m-%d %H:%M:%S',
        log_colors={
            'DEBUG': 'cyan',
            'INFO': 'green',
            'WARNING': 'yellow',
            'ERROR': 'red',
            'CRITICAL': 'red,bg_white',
        }
    ))
    root_logger.addHandler(handler)
