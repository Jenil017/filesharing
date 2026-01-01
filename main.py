from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from database import init_db
from routers.auth import router as auth_router
from routers.files import files_router
from routers.admin import admin_router
from middleware import LoggingMiddleware
from loguru import logger

# Configure logging first
import logging_config

# Initialize database
init_db()

# Create app
app = FastAPI(
    title="File Management API with RBAC",
    description="Secure file management with JWT auth and role-based access control",
)

# Add logging middleware (first to catch all requests)
app.add_middleware(LoggingMiddleware)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routes
app.include_router(auth_router)
app.include_router(files_router)
app.include_router(admin_router)


# Startup event - start cleanup scheduler
@app.on_event("startup")
def startup_event():
    """Start background tasks on application startup."""
    from tasks.cleanup import scheduler

    if not scheduler.running:
        scheduler.start()
        logger.info("File cleanup scheduler started (runs daily at 2 AM)")
    else:
        logger.info("Cleanup scheduler already running")


@app.get("/")
def root():
    return {
        "message": "File Management API",
        "docs": "/docs",
        "endpoints": {
            "auth": "/auth/register, /auth/login, /auth/refresh, /auth/logout, /auth/me",
            "files": "/files/upload, /files/upload-multiple, /files/list, /files/{id}",
            "admin": "/admin/users (list), /admin/users/{id} (get/update/delete)",
        },
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
