"""
Migration script to add batch_id column to file table.
This fixes the 'no such column: file.batch_id' error.
"""

import sqlite3
from pathlib import Path

DATABASE_PATH = Path(__file__).parent / "files.db"


def migrate():
    """Add batch_id column to file table and create uploadbatch table if needed."""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()

    try:
        # Check if uploadbatch table exists
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='uploadbatch'"
        )
        uploadbatch_exists = cursor.fetchone() is not None

        # Create uploadbatch table if it doesn't exist
        if not uploadbatch_exists:
            print("Creating uploadbatch table...")
            cursor.execute(
                """
                CREATE TABLE uploadbatch (
                    id INTEGER PRIMARY KEY,
                    batch_token VARCHAR NOT NULL UNIQUE,
                    user_id INTEGER NOT NULL,
                    created_at TIMESTAMP NOT NULL,
                    expires_at TIMESTAMP NOT NULL,
                    is_expired BOOLEAN NOT NULL DEFAULT 0,
                    FOREIGN KEY (user_id) REFERENCES user(id)
                )
            """
            )
            cursor.execute(
                "CREATE INDEX ix_uploadbatch_batch_token ON uploadbatch (batch_token)"
            )
            cursor.execute(
                "CREATE INDEX ix_uploadbatch_user_id ON uploadbatch (user_id)"
            )
            print("✓ uploadbatch table created")

        # Check if batch_id column already exists in file table
        cursor.execute("PRAGMA table_info(file)")
        columns = [row[1] for row in cursor.fetchall()]

        if "batch_id" not in columns:
            print("Adding batch_id column to file table...")

            # Add the batch_id column (nullable initially since existing rows won't have values)
            cursor.execute("ALTER TABLE file ADD COLUMN batch_id INTEGER")

            # Create index for batch_id
            cursor.execute("CREATE INDEX ix_file_batch_id ON file (batch_id)")

            print("✓ batch_id column added successfully")
        else:
            print("✓ batch_id column already exists")

        conn.commit()
        print("\n✅ Migration completed successfully!")

    except sqlite3.Error as e:
        conn.rollback()
        print(f"❌ Migration failed: {e}")
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    print("Starting database migration...")
    print(f"Database: {DATABASE_PATH}\n")
    migrate()
