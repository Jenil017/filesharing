from typing import Annotated, List, cast
from fastapi import (
    APIRouter,
    File as FileParam,
    UploadFile,
    HTTPException,
    Depends,
    Request,
)
from fastapi.responses import FileResponse, StreamingResponse
from datetime import datetime
import uuid
from config import UPLOAD_DIR
from loguru import logger
from sqlalchemy import func, cast as sql_cast
from sqlmodel import Session, select
from helper import (
    validate_file,
    generate_batch_token,
    calculate_expiry_date,
    is_expired,
)
from database import get_session
from models import (
    File as FileModel,
    User,
    RoleEnum,
    UploadBatch,
    DownloadLog,
    ExpiredFileLog,
)
from routers.auth import get_current_user, get_admin_user
from zipfile import ZipFile
from io import BytesIO
from pathlib import Path

files_router = APIRouter(prefix="/files", tags=["files"])


@files_router.post("/upload/")
async def upload_file(
    file: Annotated[UploadFile, FileParam()],
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Upload single file - authenticated users only. Creates a batch token for sharing."""
    content = await file.read()
    await validate_file(file, content)

    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename missing")

    stored_name = f"{uuid.uuid4()}_{file.filename}"
    file_path = UPLOAD_DIR / stored_name

    try:
        # 1. Save file to disk
        with open(file_path, "wb") as f:
            f.write(content)

        # 2. Get user's current batch count
        batch_count = (
            session.exec(
                select(func.count())
                .select_from(UploadBatch)
                .where(UploadBatch.user_id == cast(int, current_user.id))
            ).one()
            or 0
        )

        # 3. Create UploadBatch with generated token
        batch_token = generate_batch_token(cast(int, current_user.id), batch_count + 1)

        batch = UploadBatch(
            batch_token=batch_token,
            user_id=cast(int, current_user.id),
            expires_at=calculate_expiry_date(),
        )
        session.add(batch)
        session.commit()
        session.refresh(batch)

        # 4. Link File to batch
        db_file = FileModel(
            original_name=file.filename,
            stored_name=stored_name,
            file_type=file.content_type or "application/octet-stream",
            file_size=len(content),
            user_id=cast(int, current_user.id),
            batch_id=cast(int, batch.id),
        )

        session.add(db_file)
        session.commit()
        session.refresh(db_file)

        logger.info(
            f"File uploaded: {file.filename} by {current_user.username} with token {batch_token}"
        )

        # 5. Return file details + batch_token
        return {
            "id": db_file.id,
            "original_name": db_file.original_name,
            "stored_name": db_file.stored_name,
            "size": db_file.file_size,
            "uploaded_at": db_file.uploaded_at,
            "uploaded_by": current_user.username,
            "batch_token": batch_token,
            "expires_at": batch.expires_at,
        }

    except Exception as e:
        try:
            if file_path.exists():
                file_path.unlink()
        except OSError as cleanup_err:
            logger.error(f"Cleanup failed: {cleanup_err}")

        session.rollback()
        logger.error(f"Upload failed: {e}")
        raise HTTPException(status_code=500, detail="Upload failed")


@files_router.post("/upload-multiple/")
async def upload_multiple(
    files: List[UploadFile] = FileParam(...),
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Upload multiple files - authenticated users only. All files share one batch token."""
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    # 1. Get user's current batch count
    batch_count = (
        session.exec(
            select(func.count())
            .select_from(UploadBatch)
            .where(UploadBatch.user_id == cast(int, current_user.id))
        ).one()
        or 0
    )

    # 2. Create ONE batch for all files
    batch_token = generate_batch_token(cast(int, current_user.id), batch_count + 1)

    batch = UploadBatch(
        batch_token=batch_token,
        user_id=cast(int, current_user.id),
        expires_at=calculate_expiry_date(),
    )
    session.add(batch)
    session.commit()
    session.refresh(batch)

    # 3. Upload all files, link each to the same batch
    results = []
    uploaded_files = []

    for file in files:
        if not file.filename:
            results.append(
                {"filename": "unknown", "status": "error", "error": "Missing filename"}
            )
            continue

        stored_name = f"{uuid.uuid4()}_{file.filename}"
        file_path = UPLOAD_DIR / stored_name

        try:
            content = await file.read()
            await validate_file(file, content)

            with open(file_path, "wb") as f:
                f.write(content)

            db_file = FileModel(
                original_name=file.filename,
                stored_name=stored_name,
                file_type=file.content_type or "application/octet-stream",
                file_size=len(content),
                user_id=cast(int, current_user.id),
                batch_id=cast(int, batch.id),
            )

            session.add(db_file)
            session.commit()
            session.refresh(db_file)

            uploaded_files.append(db_file)
            results.append(
                {
                    "id": db_file.id,
                    "original_name": db_file.original_name,
                    "size": db_file.file_size,
                    "status": "success",
                }
            )

        except HTTPException as e:
            try:
                if file_path.exists():
                    file_path.unlink()
            except OSError:
                pass

            session.rollback()
            results.append(
                {
                    "filename": file.filename,
                    "status": "error",
                    "error": e.detail,
                }
            )

        except Exception as e:
            try:
                if file_path.exists():
                    file_path.unlink()
            except OSError:
                pass

            session.rollback()
            logger.error(f"Upload failed: {e}")
            results.append(
                {
                    "filename": file.filename,
                    "status": "error",
                    "error": "Upload failed",
                }
            )

    logger.info(
        f"{len(uploaded_files)} files uploaded by {current_user.username} with batch token {batch_token}"
    )

    # 4. Return batch_token that covers all files
    return {
        "batch_token": batch_token,
        "expires_at": batch.expires_at,
        "total_files": len(files),
        "successful_uploads": len(uploaded_files),
        "files": results,
    }


@files_router.get("/list/")
def list_files(
    skip: int = 0,
    limit: int = 50,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """List files - users see own, admins see all."""
    if current_user.role == RoleEnum.ADMIN:
        query = select(FileModel).where(FileModel.is_deleted == False)
        total = (
            session.exec(
                select(func.count())
                .select_from(FileModel)
                .where(FileModel.is_deleted == False)
            ).one()
            or 0
        )
    else:
        query = select(FileModel).where(
            (FileModel.user_id == cast(int, current_user.id))
            & (FileModel.is_deleted == False)
        )
        total = (
            session.exec(
                select(func.count())
                .select_from(FileModel)
                .where(
                    (FileModel.user_id == cast(int, current_user.id))
                    & (FileModel.is_deleted == False)
                )
            ).one()
            or 0
        )

    files = session.exec(query.offset(skip).limit(limit)).all()

    return {
        "total": total,
        "count": len(files),
        "files": [
            {
                "id": f.id,
                "original_name": f.original_name,
                "size": f.file_size,
                "type": f.file_type,
                "uploaded_at": f.uploaded_at,
                "uploaded_by": f.owner.username if f.owner else "Unknown",
            }
            for f in files
        ],
    }


@files_router.get("/files/{file_id}")
def get_file_details(
    file_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Get file details - with access control."""
    db_file = session.get(FileModel, file_id)

    if not db_file:
        raise HTTPException(status_code=404, detail="File not found")

    if (
        db_file.user_id != cast(int, current_user.id)
        and current_user.role != RoleEnum.ADMIN
    ):
        raise HTTPException(status_code=403, detail="Access denied")

    if db_file.is_deleted:
        raise HTTPException(status_code=404, detail="File deleted")

    return {
        "id": db_file.id,
        "original_name": db_file.original_name,
        "stored_name": db_file.stored_name,
        "size": db_file.file_size,
        "type": db_file.file_type,
        "uploaded_at": db_file.uploaded_at,
        "uploaded_by": db_file.owner.username if db_file.owner else "Unknown",
    }


@files_router.delete("/files/{file_id}")
def delete_file(
    file_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Delete file - users delete own, admins delete any."""
    db_file = session.get(FileModel, file_id)

    if not db_file:
        raise HTTPException(status_code=404, detail="File not found")

    if (
        db_file.user_id != cast(int, current_user.id)
        and current_user.role != RoleEnum.ADMIN
    ):
        raise HTTPException(status_code=403, detail="Access denied")

    path = UPLOAD_DIR / db_file.stored_name

    try:
        if path.exists():
            path.unlink()
    except OSError as e:
        logger.warning(f"Could not delete disk file: {e}")

    try:
        session.delete(db_file)
        session.commit()
    except Exception as e:
        session.rollback()
        logger.error(f"Delete failed: {e}")
        raise HTTPException(status_code=500, detail="Delete failed")

    logger.info(f"File deleted: {db_file.original_name} by {current_user.username}")

    return {"message": "File deleted successfully"}


@files_router.get("/download/{batch_token}")
async def download_by_batch_token(
    batch_token: str,
    request: Request,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Download files by batch token - authenticated users only.
    - Single file: returns file directly
    - Multiple files: returns ZIP archive
    - Logs download to DownloadLog table
    """
    # 1. Find the batch by token
    batch = session.exec(
        select(UploadBatch).where(UploadBatch.batch_token == batch_token)
    ).first()

    if not batch:
        raise HTTPException(status_code=404, detail="Batch token not found")

    # 2. Check if batch has expired
    if is_expired(batch.expires_at):
        # Mark batch as expired if not already
        if not batch.is_expired:
            batch.is_expired = True

            # Archive all files in this batch to ExpiredFileLog
            files_in_batch = session.exec(
                select(FileModel).where(
                    (FileModel.batch_id == cast(int, batch.id))
                    & (FileModel.is_deleted == False)
                )
            ).all()

            for file in files_in_batch:
                expired_log = ExpiredFileLog(
                    original_file_id=cast(int, file.id),
                    original_name=file.original_name,
                    stored_name=file.stored_name,
                    file_type=file.file_type,
                    file_size=file.file_size,
                    uploaded_at=file.uploaded_at,
                    expired_at=datetime.utcnow(),
                    expiry_reason="batch_expired",
                    user_id=file.user_id,
                    batch_token=batch_token,
                    download_count=0,  # TODO: count from DownloadLog
                )
                session.add(expired_log)

                # Mark file as deleted
                file.is_deleted = True
                file.deleted_at = datetime.utcnow()

            session.commit()

        raise HTTPException(
            status_code=410,
            detail=f"Batch expired on {batch.expires_at.isoformat()}",
        )

    # 3. Get all files in this batch
    files = session.exec(
        select(FileModel).where(
            (FileModel.batch_id == cast(int, batch.id))
            & (FileModel.is_deleted == False)
        )
    ).all()

    if not files:
        raise HTTPException(status_code=404, detail="No files found in this batch")

    # 4. Get client IP address
    client_ip = request.client.host if request.client else None

    # 5. Single file - return directly
    if len(files) == 1:
        file = files[0]
        file_path = UPLOAD_DIR / file.stored_name

        if not file_path.exists():
            raise HTTPException(status_code=404, detail="File not found on disk")

        # Log the download
        download_log = DownloadLog(
            batch_token=batch_token,
            file_id=cast(int, file.id),
            downloaded_by=cast(int, current_user.id),
            ip_address=client_ip,
        )
        session.add(download_log)
        session.commit()

        logger.info(
            f"File downloaded: {file.original_name} by {current_user.username} via token {batch_token}"
        )

        return FileResponse(
            path=file_path,
            filename=file.original_name,
            media_type=file.file_type,
        )

    # 6. Multiple files - create ZIP
    zip_buffer = BytesIO()

    with ZipFile(zip_buffer, "w") as zip_file:
        for file in files:
            file_path = UPLOAD_DIR / file.stored_name

            if file_path.exists():
                # Add file to ZIP with original name
                zip_file.write(file_path, arcname=file.original_name)

                # Log the download for each file
                download_log = DownloadLog(
                    batch_token=batch_token,
                    file_id=cast(int, file.id),
                    downloaded_by=cast(int, current_user.id),
                    ip_address=client_ip,
                )
                session.add(download_log)
            else:
                logger.warning(f"File not found on disk: {file.stored_name}")

    session.commit()

    logger.info(
        f"Batch downloaded: {batch_token} ({len(files)} files) by {current_user.username}"
    )

    # Reset buffer position to start
    zip_buffer.seek(0)

    # Return ZIP as streaming response
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="batch_{batch_token}.zip"'
        },
    )


@files_router.get("/batch/{batch_token}/info")
def get_batch_info(
    batch_token: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Get information about a batch including files and expiry status."""
    batch = session.exec(
        select(UploadBatch).where(UploadBatch.batch_token == batch_token)
    ).first()

    if not batch:
        raise HTTPException(status_code=404, detail="Batch token not found")

    # Get files in batch
    files = session.exec(
        select(FileModel).where(
            (FileModel.batch_id == cast(int, batch.id))
            & (FileModel.is_deleted == False)
        )
    ).all()

    # Get download count
    download_count = (
        session.exec(
            select(func.count())
            .select_from(DownloadLog)
            .where(DownloadLog.batch_token == batch_token)
        ).one()
        or 0
    )

    expired = is_expired(batch.expires_at)

    return {
        "batch_token": batch.batch_token,
        "created_at": batch.created_at,
        "expires_at": batch.expires_at,
        "is_expired": expired or batch.is_expired,
        "total_files": len(files),
        "total_size": sum(f.file_size for f in files),
        "download_count": download_count,
        "files": [
            {
                "id": f.id,
                "original_name": f.original_name,
                "size": f.file_size,
                "type": f.file_type,
                "uploaded_at": f.uploaded_at,
            }
            for f in files
        ],
    }
