from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime
from sqlmodel import select
from loguru import logger
from database import get_session
from models import File, UploadBatch, ExpiredFileLog
from config import UPLOAD_DIR


def cleanup_expired_files():
    """
    Run daily to:
    1. Find expired batches (expires_at < now)
    2. Move file metadata to ExpiredFileLog
    3. Delete physical files
    4. Mark batch as expired
    """
    logger.info("Starting cleanup task for expired files...")

    try:
        with get_session() as session:
            # Find all expired batches that haven't been processed yet
            expired_batches = session.exec(
                select(UploadBatch).where(
                    (UploadBatch.expires_at < datetime.utcnow())
                    & (UploadBatch.is_expired == False)
                )
            ).all()

            if not expired_batches:
                logger.info("No expired batches found")
                return

            total_batches = len(expired_batches)
            total_files_deleted = 0

            for batch in expired_batches:
                files_in_batch = len(batch.files)
                logger.info(
                    f"Processing expired batch {batch.batch_token} with {files_in_batch} files"
                )

                for file in batch.files:
                    # Archive metadata to ExpiredFileLog
                    log = ExpiredFileLog(
                        original_file_id=file.id,
                        original_name=file.original_name,
                        stored_name=file.stored_name,
                        file_type=file.file_type,
                        file_size=file.file_size,
                        uploaded_at=file.uploaded_at,
                        expiry_reason="auto_expired",
                        user_id=file.user_id,
                        batch_token=batch.batch_token,
                    )
                    session.add(log)

                    # Delete physical file from disk
                    file_path = UPLOAD_DIR / file.stored_name
                    try:
                        if file_path.exists():
                            file_path.unlink()
                            logger.debug(f"Deleted file: {file.stored_name}")
                        else:
                            logger.warning(
                                f"File not found on disk: {file.stored_name}"
                            )
                    except OSError as e:
                        logger.error(f"Failed to delete file {file.stored_name}: {e}")

                    # Delete file record from database
                    session.delete(file)
                    total_files_deleted += 1

                # Mark batch as expired
                batch.is_expired = True

            # Commit all changes
            session.commit()

            logger.info(
                f"Cleanup completed: {total_batches} batches processed, {total_files_deleted} files deleted"
            )

    except Exception as e:
        logger.error(f"Cleanup task failed: {e}")
        raise


# Create and configure scheduler
scheduler = BackgroundScheduler()

# Schedule cleanup to run daily at 2 AM
scheduler.add_job(
    cleanup_expired_files,
    trigger="cron",
    hour=2,
    minute=0,
    id="cleanup_expired_files",
    name="Daily file cleanup",
    replace_existing=True,
)

logger.info("Cleanup scheduler configured (will run daily at 2 AM)")
