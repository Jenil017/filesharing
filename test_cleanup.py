"""
Test script to manually trigger the cleanup function.
This allows testing the cleanup logic without waiting for the scheduled time.
"""

from tasks.cleanup import cleanup_expired_files
from loguru import logger

if __name__ == "__main__":
    logger.info("=== Manual cleanup test ===")
    cleanup_expired_files()
    logger.info("=== Cleanup test completed ===")
